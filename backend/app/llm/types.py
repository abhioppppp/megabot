from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Literal, TypedDict

from pydantic import BaseModel

Tier = Literal["router", "answer"]

MessageRole = Literal["system", "user", "assistant"]


def to_message_role(role: str) -> MessageRole:
    if role == "user":
        return "user"
    if role == "assistant":
        return "assistant"
    return "system"

SleepFunction = Callable[[float], Awaitable[None]]
MonotonicClock = Callable[[], float]


class ChatMessage(TypedDict):
    role: MessageRole
    content: str


@dataclass(frozen=True)
class LLMResult:
    text: str
    model: str
    latency_ms: int
    attempts: int
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


@dataclass(frozen=True)
class StructuredResult[SchemaType: BaseModel]:
    value: SchemaType
    calls: list[LLMResult] = field(default_factory=list)


@dataclass(frozen=True)
class EmbeddingResult:
    vectors: list[list[float]]
    model: str
    cache_hits: int
    requests: int
    latency_ms: int
    prompt_tokens: int | None = None
