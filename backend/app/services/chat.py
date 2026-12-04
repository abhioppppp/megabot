import asyncio
from collections.abc import AsyncIterable, AsyncIterator, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

import structlog
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents.events import (
    EventQueue,
    RunContext,
    TraceEventWriter,
    encode_sse,
    next_trace_seq,
)
from app.core.config import Settings
from app.llm.errors import (
    AllModelsFailed,
    LLMConfigurationError,
    LLMError,
    LLMStreamInterrupted,
    QuotaExceeded,
    RateLimitWaitExceeded,
)
from app.llm.types import ChatMessage, MessageRole, Tier
from app.models import Message

logger = structlog.get_logger(__name__)

ANSWER_TIER: Tier = "answer"

SYSTEM_PROMPT = (
    "You are Megabot, a helpful assistant. Answer clearly and concisely. "
    "Use Markdown for structure and fenced code blocks with a language tag for code."
)


class StreamingGateway(Protocol):
    def chat_stream(self, messages: Sequence[ChatMessage], tier: Tier) -> AsyncIterable[str]: ...


class ChatFailure(BaseModel):
    code: str
    message: str
    reset_at: datetime | None = None


@dataclass(frozen=True)
class ChatTurn:
    context: RunContext
    gateway: StreamingGateway
    session_factory: async_sessionmaker[AsyncSession]
    prompt: list[ChatMessage]


def chat_role(role: str) -> MessageRole:
    if role == "user":
        return "user"
    if role == "assistant":
        return "assistant"
    return "system"


def build_prompt(history: Sequence[Message]) -> list[ChatMessage]:
    prompt: list[ChatMessage] = [{"role": "system", "content": SYSTEM_PROMPT}]
    prompt.extend({"role": chat_role(message.role), "content": message.content} for message in history)
    return prompt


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


async def close_iterator(iterator: AsyncIterator[str]) -> None:
    aclose = getattr(iterator, "aclose", None)
    if aclose is not None:
        await aclose()


async def stream_reply(turn: ChatTurn, parts: list[str]) -> None:
    deltas = aiter(turn.gateway.chat_stream(turn.prompt, ANSWER_TIER))
    try:
        async for delta in deltas:
            parts.append(delta)
            await turn.context.emit("token", {"text": delta})
    finally:
        await close_iterator(deltas)


async def save_reply(turn: ChatTurn, parts: list[str]) -> None:
    content = "".join(parts)
    if not content.strip():
        return
    async with turn.session_factory() as session:
        message = Message(thread_id=turn.context.thread_id, role="assistant", content=content)
        session.add(message)
        await session.commit()
    await turn.context.emit("message_saved", {"message_id": message.id})


async def finish_cancelled_turn(turn: ChatTurn, parts: list[str]) -> None:
    try:
        await save_reply(turn, parts)
        await turn.context.emit("done", {})
    except Exception:
        logger.exception("chat_cancel_cleanup_failed", thread_id=turn.context.thread_id)


async def report_failure(turn: ChatTurn, parts: list[str], error: Exception) -> None:
    failure = describe_failure(error)
    if failure.code == "internal_error":
        logger.exception("chat_turn_failed", thread_id=turn.context.thread_id)
    else:
        logger.warning("chat_turn_failed", thread_id=turn.context.thread_id, code=failure.code)
    await save_reply(turn, parts)
    await turn.context.emit("error", failure.model_dump(mode="json", exclude_none=True))


async def run_chat_turn(turn: ChatTurn) -> None:
    parts: list[str] = []
    try:
        await stream_reply(turn, parts)
    except asyncio.CancelledError:
        await finish_cancelled_turn(turn, parts)
        raise
    except Exception as error:
        await report_failure(turn, parts, error)
    else:
        await save_reply(turn, parts)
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
    prompt: list[ChatMessage],
    gateway: StreamingGateway,
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
    active_runs: ActiveRuns,
) -> LaunchedRun:
    queue: EventQueue = asyncio.Queue()
    context = RunContext(
        thread_id=thread_id,
        message_id=user_message_id,
        start_seq=await next_trace_seq(session_factory, thread_id),
        writer=TraceEventWriter(session_factory, settings.trace_flush_interval_seconds),
        queue=queue,
    )
    turn = ChatTurn(context, gateway, session_factory, prompt)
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
