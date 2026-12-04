import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field

from app.agents.events import EventType

TraceStatus = Literal["start", "end"]


class TraceEvent(BaseModel):
    node: str
    status: TraceStatus
    data: dict[str, Any] = Field(default_factory=dict)
    duration_ms: int | None = None


class TraceEmitter(Protocol):
    async def emit(self, event_type: EventType, payload: dict[str, Any]) -> Any: ...


class TraceStep:
    def __init__(self) -> None:
        self.data: dict[str, Any] = {}

    def record(self, **values: Any) -> None:
        self.data.update(values)


async def emit_trace(emitter: TraceEmitter, event: TraceEvent) -> None:
    await emitter.emit("trace", event.model_dump(mode="json"))


@asynccontextmanager
async def trace_step(emitter: TraceEmitter, node: str, data: dict[str, Any] | None = None) -> AsyncIterator[TraceStep]:
    await emit_trace(emitter, TraceEvent(node=node, status="start", data=data or {}))
    started = time.perf_counter()
    step = TraceStep()
    try:
        yield step
    except BaseException as error:
        step.record(error=f"{type(error).__name__}: {error}")
        await emit_trace(emitter, TraceEvent(node=node, status="end", data=step.data, duration_ms=elapsed_ms(started)))
        raise
    await emit_trace(emitter, TraceEvent(node=node, status="end", data=step.data, duration_ms=elapsed_ms(started)))


def elapsed_ms(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)
