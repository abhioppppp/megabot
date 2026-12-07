import asyncio
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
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
from app.agents.graph.runtime import ChatMode, GraphContext, GraphDependencies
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
from app.services.message_extra import pack_extra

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


@dataclass(frozen=True)
class ChatTurn:
    context: RunContext
    session_factory: async_sessionmaker[AsyncSession]
    graph: ChatGraph
    graph_context: GraphContext
    request: TurnRequest
    quota: QuotaReader | None = None

    def parts(self) -> list[str]:
        return self.graph_context.output.parts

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


async def answer(turn: ChatTurn) -> None:
    request = turn.request
    await run_turn(turn.graph, turn.graph_context, request.question, turn.context.thread_id, request.user_id, request.mode)


async def save_reply(turn: ChatTurn, parts: list[str]) -> None:
    content = "".join(parts)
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


async def finish_cancelled_turn(turn: ChatTurn, parts: list[str]) -> None:
    try:
        await save_reply(turn, parts)
        await emit_summary(turn, "cancelled")
        await turn.context.emit("done", {})
    except Exception:
        logger.exception("chat_cancel_cleanup_failed", thread_id=turn.context.thread_id)


async def report_failure(turn: ChatTurn, parts: list[str], failure: ChatFailure) -> None:
    await save_reply(turn, parts)
    await turn.context.emit("error", failure.model_dump(mode="json", exclude_none=True))


async def run_chat_turn(turn: ChatTurn) -> None:
    parts = turn.parts()
    status: RunStatus = "ok"
    with recording_calls(turn.context):
        try:
            await answer(turn)
        except asyncio.CancelledError:
            await finish_cancelled_turn(turn, parts)
            raise
        except Exception as error:
            failure = describe_failure(error)
            if failure.code == "internal_error":
                logger.exception("chat_turn_failed", thread_id=turn.context.thread_id)
            else:
                logger.warning("chat_turn_failed", thread_id=turn.context.thread_id, code=failure.code)
            status = "error"
            await report_failure(turn, parts, failure)
        else:
            await save_reply(turn, parts)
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
    graph_context = GraphContext(run=context, deps=deps, history=request.history, document_ids=request.document_ids)
    turn = ChatTurn(context, session_factory, graph, graph_context, request, quota)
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
