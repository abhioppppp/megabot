import hashlib
import math
from collections.abc import Sequence
from dataclasses import dataclass, field

from pydantic import BaseModel

from app.llm.types import (
    ChatMessage,
    EmbeddingResult,
    LLMResult,
    StructuredResult,
    Tier,
)

FAKE_EMBEDDING_MODEL = "test/embedding-model:free"


def fake_vector(text: str, dimension: int) -> list[float]:
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    raw = [float(digest[index % len(digest)] + 1) for index in range(dimension)]
    norm = math.sqrt(sum(value * value for value in raw))
    return [value / norm for value in raw]


@dataclass
class FakeEmbedder:
    dimension: int = 1024
    model: str = FAKE_EMBEDDING_MODEL
    calls: list[list[str]] = field(default_factory=list)
    error: Exception | None = None

    async def embed_texts(self, texts: Sequence[str]) -> EmbeddingResult:
        if self.error is not None:
            raise self.error
        self.calls.append(list(texts))
        return EmbeddingResult(
            vectors=[fake_vector(text, self.dimension) for text in texts],
            model=self.model,
            cache_hits=0,
            requests=1 if texts else 0,
            latency_ms=0,
        )


@dataclass
class FakeGateway:
    replies: list[BaseModel | Exception] = field(default_factory=list)
    calls: list[tuple[str, list[ChatMessage], Tier]] = field(default_factory=list)

    async def generate_structured[SchemaType: BaseModel](
        self, schema: type[SchemaType], messages: Sequence[ChatMessage], tier: Tier
    ) -> StructuredResult[SchemaType]:
        self.calls.append((schema.__name__, list(messages), tier))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        value = schema.model_validate(reply.model_dump())
        return StructuredResult(value, [LLMResult(text="{}", model="test/router-a:free", latency_ms=1, attempts=1)])
