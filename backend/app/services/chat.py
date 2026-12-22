import asyncio
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

import structlog
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents.events import (
    EventQueue,
    RunContext,
    RunStatus,
    TraceEventWriter,
    encode_sse,
    next_trace_seq,
)
from app.agents.graph.builder import ChatGraph, run_turn
from app.agents.graph.nodes import read_plan
from app.agents.graph.runtime import (
    ChatMode,
    GraphContext,
    GraphDependencies,
    GraphState,
)
from app.agents.known_prompts import known_prompts
from app.agents.output_guard import GuardedRun, GuardOutcome, StreamScrubber
from app.agents.trace import trace_step
from app.core.config import Settings
from app.llm.errors import (
    AllModelsFailed,
    LLMConfigurationError,
    LLMError,
    LLMStreamInterrupted,
    QuotaExceeded,
    RateLimitWaitExceeded,
)
from app.llm.quota import QuotaStatus
from app.llm.telemetry import recording_calls
from app.llm.types import ChatMessage, to_message_role
from app.models import Message
from app.schemas.threads import Citation
from app.services.answer_cache import (
    AnswerCache,
    AnswerToStore,
    CacheMatch,
    CacheScope,
    QueryEmbedding,
)
from app.services.graph_retrieval import graph_cache_marker
from app.services.message_extra import pack_extra, unpack_extra
from app.services.summary_memory import update_thread_summary

logger = structlog.get_logger(__name__)


class QuotaReader(Protocol):
    async def status(self) -> QuotaStatus: ...


class ChatFailure(BaseModel):
    code: str
    message: str
    reset_at: datetime | None = None


@dataclass(frozen=True)
class TurnRequest:
    question: str
    user_id: str
    mode: ChatMode
    history: list[ChatMessage]
    document_ids: list[str] | None = None
    history_from_request: bool = False
    skip_cache_lookup: bool = False


@dataclass
class TurnSafeguards:
    guard: GuardedRun | None = None
    guard_outcome: GuardOutcome | None = None
    cache_scope: CacheScope | None = None
    query_embedding: QueryEmbedding | None = None
    served_from_cache: bool = False
    final_state: GraphState | None = None


@dataclass(frozen=True)
class ChatTurn:
    context: RunContext
    session_factory: async_sessionmaker[AsyncSession]
    graph: ChatGraph
    graph_context: GraphContext
    request: TurnRequest
    quota: QuotaReader | None = None
    safeguards: TurnSafeguards = field(default_factory=TurnSafeguards)

    def parts(self) -> list[str]:
        return self.graph_context.output.parts

    def reply_text(self) -> str:
        guard = self.safeguards.guard
        return guard.text if guard is not None else "".join(self.parts())

    @property
    def settings(self) -> Settings:
        return self.graph_context.deps.settings

    def citations(self) -> list[dict[str, Any]]:
        return [citation.model_dump(mode="json") for citation in self.graph_context.output.citations]

    def extra(self) -> dict[str, Any] | None:
        extra = self.graph_context.output.extra
        return None if extra is None else extra.model_dump(mode="json")

    def tool(self) -> dict[str, Any] | None:
        tool = self.graph_context.output.tool_extra
        return None if tool is None else tool.model_dump(mode="json")

    def stored_extra(self) -> dict[str, Any] | None:
        output = self.graph_context.output
        return pack_extra(output.extra, output.tool_extra)


def history_messages(history: Sequence[Message]) -> list[ChatMessage]:
    return [{"role": to_message_role(message.role), "content": message.content} for message in history]


def describe_failure(error: BaseException) -> ChatFailure:
    if isinstance(error, QuotaExceeded):
        return ChatFailure(
            code="quota_exceeded",
            message="The daily OpenRouter quota is used up.",
            reset_at=error.resets_at,
        )
    if isinstance(error, RateLimitWaitExceeded):
        return ChatFailure(
            code="rate_limited",
            message="Too many requests this minute. Wait a moment and try again.",
        )
    if isinstance(error, AllModelsFailed):
        return ChatFailure(code="llm_unavailable", message=f"No model could answer right now. {error}")
    if isinstance(error, LLMStreamInterrupted):
        return ChatFailure(
            code="stream_interrupted",
            message="The reply was cut off because the connection to the model broke.",
        )
    if isinstance(error, LLMConfigurationError):
        return ChatFailure(code="llm_not_configured", message=str(error))
    if isinstance(error, LLMError):
        return ChatFailure(code="llm_error", message=str(error))
    return ChatFailure(code="internal_error", message="Something went wrong while answering.")


async def embed_question(turn: ChatTurn) -> QueryEmbedding | None:
    try:
        embedded = await turn.graph_context.deps.retrieval.embed_query(turn.request.question)
    except LLMError:
        logger.warning("semantic_cache_embedding_failed", thread_id=turn.context.thread_id, exc_info=True)
        return None
    return QueryEmbedding(vector=list(embedded.vectors[0]), model=embedded.model)


async def find_cached(turn: ChatTurn, cache: AnswerCache, scope: CacheScope) -> CacheMatch | None:
    match = await cache.find_exact(scope)
    if match is not None or not turn.settings.semantic_cache:
        return match
    embedding = await embed_question(turn)
    turn.safeguards.query_embedding = embedding
    if embedding is None:
        return None
    return await cache.find_similar(scope, embedding, turn.settings.semantic_cache_threshold)


async def replay_cached(turn: ChatTurn, match: CacheMatch) -> None:
    cached = match.answer
    output = turn.graph_context.output
    output.route = cached.route
    output.citations = [Citation.model_validate(item) for item in cached.citations]
    output.extra, output.tool_extra = unpack_extra(cached.extra)
    data = {
        "match": match.kind,
        "similarity": match.similarity,
        "route": cached.route,
        "cached_question": cached.question,
        "requests_saved": cached.requests_spent,
    }
    async with trace_step(turn.graph_context.run, "cache_hit", data) as step:
        step.record(**data, chat_requests=0)
    await turn.graph_context.emit_token(cached.answer)


async def serve_from_cache(turn: ChatTurn) -> bool:
    if not turn.settings.cache_enabled:
        return False
    request = turn.request
    cache = AnswerCache(turn.session_factory)
    scope = await cache.scope_for(
        request.user_id, request.mode, request.question, request.document_ids, graph_cache_marker(turn.settings)
    )
    turn.safeguards.cache_scope = scope
    match = None if request.skip_cache_lookup else await find_cached(turn, cache, scope)
    if match is None:
        data = {
            "semantic": turn.settings.semantic_cache,
            "mode": request.mode,
            "bypassed": request.skip_cache_lookup,
        }
        async with trace_step(turn.graph_context.run, "cache_miss", data) as step:
            step.record(**data, embedded=turn.safeguards.query_embedding is not None)
        return False
    turn.safeguards.served_from_cache = True
    await replay_cached(turn, match)
    return True


async def answer(turn: ChatTurn) -> None:
    if await serve_from_cache(turn):
        return
    request = turn.request
    turn.safeguards.final_state = await run_turn(
        turn.graph, turn.graph_context, request.question, turn.context.thread_id, request.user_id, request.mode
    )


async def settle_guard(turn: ChatTurn) -> None:
    guard = turn.safeguards.guard
    if guard is None or turn.safeguards.guard_outcome is not None:
        return
    outcome = await guard.finish()
    turn.safeguards.guard_outcome = outcome
    if not outcome.acted:
        return
    data = {"scrubbed": outcome.scrubbed, "blocked": outcome.blocked}
    async with trace_step(turn.context, "guard_applied", data) as step:
        step.record(**data, chat_requests=0)


async def save_reply(turn: ChatTurn) -> None:
    content = turn.reply_text()
    if not content.strip():
        return
    citations = turn.citations()
    extra = turn.extra()
    tool = turn.tool()
    async with turn.session_factory() as session:
        message = Message(
            thread_id=turn.context.thread_id,
            role="assistant",
            content=content,
            citations=citations or None,
            extra=turn.stored_extra(),
        )
        session.add(message)
        await session.commit()
    await turn.context.emit("message_saved", {"message_id": message.id, "citations": citations, "extra": extra, "tool": tool})


def depends_on_history(turn: ChatTurn, state: GraphState) -> bool:
    request = turn.request
    if not request.history:
        return False
    if request.mode != "auto":
        return True
    plan = read_plan(state)
    return plan.route == "chat" or bool(plan.rewritten_query.strip())


def is_cacheable(turn: ChatTurn) -> bool:
    safeguards = turn.safeguards
    state = safeguards.final_state
    output = turn.graph_context.output
    if safeguards.cache_scope is None or safeguards.served_from_cache or state is None:
        return False
    if state.get("errors") or output.route in (None, "refused") or not turn.reply_text().strip():
        return False
    if safeguards.guard_outcome is not None and safeguards.guard_outcome.blocked:
        return False
    if turn.settings.critic_enabled and output.critic_grounded is False:
        return False
    return not depends_on_history(turn, state)


async def remember_answer(turn: ChatTurn) -> None:
    scope = turn.safeguards.cache_scope
    if scope is None or not is_cacheable(turn):
        return
    answer_to_store = AnswerToStore(
        question=turn.request.question,
        route=turn.graph_context.output.route,
        answer=turn.reply_text(),
        citations=turn.citations(),
        extra=turn.stored_extra(),
        requests_spent=turn.context.usage.requests,
        embedding=turn.safeguards.query_embedding,
    )
    await AnswerCache(turn.session_factory).store(scope, answer_to_store)


async def summarize_if_due(turn: ChatTurn) -> None:
    if not turn.settings.summary_memory:
        return
    deps = turn.graph_context.deps
    await update_thread_summary(
        turn.context, deps.sql_planner, turn.session_factory, turn.context.thread_id, turn.settings
    )


async def after_successful_turn(turn: ChatTurn) -> None:
    try:
        await remember_answer(turn)
        await summarize_if_due(turn)
    except SQLAlchemyError:
        logger.exception("chat_follow_up_failed", thread_id=turn.context.thread_id)


async def quota_remaining(quota: QuotaReader | None) -> int | None:
    if quota is None:
        return None
    try:
        status = await quota.status()
    except (SQLAlchemyError, OSError):
        logger.warning("run_summary_quota_unavailable", exc_info=True)
        return None
    return status.remaining


async def emit_summary(turn: ChatTurn, status: RunStatus) -> None:
    remaining = await quota_remaining(turn.quota)
    await turn.context.emit_run_summary(turn.graph_context.output.route, status, remaining)


async def finish_cancelled_turn(turn: ChatTurn) -> None:
    try:
        await settle_guard(turn)
        await save_reply(turn)
        await emit_summary(turn, "cancelled")
        await turn.context.emit("done", {})
    except Exception:
        logger.exception("chat_cancel_cleanup_failed", thread_id=turn.context.thread_id)


async def report_failure(turn: ChatTurn, failure: ChatFailure) -> None:
    await settle_guard(turn)
    await save_reply(turn)
    await turn.context.emit("error", failure.model_dump(mode="json", exclude_none=True))


async def run_chat_turn(turn: ChatTurn) -> None:
    status: RunStatus = "ok"
    with recording_calls(turn.context):
        try:
            await answer(turn)
            await settle_guard(turn)
        except asyncio.CancelledError:
            await finish_cancelled_turn(turn)
            raise
        except Exception as error:
            failure = describe_failure(error)
            if failure.code == "internal_error":
                logger.exception("chat_turn_failed", thread_id=turn.context.thread_id)
            else:
                logger.warning("chat_turn_failed", thread_id=turn.context.thread_id, code=failure.code)
            status = "error"
            await report_failure(turn, failure)
        else:
            await save_reply(turn)
            await after_successful_turn(turn)
    await emit_summary(turn, status)
    await turn.context.emit("done", {})


class ActiveRuns:
    def __init__(self) -> None:
        self._thread_ids: set[str] = set()
        self._tasks: set[asyncio.Task[None]] = set()

    def is_running(self, thread_id: str) -> bool:
        return thread_id in self._thread_ids

    def claim(self, thread_id: str) -> bool:
        if thread_id in self._thread_ids:
            return False
        self._thread_ids.add(thread_id)
        return True

    def release(self, thread_id: str) -> None:
        self._thread_ids.discard(thread_id)

    def track(self, task: asyncio.Task[None]) -> None:
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def cancel_all(self) -> None:
        for task in list(self._tasks):
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)


@dataclass(frozen=True)
class LaunchedRun:
    queue: EventQueue
    task: asyncio.Task[None]


async def execute_run(turn: ChatTurn, active_runs: ActiveRuns) -> None:
    try:
        await run_chat_turn(turn)
    except Exception:
        logger.exception("chat_run_crashed", thread_id=turn.context.thread_id)
    finally:
        try:
            await turn.context.close()
        finally:
            active_runs.release(turn.context.thread_id)


async def launch_chat_run(
    thread_id: str,
    user_message_id: str,
    request: TurnRequest,
    graph: ChatGraph,
    deps: GraphDependencies,
    settings: Settings,
    active_runs: ActiveRuns,
    quota: QuotaReader | None = None,
) -> LaunchedRun:
    session_factory = deps.session_factory
    queue: EventQueue = asyncio.Queue()
    context = RunContext(
        thread_id=thread_id,
        message_id=user_message_id,
        start_seq=await next_trace_seq(session_factory, thread_id),
        writer=TraceEventWriter(session_factory, settings.trace_flush_interval_seconds),
        queue=queue,
    )
    safeguards = TurnSafeguards()
    if settings.output_guard:
        safeguards.guard = GuardedRun(context, StreamScrubber(request.question), known_prompts())
    graph_context = GraphContext(
        run=safeguards.guard or context,
        deps=deps,
        history=request.history,
        document_ids=request.document_ids,
        history_from_request=request.history_from_request,
    )
    turn = ChatTurn(context, session_factory, graph, graph_context, request, quota, safeguards)
    task = asyncio.create_task(execute_run(turn, active_runs))
    active_runs.track(task)
    return LaunchedRun(queue, task)


async def stream_run_events(run: LaunchedRun) -> AsyncIterator[bytes]:
    finished = False
    try:
        while (event := await run.queue.get()) is not None:
            yield encode_sse(event)
        finished = True
    finally:
        if not finished:
            run.task.cancel()
