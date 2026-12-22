from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

import structlog

from app.core.config import Settings
from app.services.graph_retrieval import (
    GraphChunk,
    GraphExpansion,
    GraphLimits,
    GraphRetrieval,
)
from app.services.retrieval import FusedHit

logger = structlog.get_logger(__name__)

RetrievalMode = Literal["normal", "graph"]
RetrievalReason = Literal[
    "hint_below_threshold",
    "no_question_entities",
    "only_hub_entities",
    "no_linked_chunks",
    "graph_found_chunks",
    "graph_failed",
]
TRACE_CANDIDATES = 10

REASON_TEXT: dict[RetrievalReason, str] = {
    "hint_below_threshold": "The planner's multi-hop hint is below the threshold, so normal search is enough.",
    "no_question_entities": "No known entity appears in the question.",
    "only_hub_entities": "Every entity in the question is too common to follow.",
    "no_linked_chunks": "The question's entities link to no passage that normal search missed.",
    "graph_found_chunks": "The question's entities link to passages that normal search missed.",
    "graph_failed": "The graph lookup failed, so normal search is used.",
}


@dataclass(frozen=True)
class GraphCandidate:
    chunk_id: int
    hop: int
    path: tuple[str, ...]
    links_found_chunk: bool
    fused_rank: int | None

    def rank_key(self) -> tuple[bool, bool, int, int, int]:
        return (not self.links_found_chunk, self.fused_rank is None, self.fused_rank or 0, self.hop, self.chunk_id)

    def as_trace(self, chosen: bool) -> dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "hop": self.hop,
            "path": list(self.path),
            "links_found_chunk": self.links_found_chunk,
            "fused_rank": self.fused_rank,
            "chosen": chosen,
        }


@dataclass(frozen=True)
class RetrievalDecision:
    mode: RetrievalMode
    reason: RetrievalReason
    hint: float | None
    threshold: float
    normal_slots: int
    graph_slots: int
    entities: list[str] = field(default_factory=list)
    hubs: list[str] = field(default_factory=list)
    candidates: list[GraphCandidate] = field(default_factory=list)
    chosen: list[GraphCandidate] = field(default_factory=list)

    def as_trace(self) -> dict[str, Any]:
        chosen_ids = {candidate.chunk_id for candidate in self.chosen}
        return {
            "decision": self.mode,
            "reason": self.reason,
            "reason_text": REASON_TEXT[self.reason],
            "hint": self.hint,
            "threshold": self.threshold,
            "entities": self.entities,
            "hubs": self.hubs,
            "candidate_count": len(self.candidates),
            "candidates": [
                candidate.as_trace(candidate.chunk_id in chosen_ids) for candidate in self.candidates[:TRACE_CANDIDATES]
            ],
            "normal_slots": self.normal_slots,
            "graph_slots_used": len(self.chosen),
            "graph_slots_returned": self.graph_slots - len(self.chosen),
        }


@dataclass(frozen=True)
class DecisionInput:
    query: str
    user_id: str
    document_ids: list[str] | None
    hint: float | None
    top: list[FusedHit]
    hits: list[FusedHit]


def parent_of(hit: FusedHit) -> int:
    return hit.parent_id if hit.parent_id is not None else hit.chunk_id


def ordered_parents(hits: Sequence[FusedHit]) -> list[int]:
    return list(dict.fromkeys(parent_of(hit) for hit in hits))


def fused_ranks(hits: Sequence[FusedHit]) -> dict[int, int]:
    ranks: dict[int, int] = {}
    for rank, hit in enumerate(hits, start=1):
        ranks.setdefault(parent_of(hit), rank)
    return ranks


def unseen_linked_chunks(expansion: GraphExpansion, normal_parents: set[int]) -> list[GraphChunk]:
    return [chunk for chunk in expansion.chunks if chunk.hop >= 1 and chunk.chunk_id not in normal_parents]


def links_found_chunk(
    chunk: GraphChunk, entities: dict[int, set[int]], found_parents: Sequence[int]
) -> bool:
    onward = entities.get(chunk.chunk_id, set()) - set(chunk.path_entity_ids)
    return any(onward & entities.get(parent, set()) for parent in found_parents if parent != chunk.chunk_id)


def ranked_candidates(
    chunks: list[GraphChunk], entities: dict[int, set[int]], hits: Sequence[FusedHit]
) -> list[GraphCandidate]:
    found_parents = ordered_parents(hits)
    ranks = fused_ranks(hits)
    candidates = [
        GraphCandidate(
            chunk_id=chunk.chunk_id,
            hop=chunk.hop,
            path=chunk.path,
            links_found_chunk=links_found_chunk(chunk, entities, found_parents),
            fused_rank=ranks.get(chunk.chunk_id),
        )
        for chunk in chunks
    ]
    return sorted(candidates, key=GraphCandidate.rank_key)


class RetrievalDecider:
    def __init__(self, graph: GraphRetrieval, settings: Settings) -> None:
        self._graph = graph
        self._settings = settings

    def normal(self, reason: RetrievalReason, hint: float | None, **values: Any) -> RetrievalDecision:
        return RetrievalDecision(
            mode="normal",
            reason=reason,
            hint=hint,
            threshold=self._settings.graph_hint_threshold,
            normal_slots=self._settings.graph_normal_slots,
            graph_slots=self._settings.graph_slots,
            **values,
        )

    async def decide(self, request: DecisionInput) -> RetrievalDecision:
        if request.hint is not None and request.hint < self._settings.graph_hint_threshold:
            return self.normal("hint_below_threshold", request.hint)
        try:
            return await self._decide_with_graph(request)
        except Exception:
            logger.exception("graph_retrieval_failed", user_id=request.user_id)
            return self.normal("graph_failed", request.hint)

    async def _decide_with_graph(self, request: DecisionInput) -> RetrievalDecision:
        expansion = await self._graph.expand(
            request.query, request.user_id, request.document_ids, GraphLimits.from_settings(self._settings)
        )
        names = {"entities": [entity.name for entity in expansion.seeds], "hubs": [entity.name for entity in expansion.hubs]}
        if not expansion.matched:
            return self.normal("no_question_entities", request.hint, **names)
        if not expansion.seeds:
            return self.normal("only_hub_entities", request.hint, **names)
        kept_by_normal = set(ordered_parents(request.top)[: self._settings.graph_normal_slots])
        chunks = unseen_linked_chunks(expansion, kept_by_normal)
        if not chunks:
            return self.normal("no_linked_chunks", request.hint, **names)
        wanted = list(dict.fromkeys([*(chunk.chunk_id for chunk in chunks), *ordered_parents(request.hits)]))
        entities = await self._graph.chunk_entities(wanted, request.user_id, expansion)
        candidates = ranked_candidates(chunks, entities, request.hits)
        chosen = candidates[: self._settings.graph_slots]
        return RetrievalDecision(
            mode="graph",
            reason="graph_found_chunks",
            hint=request.hint,
            threshold=self._settings.graph_hint_threshold,
            normal_slots=self._settings.graph_normal_slots + self._settings.graph_slots - len(chosen),
            graph_slots=self._settings.graph_slots,
            candidates=candidates,
            chosen=chosen,
            **names,
        )
