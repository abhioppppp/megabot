import asyncio
import json
import time
from typing import Any, Literal

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.llm.types import MonotonicClock
from app.models import TraceEvent

EventType = Literal["token", "message_saved", "error", "done", "trace"]

BUFFERED_EVENT_TYPES: frozenset[EventType] = frozenset({"token"})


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


class RunContext:
    def __init__(
        self,
        thread_id: str,
        message_id: str,
        start_seq: int,
        writer: TraceEventWriter,
        queue: EventQueue,
    ) -> None:
        self.thread_id = thread_id
        self.message_id = message_id
        self._next_seq = start_seq
        self._writer = writer
        self._queue = queue

    @property
    def last_seq(self) -> int:
        return self._next_seq - 1

    def _take_seq(self) -> int:
        seq = self._next_seq
        self._next_seq += 1
        return seq

    async def emit(self, event_type: EventType, payload: dict[str, Any]) -> StreamEvent:
        event = StreamEvent(seq=self._take_seq(), type=event_type, payload=payload)
        await self._writer.record(event, self.thread_id, self.message_id)
        self._queue.put_nowait(event)
        return event

    async def close(self) -> None:
        try:
            await self._writer.flush()
        finally:
            self._queue.put_nowait(None)
