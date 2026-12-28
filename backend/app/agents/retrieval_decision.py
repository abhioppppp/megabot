from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

import structlog

from app.core.config import Settings
from app.services.graph_rank import (
    entity_paths,
    passage_scores,
    personalized_pagerank,
    rarity_weights,
    restart_vector,
)
from app.services.graph_retrieval import (
    SHORT_NAME_MATCH,
    EntitySubgraph,
    GraphRetrieval,
    MatchedEntity,
)
from app.services.retrieval import FusedHit

logger = structlog.get_logger(__name__)

RetrievalMode = Literal["normal", "graph"]
RetrievalReason = Literal[
    "hint_below_threshold",
    "no_graph_seeds",
    "no_linked_chunks",
    "graph_found_chunks",
    "graph_failed",
]
PathOrigin = Literal["question", "found_passage"]
TRACE_CANDIDATES = 10
SCORE_DIGITS = 5

REASON_TEXT: dict[RetrievalReason, str] = {
    "hint_below_threshold": "The planner's multi-hop hint is below the threshold, so normal search is enough.",
    "no_graph_seeds": "Neither the question nor the passages normal search found name a known entity.",
    "no_linked_chunks": "The entity graph links to no passage that normal search missed.",
    "graph_found_chunks": "The entity graph ranks passages that normal search missed.",
    "graph_failed": "The graph lookup failed, so normal search is used.",
}


@dataclass(frozen=True)
class GraphCandidate:
    chunk_id: int
    score: float
    path: tuple[str, ...]
    origin: PathOrigin

    @property
    def hop(self) -> int:
        return max(len(self.path) - 1, 0)

    def as_trace(self, chosen: bool) -> dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "score": round(self.score, SCORE_DIGITS),
            "hop": self.hop,
            "path": list(self.path),
            "path_from": self.origin,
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
    short_names: list[str] = field(default_factory=list)
    seed_passages: int = 0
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
            "short_names": self.short_names,
            "seed_passages": self.seed_passages,
            "candidate_count": len(self.candidates),
            "candidates": [
                candidate.as_trace(candidate.chunk_id in chosen_ids) for candidate in self.candidates[:TRACE_CANDIDATES]
            ],
            "normal_slots": self.normal_slots,
            "graph_slots_used": len(self.chosen),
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


def short_name_notes(matched: Sequence[MatchedEntity]) -> list[str]:
    return [f"{entity.question_words} -> {entity.name}" for entity in matched if entity.matched_by == SHORT_NAME_MATCH]


def candidate_paths(
    subgraph: EntitySubgraph, question_entities: Sequence[int], seeds: Sequence[int]
) -> dict[int, tuple[tuple[int, ...], PathOrigin]]:
    graph = subgraph.graph
    seed_entities = {entity for seed in seeds for entity in graph.passage_entities.get(seed, frozenset())}
    paths: dict[int, tuple[tuple[int, ...], PathOrigin]] = {
        passage: (path, "found_passage") for passage, path in entity_paths(graph, seed_entities).items()
    }
    paths.update({passage: (path, "question") for passage, path in entity_paths(graph, question_entities).items()})
    return paths


def ranked_candidates(
    scores: Mapping[int, float],
    kept: set[int],
    paths: Mapping[int, tuple[tuple[int, ...], PathOrigin]],
    names: Mapping[int, str],
) -> list[GraphCandidate]:
    candidates = [
        GraphCandidate(
            chunk_id=passage,
            score=score,
            path=tuple(names.get(entity, f"entity {entity}") for entity in paths[passage][0]),
            origin=paths[passage][1],
        )
        for passage, score in scores.items()
        if passage not in kept and score > 0 and passage in paths
    ]
    return sorted(candidates, key=lambda candidate: (-candidate.score, candidate.chunk_id))


class RetrievalDecider:
    def __init__(self, graph: GraphRetrieval, settings: Settings) -> None:
        self._graph = graph
        self._settings = settings

    def normal(self, reason: RetrievalReason, request: DecisionInput, **values: Any) -> RetrievalDecision:
        return RetrievalDecision(
            mode="normal",
            reason=reason,
            hint=request.hint,
            threshold=self._settings.graph_hint_threshold,
            normal_slots=len(ordered_parents(request.top)),
            graph_slots=self._settings.graph_slots,
            **values,
        )

    async def decide(self, request: DecisionInput) -> RetrievalDecision:
        if request.hint is not None and request.hint < self._settings.graph_hint_threshold:
            return self.normal("hint_below_threshold", request)
        try:
            return await self._decide_with_graph(request)
        except Exception:
            logger.exception("graph_retrieval_failed", user_id=request.user_id)
            return self.normal("graph_failed", request)

    async def _decide_with_graph(self, request: DecisionInput) -> RetrievalDecision:
        settings = self._settings
        kept = ordered_parents(request.top)
        seeds = kept[: settings.graph_seed_passages]
        matched = await self._graph.match_entities(request.query, request.user_id)
        question_entities = [entity.entity_id for entity in matched]
        subgraph = await self._graph.subgraph(
            request.user_id, request.document_ids, question_entities, seeds, settings.graph_max_hops
        )
        notes: dict[str, Any] = {
            "entities": [entity.name for entity in matched],
            "short_names": short_name_notes(matched),
        }
        weights = rarity_weights(subgraph.user_passages, subgraph.passages_per_entity)
        restart = restart_vector(question_entities, seeds, weights, subgraph.graph)
        notes["seed_passages"] = sum(1 for seed in seeds if seed in subgraph.graph.passage_entities)
        if not restart:
            return self.normal("no_graph_seeds", request, **notes)
        scores = passage_scores(
            personalized_pagerank(subgraph.graph, weights, restart, settings.graph_restart_probability)
        )
        paths = candidate_paths(subgraph, question_entities, seeds)
        candidates = ranked_candidates(scores, set(kept), paths, subgraph.names)
        if not candidates:
            return self.normal("no_linked_chunks", request, **notes)
        return RetrievalDecision(
            mode="graph",
            reason="graph_found_chunks",
            hint=request.hint,
            threshold=settings.graph_hint_threshold,
            normal_slots=len(kept),
            graph_slots=settings.graph_slots,
            candidates=candidates,
            chosen=candidates[: settings.graph_slots],
            **notes,
        )
