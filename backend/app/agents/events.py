import asyncio
import json
import time
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents.trace_context import current_node
from app.llm.telemetry import LLMCallRecord
from app.llm.types import MonotonicClock
from app.models import TraceEvent

EventType = Literal["token", "message_saved", "error", "done", "trace", "answer_reset"]

BUFFERED_EVENT_TYPES: frozenset[EventType] = frozenset({"token"})
LLM_CALL_NODE = "llm_call"
RUN_SUMMARY_NODE = "run_summary"
RunStatus = Literal["ok", "error", "cancelled"]


class StreamEvent(BaseModel):
    seq: int
    type: EventType
    payload: dict[str, Any]


EventQueue = asyncio.Queue[StreamEvent | None]


def encode_sse(event: StreamEvent) -> bytes:
    return f"data: {json.dumps(event.model_dump(mode='json'), ensure_ascii=False)}\n\n".encode()


async def next_trace_seq(session_factory: async_sessionmaker[AsyncSession], thread_id: str) -> int:
    async with session_factory() as session:
        highest = await session.scalar(
            select(func.max(TraceEvent.seq)).where(TraceEvent.thread_id == thread_id)
        )
    return (highest or 0) + 1


class TraceEventWriter:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        flush_interval_seconds: float,
        clock: MonotonicClock = time.monotonic,
    ) -> None:
        self._session_factory = session_factory
        self._flush_interval_seconds = flush_interval_seconds
        self._clock = clock
        self._pending: list[TraceEvent] = []
        self._last_flush = clock()

    def _flush_is_due(self, event_type: EventType) -> bool:
        if event_type not in BUFFERED_EVENT_TYPES:
            return True
        return self._clock() - self._last_flush >= self._flush_interval_seconds

    async def record(self, event: StreamEvent, thread_id: str, message_id: str) -> None:
        self._pending.append(
            TraceEvent(
                thread_id=thread_id,
                message_id=message_id,
                seq=event.seq,
                type=event.type,
                payload=event.payload,
            )
        )
        if self._flush_is_due(event.type):
            await self.flush()

    async def flush(self) -> None:
        self._last_flush = self._clock()
        if not self._pending:
            return
        rows, self._pending = self._pending, []
        async with self._session_factory() as session:
            session.add_all(rows)
            await session.commit()


@dataclass
class RunUsage:
    requests: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    llm_calls: int = 0

    def add(self, record: LLMCallRecord) -> None:
        self.requests += record.requests
        self.prompt_tokens += record.prompt_tokens or 0
        self.completion_tokens += record.completion_tokens or 0
        self.llm_calls += 1

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


def trace_payload(node: str, data: dict[str, Any], duration_ms: int | None, parent_node: str | None) -> dict[str, Any]:
    return {"node": node, "status": "end", "data": data, "duration_ms": duration_ms, "parent_node": parent_node}


class RunContext:
    def __init__(
        self,
        thread_id: str,
        message_id: str,
        start_seq: int,
        writer: TraceEventWriter,
        queue: EventQueue,
        clock: MonotonicClock = time.perf_counter,
    ) -> None:
        self.thread_id = thread_id
        self.message_id = message_id
        self._next_seq = start_seq
        self._writer = writer
        self._queue = queue
        self._clock = clock
        self._started = clock()
        self.usage = RunUsage()
        self._summary_emitted = False

    @property
    def run_id(self) -> str:
        return self.message_id

    def elapsed_ms(self) -> int:
        return round((self._clock() - self._started) * 1000)

    async def record_llm_call(self, record: LLMCallRecord) -> None:
        self.usage.add(record)
        payload = trace_payload(LLM_CALL_NODE, record.model_dump(mode="json"), record.latency_ms, current_node())
        await self.emit("trace", payload)

    async def emit_run_summary(self, route: str | None, status: RunStatus, quota_remaining: int | None) -> None:
        if self._summary_emitted:
            return
        self._summary_emitted = True
        duration = self.elapsed_ms()
        data = {
            "requests": self.usage.requests,
            "llm_calls": self.usage.llm_calls,
            "prompt_tokens": self.usage.prompt_tokens,
            "completion_tokens": self.usage.completion_tokens,
            "total_tokens": self.usage.total_tokens,
            "duration_ms": duration,
            "route": route,
            "status": status,
            "quota_remaining": quota_remaining,
        }
        await self.emit("trace", trace_payload(RUN_SUMMARY_NODE, data, duration, None))

    @property
    def last_seq(self) -> int:
        return self._next_seq - 1

    def _take_seq(self) -> int:
        seq = self._next_seq
        self._next_seq += 1
        return seq

    def _stamp_trace(self, payload: dict[str, Any]) -> dict[str, Any]:
        stamped = {**payload, "at_ms": self.elapsed_ms()}
        if stamped.get("run_id") is None:
            stamped["run_id"] = self.run_id
        return stamped

    async def emit(self, event_type: EventType, payload: dict[str, Any]) -> StreamEvent:
        if event_type == "trace":
            payload = self._stamp_trace(payload)
        event = StreamEvent(seq=self._take_seq(), type=event_type, payload=payload)
        await self._writer.record(event, self.thread_id, self.message_id)
        self._queue.put_nowait(event)
        return event

    async def close(self) -> None:
        try:
            await self._writer.flush()
        finally:
            self._queue.put_nowait(None)
