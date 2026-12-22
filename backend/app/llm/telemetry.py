from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Literal, Protocol

from pydantic import BaseModel

CallKind = Literal["chat", "stream", "embedding", "decision"]
ERROR_CHARACTERS = 300


class LLMCallRecord(BaseModel):
    kind: CallKind
    tier: str
    model: str | None
    first_model: str | None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    latency_ms: int
    requests: int
    retries: int
    fallback: bool
    cache_hits: int | None = None
    ok: bool = True
    error: str | None = None


class CallRecorder(Protocol):
    async def record_llm_call(self, record: LLMCallRecord) -> None: ...


@dataclass
class CallMeter:
    first_model: str | None = None
    requests: int = 0
    models: list[str] = field(default_factory=list)

    def record_request(self, model: str) -> None:
        self.requests += 1
        self.models.append(model)

    def used_fallback(self) -> bool:
        if not self.models:
            return False
        return len(set(self.models)) > 1 or self.models[-1] != self.first_model

    def build_record(
        self,
        kind: CallKind,
        tier: str,
        latency_ms: int,
        final_model: str | None = None,
        prompt_tokens: int | None = None,
        completion_tokens: int | None = None,
        cache_hits: int | None = None,
        error: BaseException | None = None,
    ) -> LLMCallRecord:
        model = final_model if final_model is not None else (self.models[-1] if self.models else None)
        return LLMCallRecord(
            kind=kind,
            tier=tier,
            model=model,
            first_model=self.first_model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            latency_ms=latency_ms,
            requests=self.requests,
            retries=max(self.requests - 1, 0),
            fallback=self.used_fallback(),
            cache_hits=cache_hits,
            ok=error is None,
            error=None if error is None else describe_error(error),
        )


def describe_error(error: BaseException) -> str:
    text = str(error)
    return f"{type(error).__name__}: {text}"[:ERROR_CHARACTERS] if text else type(error).__name__


_current_recorder: ContextVar[CallRecorder | None] = ContextVar("llm_call_recorder", default=None)


@contextmanager
def recording_calls(recorder: CallRecorder) -> Iterator[None]:
    token = _current_recorder.set(recorder)
    try:
        yield
    finally:
        _current_recorder.reset(token)


async def report_call(record: LLMCallRecord) -> None:
    recorder = _current_recorder.get()
    if recorder is not None:
        await recorder.record_llm_call(record)
