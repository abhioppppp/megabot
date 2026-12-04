import json
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

import httpx
import structlog

from app.llm.circuit_breaker import CircuitBreakerRegistry
from app.llm.errors import LLMStreamInterrupted, ModelFailure, RetryableModelError
from app.llm.responses import raise_for_embedded_error
from app.llm.telemetry import CallMeter, report_call
from app.llm.types import LLMResult, MonotonicClock

logger = structlog.get_logger(__name__)

SSE_DATA_PREFIX = "data:"
SSE_DONE_MARKER = "[DONE]"


@dataclass
class StreamProgress:
    model: str
    finished: bool = False
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


@dataclass
class OpenedStream:
    response: httpx.Response
    lines: AsyncIterator[str]
    first_delta: str
    progress: StreamProgress


@dataclass
class StreamChunk:
    delta: str = ""
    done: bool = False
    payload: dict[str, Any] = field(default_factory=dict)


def parse_sse_line(line: str) -> StreamChunk | None:
    stripped = line.strip()
    if not stripped.startswith(SSE_DATA_PREFIX):
        return None
    data = stripped[len(SSE_DATA_PREFIX) :].strip()
    if data == SSE_DONE_MARKER:
        return StreamChunk(done=True)
    try:
        payload = json.loads(data)
    except json.JSONDecodeError:
        return None
    return StreamChunk(payload=payload) if isinstance(payload, dict) else None


def record_usage(progress: StreamProgress, payload: dict[str, Any]) -> None:
    usage = payload.get("usage")
    if isinstance(usage, dict):
        progress.prompt_tokens = usage.get("prompt_tokens", progress.prompt_tokens)
        progress.completion_tokens = usage.get("completion_tokens", progress.completion_tokens)
    if isinstance(payload.get("model"), str):
        progress.model = payload["model"]


def read_delta(progress: StreamProgress, payload: dict[str, Any]) -> str:
    raise_for_embedded_error(progress.model, payload)
    record_usage(progress, payload)
    choices = payload.get("choices") or []
    if not choices:
        return ""
    choice = choices[0]
    finish_reason = choice.get("finish_reason")
    if finish_reason == "error":
        raise RetryableModelError(progress.model, "stream reported finish_reason=error")
    if finish_reason is not None:
        progress.finished = True
    delta = choice.get("delta") or {}
    content = delta.get("content")
    return content if isinstance(content, str) else ""


async def read_until_first_delta(
    model: str, response: httpx.Response
) -> OpenedStream | None:
    progress = StreamProgress(model=model)
    lines = response.aiter_lines()
    async for line in lines:
        chunk = parse_sse_line(line)
        if chunk is None:
            continue
        if chunk.done:
            return None
        delta = read_delta(progress, chunk.payload)
        if delta:
            return OpenedStream(response, lines, delta, progress)
    return None


OpenStreamFunction = Callable[[CallMeter], Awaitable[tuple[OpenedStream, int]]]


class LLMStream:
    def __init__(
        self,
        open_stream: OpenStreamFunction,
        breakers: CircuitBreakerRegistry,
        clock: MonotonicClock = time.perf_counter,
        tier: str = "answer",
    ) -> None:
        self._open_stream = open_stream
        self._breakers = breakers
        self._clock = clock
        self._tier = tier
        self.result: LLMResult | None = None

    async def _report(
        self, meter: CallMeter, started: float, progress: StreamProgress | None, error: BaseException | None
    ) -> None:
        record = meter.build_record(
            "stream",
            self._tier,
            round((self._clock() - started) * 1000),
            final_model=None if progress is None else progress.model,
            prompt_tokens=None if progress is None else progress.prompt_tokens,
            completion_tokens=None if progress is None else progress.completion_tokens,
            error=error,
        )
        await report_call(record)

    def __aiter__(self) -> AsyncIterator[str]:
        return self._iterate()

    def _interrupted(self, model: str, parts: list[str], reason: str) -> LLMStreamInterrupted:
        self._breakers.for_model(model).record_failure()
        logger.warning(
            "llm_stream_interrupted", model=model, characters_sent=sum(map(len, parts)), reason=reason
        )
        return LLMStreamInterrupted(model, "".join(parts), reason)

    async def _remaining_deltas(self, opened: OpenedStream, parts: list[str]) -> AsyncIterator[str]:
        progress = opened.progress
        try:
            async for line in opened.lines:
                chunk = parse_sse_line(line)
                if chunk is None:
                    continue
                if chunk.done:
                    return
                delta = read_delta(progress, chunk.payload)
                if delta:
                    yield delta
        except ModelFailure as failure:
            raise self._interrupted(progress.model, parts, failure.reason) from failure
        except httpx.HTTPError as error:
            raise self._interrupted(progress.model, parts, f"{type(error).__name__}: {error}") from error
        if not progress.finished:
            raise self._interrupted(progress.model, parts, "connection closed before the stream finished")

    async def _iterate(self) -> AsyncIterator[str]:
        started = self._clock()
        meter = CallMeter()
        try:
            opened, attempts = await self._open_stream(meter)
        except BaseException as error:
            await self._report(meter, started, None, error)
            raise
        parts = [opened.first_delta]
        failure: BaseException | None = None
        try:
            yield opened.first_delta
            async for delta in self._remaining_deltas(opened, parts):
                parts.append(delta)
                yield delta
        except BaseException as error:
            failure = error
            raise
        finally:
            await opened.response.aclose()
            await self._report(meter, started, opened.progress, failure)
        progress = opened.progress
        self.result = LLMResult(
            text="".join(parts),
            model=progress.model,
            latency_ms=round((self._clock() - started) * 1000),
            attempts=attempts,
            prompt_tokens=progress.prompt_tokens,
            completion_tokens=progress.completion_tokens,
        )
