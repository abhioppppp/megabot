from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents.rag import RagContext, RagDependencies, gather_sources
from app.core.config import Settings
from app.llm.types import ChatMessage, Tier
from app.scripts.graph_eval.build import EVAL_USER, BuiltCorpus
from app.scripts.graph_eval.corpus import GraphCorpus
from app.scripts.graph_eval.embedding import HashedEmbedder
from app.scripts.planner_eval.dataset import EvalQuestion
from app.services.graph_retrieval import GraphRetrieval
from app.services.retrieval import RetrievalService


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
    hubs: list[str]
    added: list[dict[str, Any]]

    def complete(self, needed: Sequence[str]) -> bool:
        return len(self.found) == len(needed)


@dataclass(frozen=True)
class QuestionResult:
    id: str
    question: str
    needed: list[str]
    normal: ModeResult
    graph: ModeResult


def rag_context(
    settings: Settings, session_factory: async_sessionmaker[AsyncSession], collector: TraceCollector
) -> RagContext:
    deps = RagDependencies(
        retrieval=RetrievalService(session_factory, HashedEmbedder(), settings.rag_max_vector_distance),
        gateway=NoAnswers(),
        settings=settings,
        graph=GraphRetrieval(session_factory),
    )
    return RagContext(run=collector, deps=deps, history=[], parts=[])


async def run_mode(
    built: BuiltCorpus,
    session_factory: async_sessionmaker[AsyncSession],
    question: EvalQuestion,
    needed: list[str],
    graph_enabled: bool,
) -> ModeResult:
    settings = built.settings.model_copy(update={"graph_enabled": graph_enabled})
    collector = TraceCollector()
    state = await gather_sources(rag_context(settings, session_factory, collector), question.question, EVAL_USER, None)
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
        decision=str(decision.get("decision", "off" if not graph_enabled else "none")),
        reason=str(decision.get("reason", state.no_sources_reason or "")),
        entities=list(decision.get("entities", [])),
        hubs=list(decision.get("hubs", [])),
        added=added,
    )


async def evaluate(
    built: BuiltCorpus,
    session_factory: async_sessionmaker[AsyncSession],
    corpus: GraphCorpus,
    questions: Sequence[EvalQuestion],
) -> list[QuestionResult]:
    results: list[QuestionResult] = []
    for question in questions:
        needed = corpus.expectations[question.id].needed
        normal = await run_mode(built, session_factory, question, needed, graph_enabled=False)
        graph = await run_mode(built, session_factory, question, needed, graph_enabled=True)
        results.append(QuestionResult(question.id, question.question, needed, normal, graph))
    return results
