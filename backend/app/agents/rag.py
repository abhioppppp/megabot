from collections.abc import AsyncIterable, AsyncIterator, Sequence
from dataclasses import dataclass, field, replace
from typing import Protocol

from pydantic import BaseModel, Field

from app.agents.trace import TraceEmitter, trace_step
from app.agents.untrusted import UNTRUSTED_RULE, wrap_source
from app.core.config import Settings
from app.llm.errors import LLMError
from app.llm.types import ChatMessage, StructuredResult, Tier
from app.schemas.threads import Citation
from app.services.citations import NumberedSource, make_snippet, map_citations
from app.services.retrieval import FusedHit, RetrievalService, SourceChunk

ANSWER_TIER: Tier = "answer"
STRUCTURED_TIER: Tier = "router"
CHARACTERS_PER_TOKEN = 4
TRACE_TOP_HITS = 10
RERANK_PREVIEW_CHARACTERS = 500

NO_ANSWER_MESSAGE = (
    "I couldn't find the answer in your documents. Try rephrasing the question, choosing other "
    "documents, or turning off **Use documents** to ask without them."
)

RAG_SYSTEM_PROMPT = (
    "You are GenWorksBot. Answer the user's latest question using only the numbered sources below. "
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


@dataclass
class RagState:
    query: str
    user_id: str
    document_ids: list[str] | None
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


async def build_context(ctx: RagContext, state: RagState, hits: list[FusedHit]) -> None:
    settings = ctx.deps.settings
    async with trace_step(ctx.run, "context", {"child_hits": len(hits)}) as step:
        wanted = [*{hit.chunk_id for hit in hits}, *{hit.parent_id for hit in hits if hit.parent_id is not None}]
        chunks = await ctx.deps.retrieval.load_chunks(wanted, state.user_id)
        state.sources, state.context_tokens = fit_to_budget(parent_sources(hits, chunks), settings.rag_context_tokens)
        step.record(
            chunks=len(state.sources),
            approx_tokens=state.context_tokens,
            sources=[
                {"n": source.n, "chunk_id": source.chunk_id, "filename": source.filename, "page": source.page}
                for source in state.sources
            ],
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


async def gather_sources(ctx: RagContext, query: str, user_id: str, document_ids: list[str] | None) -> RagState:
    settings = ctx.deps.settings
    state = RagState(query=query, user_id=user_id, document_ids=document_ids)
    ctx.state = state
    hits = await retrieve(ctx, state)
    state.hits = hits
    if not has_relevant_hits(hits, settings.rag_min_fused_score):
        state.no_sources_reason = "no relevant sources"
        return state
    top = hits[: settings.rag_top_n]
    if settings.rerank_with_llm:
        top = await rerank_hits(ctx, state, top)
    if settings.grade_chunks:
        top = await grade_hits(ctx, state, top)
        if not top:
            state.no_sources_reason = "every source was graded irrelevant"
            return state
    await build_context(ctx, state, top)
    if not state.sources:
        state.no_sources_reason = "no source text could be loaded"
    return state


async def rag_answer(ctx: RagContext, query: str, user_id: str, document_ids: list[str] | None) -> RagState:
    state = await gather_sources(ctx, query, user_id, document_ids)
    if state.no_sources_reason is not None:
        await answer_without_sources(ctx, state.no_sources_reason)
        return state
    await generate(ctx, state)
    return state
