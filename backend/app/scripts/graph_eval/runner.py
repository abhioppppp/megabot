from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents.rag import RagContext, RagDependencies, gather_sources
from app.core.config import Settings
from app.llm.types import ChatMessage, Tier
from app.scripts.graph_eval.build import EVAL_USER, BuiltCorpus
from app.scripts.graph_eval.corpus import GraphCorpus
from app.scripts.graph_eval.embedding import VectorSource
from app.scripts.planner_eval.dataset import EvalQuestion
from app.services.graph_retrieval import GraphRetrieval
from app.services.retrieval import RetrievalService

NORMAL_TOP_N = 8
WIDER_TOP_N = 11


class NoAnswers:
    def chat_stream(self, messages: Sequence[ChatMessage], tier: Tier) -> Any:
        raise RuntimeError("the graph evaluation never generates answers")


@dataclass
class TraceCollector:
    ends: dict[str, dict[str, Any]] = field(default_factory=dict)

    async def emit(self, event_type: str, payload: dict[str, Any]) -> None:
        if event_type == "trace" and payload.get("status") == "end":
            self.ends[str(payload["node"])] = dict(payload.get("data") or {})


@dataclass(frozen=True)
class ModeResult:
    context: list[str]
    found: list[str]
    vector_hits: int
    keyword_hits: int
    decision: str
    reason: str
    entities: list[str]
    short_names: list[str]
    added: list[dict[str, Any]]

    def complete(self, needed: Sequence[str]) -> bool:
        return len(self.found) == len(needed)


@dataclass(frozen=True)
class QuestionResult:
    id: str
    question: str
    multi_hop: bool
    needed: list[str]
    normal: ModeResult
    wider: ModeResult
    graph: ModeResult

    @property
    def lost(self) -> list[str]:
        return [passage for passage in self.normal.found if passage not in self.graph.found]


@dataclass(frozen=True)
class EvalModes:
    normal: dict[str, Any]
    wider: dict[str, Any]
    graph: dict[str, Any]


DEFAULT_MODES = EvalModes(
    normal={"graph_enabled": False, "rag_top_n": NORMAL_TOP_N},
    wider={"graph_enabled": False, "rag_top_n": WIDER_TOP_N},
    graph={"graph_enabled": True, "rag_top_n": NORMAL_TOP_N},
)


def rag_context(
    settings: Settings,
    session_factory: async_sessionmaker[AsyncSession],
    vectors: VectorSource,
    collector: TraceCollector,
) -> RagContext:
    deps = RagDependencies(
        retrieval=RetrievalService(session_factory, vectors, settings.rag_max_vector_distance),
        gateway=NoAnswers(),
        settings=settings,
        graph=GraphRetrieval(session_factory),
    )
    return RagContext(run=collector, deps=deps, history=[], parts=[])


async def run_mode(
    built: BuiltCorpus,
    session_factory: async_sessionmaker[AsyncSession],
    vectors: VectorSource,
    question: EvalQuestion,
    needed: list[str],
    overrides: dict[str, Any],
) -> ModeResult:
    settings = built.settings.model_copy(update=overrides)
    collector = TraceCollector()
    context_for_run = rag_context(settings, session_factory, vectors, collector)
    state = await gather_sources(context_for_run, question.question, EVAL_USER, None)
    context = [built.passage_of_chunk.get(source.chunk_id, f"chunk-{source.chunk_id}") for source in state.sources]
    decision = collector.ends.get("decide_retrieval", {})
    retrieval = collector.ends.get("retrieval", {})
    added = [
        {"passage": built.passage_of_chunk.get(source.chunk_id), "path": list(source.entity_path)}
        for source in state.sources
        if source.origin == "graph"
    ]
    return ModeResult(
        context=context,
        found=[passage for passage in needed if passage in context],
        vector_hits=int(retrieval.get("vector_hits", 0)),
        keyword_hits=int(retrieval.get("keyword_hits", 0)),
        decision=str(decision.get("decision", "none" if settings.graph_enabled else "off")),
        reason=str(decision.get("reason", state.no_sources_reason or "")),
        entities=list(decision.get("entities", [])),
        short_names=list(decision.get("short_names", [])),
        added=added,
    )


async def evaluate(
    built: BuiltCorpus,
    session_factory: async_sessionmaker[AsyncSession],
    vectors: VectorSource,
    corpus: GraphCorpus,
    questions: Sequence[EvalQuestion],
    modes: EvalModes = DEFAULT_MODES,
) -> list[QuestionResult]:
    results: list[QuestionResult] = []
    for question in questions:
        needed = corpus.expectations[question.id].needed
        normal = await run_mode(built, session_factory, vectors, question, needed, modes.normal)
        wider = await run_mode(built, session_factory, vectors, question, needed, modes.wider)
        graph = await run_mode(built, session_factory, vectors, question, needed, modes.graph)
        results.append(
            QuestionResult(
                id=question.id,
                question=question.question,
                multi_hop=question.expected_multi_hop,
                needed=needed,
                normal=normal,
                wider=wider,
                graph=graph,
            )
        )
    return results
