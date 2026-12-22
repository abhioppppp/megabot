from collections.abc import AsyncIterable, AsyncIterator, Sequence
from dataclasses import dataclass, field, replace
from typing import Protocol

from pydantic import BaseModel, Field

from app.agents.retrieval_decision import (
    DecisionInput,
    GraphCandidate,
    RetrievalDecider,
    RetrievalDecision,
)
from app.agents.trace import TraceEmitter, trace_step
from app.agents.untrusted import UNTRUSTED_RULE, wrap_source
from app.core.config import Settings
from app.llm.errors import LLMError
from app.llm.types import ChatMessage, StructuredResult, Tier
from app.schemas.threads import Citation
from app.services.citations import NumberedSource, make_snippet, map_citations
from app.services.graph_retrieval import GraphRetrieval
from app.services.retrieval import FusedHit, RetrievalService, SourceChunk

ANSWER_TIER: Tier = "answer"
STRUCTURED_TIER: Tier = "router"
CHARACTERS_PER_TOKEN = 4
TRACE_TOP_HITS = 10
RERANK_PREVIEW_CHARACTERS = 500
GRAPH_BUDGET_DIVISOR = 2
MIN_GRAPH_CHARACTERS = 200
GRAPH_ORIGIN = "graph"

NO_ANSWER_MESSAGE = (
    "I couldn't find the answer in your documents. Try rephrasing the question, choosing other "
    "documents, or turning off **Use documents** to ask without them."
)

RAG_SYSTEM_PROMPT = (
    "You are GenWorxBot. Answer the user's latest question using only the numbered sources below. "
    "After every statement that uses a source, cite it with its number in square brackets, like [1] or [2][3]. "
    "Only cite numbers that appear in the sources. If the sources do not contain the answer, say that the "
    "documents do not cover it instead of guessing. Use Markdown for structure.\n\n"
    + UNTRUSTED_RULE
    + "\n\nSources:\n\n"
)

RERANK_PROMPT = (
    "Order the numbered passages from most to least useful for answering the question. "
    "Return every passage number exactly once."
)

GRADE_PROMPT = (
    "Decide which numbered passages contain information that helps answer the question. "
    "Return only the numbers of the helpful passages."
)


class StreamingGateway(Protocol):
    def chat_stream(self, messages: Sequence[ChatMessage], tier: Tier) -> AsyncIterable[str]: ...


class StructuredGateway(Protocol):
    async def generate_structured[SchemaType: BaseModel](
        self, schema: type[SchemaType], messages: Sequence[ChatMessage], tier: Tier
    ) -> StructuredResult[SchemaType]: ...


class RerankResult(BaseModel):
    order: list[int] = Field(default_factory=list)


class GradeResult(BaseModel):
    relevant: list[int] = Field(default_factory=list)


@dataclass(frozen=True)
class RagDependencies:
    retrieval: RetrievalService
    gateway: StreamingGateway
    settings: Settings
    structured: StructuredGateway | None = None
    graph: GraphRetrieval | None = None


@dataclass
class RagState:
    query: str
    user_id: str
    document_ids: list[str] | None
    multi_hop_hint: float | None = None
    retrieval_decision: RetrievalDecision | None = None
    hits: list[FusedHit] = field(default_factory=list)
    sources: list[NumberedSource] = field(default_factory=list)
    context_tokens: int = 0
    answered_from_documents: bool = False
    no_sources_reason: str | None = None
    citations: list[Citation] = field(default_factory=list)


@dataclass
class RagContext:
    run: TraceEmitter
    deps: RagDependencies
    history: list[ChatMessage]
    parts: list[str]
    state: RagState | None = None

    async def emit_token(self, text: str) -> None:
        self.parts.append(text)
        await self.run.emit("token", {"text": text})

    def citations(self) -> list[Citation]:
        if self.state is None:
            return []
        return map_citations("".join(self.parts), self.state.sources)


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // CHARACTERS_PER_TOKEN)


def has_relevant_hits(hits: Sequence[FusedHit], min_fused_score: float) -> bool:
    return bool(hits) and hits[0].fused_score >= min_fused_score


def numbered_passages(hits: Sequence[FusedHit], chunks: dict[int, SourceChunk]) -> str:
    lines = []
    for index, hit in enumerate(hits, start=1):
        chunk = chunks.get(hit.chunk_id)
        if chunk is not None:
            lines.append(f"[{index}] {chunk.content[:RERANK_PREVIEW_CHARACTERS]}")
    return "\n\n".join(lines)


def passage_messages(instruction: str, query: str, passages: str) -> list[ChatMessage]:
    return [
        {"role": "system", "content": instruction},
        {"role": "user", "content": f"Question: {query}\n\nPassages:\n\n{passages}"},
    ]


def apply_order(hits: list[FusedHit], order: Sequence[int]) -> list[FusedHit]:
    chosen: list[FusedHit] = []
    for number in order:
        if 1 <= number <= len(hits) and hits[number - 1] not in chosen:
            chosen.append(hits[number - 1])
    return chosen + [hit for hit in hits if hit not in chosen]


def keep_numbers(hits: list[FusedHit], relevant: Sequence[int]) -> list[FusedHit]:
    wanted = {number for number in relevant if 1 <= number <= len(hits)}
    return [hit for index, hit in enumerate(hits, start=1) if index in wanted]


async def rerank_hits(ctx: RagContext, state: RagState, hits: list[FusedHit]) -> list[FusedHit]:
    structured = ctx.deps.structured
    if structured is None:
        return hits
    async with trace_step(ctx.run, "rerank", {"candidates": len(hits)}) as step:
        chunks = await ctx.deps.retrieval.load_chunks([hit.chunk_id for hit in hits], state.user_id)
        try:
            result = await structured.generate_structured(
                RerankResult, passage_messages(RERANK_PROMPT, state.query, numbered_passages(hits, chunks)), STRUCTURED_TIER
            )
        except LLMError as error:
            step.record(skipped=f"rerank failed: {error}")
            return hits
        reordered = apply_order(hits, result.value.order)
        step.record(order=[hit.chunk_id for hit in reordered])
        return reordered


async def grade_hits(ctx: RagContext, state: RagState, hits: list[FusedHit]) -> list[FusedHit]:
    structured = ctx.deps.structured
    if structured is None:
        return hits
    async with trace_step(ctx.run, "grade", {"candidates": len(hits)}) as step:
        chunks = await ctx.deps.retrieval.load_chunks([hit.chunk_id for hit in hits], state.user_id)
        try:
            result = await structured.generate_structured(
                GradeResult, passage_messages(GRADE_PROMPT, state.query, numbered_passages(hits, chunks)), STRUCTURED_TIER
            )
        except LLMError as error:
            step.record(skipped=f"grading failed: {error}")
            return hits
        kept = keep_numbers(hits, result.value.relevant)
        step.record(kept=len(kept), dropped=len(hits) - len(kept))
        return kept


async def retrieve(ctx: RagContext, state: RagState) -> list[FusedHit]:
    settings = ctx.deps.settings
    scope = "all documents" if state.document_ids is None else f"{len(state.document_ids)} documents"
    async with trace_step(ctx.run, "retrieval", {"query": state.query, "scope": scope}) as step:
        result = await ctx.deps.retrieval.hybrid_search(
            state.query, settings.rag_search_k, state.user_id, state.document_ids
        )
        step.record(
            searched=result.searched,
            vector_hits=result.vector_hits,
            keyword_hits=result.keyword_hits,
            embedding_requests=result.embedding_requests,
            embedding_cache_hits=result.embedding_cache_hits,
            top_hits=[hit.as_trace() for hit in result.hits[:TRACE_TOP_HITS]],
        )
    return result.hits


def parent_sources(hits: Sequence[FusedHit], chunks: dict[int, SourceChunk]) -> list[NumberedSource]:
    sources: list[NumberedSource] = []
    seen: set[int] = set()
    for hit in hits:
        parent_id = hit.parent_id if hit.parent_id is not None else hit.chunk_id
        parent = chunks.get(parent_id)
        child = chunks.get(hit.chunk_id)
        if parent is None or parent_id in seen:
            continue
        seen.add(parent_id)
        sources.append(
            NumberedSource(
                n=len(sources) + 1,
                chunk_id=parent.chunk_id,
                document_id=parent.document_id,
                filename=parent.filename,
                page=child.page if child is not None and child.page is not None else parent.page,
                heading_path=parent.heading_path,
                content=parent.content,
                snippet=make_snippet(child.content if child is not None else parent.content),
                score=hit.fused_score,
            )
        )
    return sources


def source_label(source: NumberedSource) -> str:
    location = f", page {source.page}" if source.page is not None else ""
    heading = f" - {' > '.join(source.heading_path)}" if source.heading_path else ""
    return f"{source.filename}{location}{heading}"


def source_header(source: NumberedSource) -> str:
    return f"[{source.n}] {source_label(source)}"


def wrapped_source(source: NumberedSource) -> str:
    return wrap_source(source.n, source_label(source), source.content)


def graph_sources(
    candidates: Sequence[GraphCandidate], chunks: dict[int, SourceChunk], taken: set[int]
) -> list[NumberedSource]:
    sources: list[NumberedSource] = []
    for candidate in candidates:
        chunk = chunks.get(candidate.chunk_id)
        if chunk is None or chunk.chunk_id in taken:
            continue
        sources.append(
            NumberedSource(
                n=0,
                chunk_id=chunk.chunk_id,
                document_id=chunk.document_id,
                filename=chunk.filename,
                page=chunk.page,
                heading_path=chunk.heading_path,
                content=chunk.content,
                snippet=make_snippet(chunk.content),
                score=0.0,
                origin=GRAPH_ORIGIN,
                entity_path=candidate.path,
            )
        )
    return sources


def source_cost(source: NumberedSource) -> int:
    return estimate_tokens(source_header(source)) + estimate_tokens(source.content)


def fit_graph_sources(sources: list[NumberedSource], reserve: int) -> tuple[list[NumberedSource], int]:
    kept: list[NumberedSource] = []
    used = 0
    for source in sources:
        cost = source_cost(source)
        if used + cost <= reserve:
            kept.append(source)
            used += cost
            continue
        room = (reserve - used - estimate_tokens(source_header(source))) * CHARACTERS_PER_TOKEN
        if room >= MIN_GRAPH_CHARACTERS:
            trimmed = replace(source, content=source.content[:room])
            kept.append(trimmed)
            used += source_cost(trimmed)
        break
    return kept, used


def renumbered(sources: Sequence[NumberedSource]) -> list[NumberedSource]:
    return [replace(source, n=number) for number, source in enumerate(sources, start=1)]


def fit_with_graph(
    normal: list[NumberedSource], graph: list[NumberedSource], token_budget: int
) -> tuple[list[NumberedSource], int]:
    reserve = min(sum(source_cost(source) for source in graph), token_budget // GRAPH_BUDGET_DIVISOR)
    graph_kept, graph_used = fit_graph_sources(graph, reserve)
    normal_kept, normal_used = fit_to_budget(normal, token_budget - graph_used)
    return renumbered([*normal_kept, *graph_kept]), normal_used + graph_used


def fit_to_budget(sources: list[NumberedSource], token_budget: int) -> tuple[list[NumberedSource], int]:
    kept: list[NumberedSource] = []
    used = 0
    for source in sources:
        cost = estimate_tokens(source_header(source)) + estimate_tokens(source.content)
        if kept and used + cost > token_budget:
            break
        if not kept and cost > token_budget:
            trimmed = source.content[: max(token_budget * CHARACTERS_PER_TOKEN - len(source_header(source)), 0)]
            source = replace(source, content=trimmed)
            cost = token_budget
        kept.append(source)
        used += cost
    return kept, used


def chosen_graph(decision: RetrievalDecision | None) -> list[GraphCandidate]:
    return decision.chosen if decision is not None and decision.mode == "graph" else []


def context_source_trace(source: NumberedSource) -> dict[str, object]:
    entry: dict[str, object] = {
        "n": source.n,
        "chunk_id": source.chunk_id,
        "filename": source.filename,
        "page": source.page,
    }
    if source.origin == GRAPH_ORIGIN:
        entry.update(origin=GRAPH_ORIGIN, path=list(source.entity_path))
    return entry


def assemble_sources(
    hits: list[FusedHit], chunks: dict[int, SourceChunk], decision: RetrievalDecision | None, token_budget: int
) -> tuple[list[NumberedSource], int]:
    candidates = chosen_graph(decision)
    if decision is None or not candidates:
        return fit_to_budget(parent_sources(hits, chunks), token_budget)
    normal = parent_sources(hits, chunks)[: decision.normal_slots]
    graph = graph_sources(candidates, chunks, {source.chunk_id for source in normal})
    return fit_with_graph(normal, graph, token_budget)


async def build_context(
    ctx: RagContext, state: RagState, hits: list[FusedHit], decision: RetrievalDecision | None = None
) -> None:
    settings = ctx.deps.settings
    async with trace_step(ctx.run, "context", {"child_hits": len(hits)}) as step:
        wanted = [
            *{hit.chunk_id for hit in hits},
            *{hit.parent_id for hit in hits if hit.parent_id is not None},
            *(candidate.chunk_id for candidate in chosen_graph(decision)),
        ]
        chunks = await ctx.deps.retrieval.load_chunks(wanted, state.user_id)
        state.sources, state.context_tokens = assemble_sources(hits, chunks, decision, settings.rag_context_tokens)
        graph_count = sum(1 for source in state.sources if source.origin == GRAPH_ORIGIN)
        step.record(
            chunks=len(state.sources),
            approx_tokens=state.context_tokens,
            sources=[context_source_trace(source) for source in state.sources],
            **({"graph_sources": graph_count} if graph_count else {}),
        )


def sources_block(sources: Sequence[NumberedSource]) -> str:
    return "\n\n".join(wrapped_source(source) for source in sources)


def build_rag_prompt(
    history: Sequence[ChatMessage], query: str, sources: Sequence[NumberedSource], instruction: str = ""
) -> list[ChatMessage]:
    return [
        {"role": "system", "content": RAG_SYSTEM_PROMPT + sources_block(sources) + instruction},
        *history,
        {"role": "user", "content": query},
    ]


async def close_stream(iterator: AsyncIterator[str]) -> None:
    aclose = getattr(iterator, "aclose", None)
    if aclose is not None:
        await aclose()


async def generate(ctx: RagContext, state: RagState, instruction: str = "") -> None:
    async with trace_step(ctx.run, "generation", {"tier": ANSWER_TIER, "sources": len(state.sources)}) as step:
        prompt = build_rag_prompt(ctx.history, state.query, state.sources, instruction)
        deltas = aiter(ctx.deps.gateway.chat_stream(prompt, ANSWER_TIER))
        try:
            async for delta in deltas:
                await ctx.emit_token(delta)
        finally:
            await close_stream(deltas)
        state.answered_from_documents = True
        state.citations = ctx.citations()
        step.record(characters=len("".join(ctx.parts)), citations=len(state.citations))


async def answer_without_sources(ctx: RagContext, reason: str) -> None:
    async with trace_step(ctx.run, "generation", {"tier": ANSWER_TIER}) as step:
        await ctx.emit_token(NO_ANSWER_MESSAGE)
        step.record(skipped=reason, chat_requests=0)


async def decide_retrieval(
    ctx: RagContext, state: RagState, top: list[FusedHit], hits: list[FusedHit]
) -> RetrievalDecision | None:
    settings = ctx.deps.settings
    graph = ctx.deps.graph
    if not settings.graph_enabled or graph is None:
        return None
    data = {"hint": state.multi_hop_hint, "threshold": settings.graph_hint_threshold}
    async with trace_step(ctx.run, "decide_retrieval", data) as step:
        request = DecisionInput(state.query, state.user_id, state.document_ids, state.multi_hop_hint, top, hits)
        decision = await RetrievalDecider(graph, settings).decide(request)
        step.record(**decision.as_trace())
    return decision


async def gather_sources(
    ctx: RagContext,
    query: str,
    user_id: str,
    document_ids: list[str] | None,
    multi_hop_hint: float | None = None,
) -> RagState:
    settings = ctx.deps.settings
    state = RagState(query=query, user_id=user_id, document_ids=document_ids, multi_hop_hint=multi_hop_hint)
    ctx.state = state
    hits = await retrieve(ctx, state)
    state.hits = hits
    if not has_relevant_hits(hits, settings.rag_min_fused_score):
        state.no_sources_reason = "no relevant sources"
        return state
    top = hits[: settings.rag_top_n]
    state.retrieval_decision = await decide_retrieval(ctx, state, top, hits)
    if settings.rerank_with_llm:
        top = await rerank_hits(ctx, state, top)
    if settings.grade_chunks:
        top = await grade_hits(ctx, state, top)
        if not top:
            state.no_sources_reason = "every source was graded irrelevant"
            return state
    await build_context(ctx, state, top, state.retrieval_decision)
    if not state.sources:
        state.no_sources_reason = "no source text could be loaded"
    return state


async def rag_answer(
    ctx: RagContext,
    query: str,
    user_id: str,
    document_ids: list[str] | None,
    multi_hop_hint: float | None = None,
) -> RagState:
    state = await gather_sources(ctx, query, user_id, document_ids, multi_hop_hint)
    if state.no_sources_reason is not None:
        await answer_without_sources(ctx, state.no_sources_reason)
        return state
    await generate(ctx, state)
    return state
