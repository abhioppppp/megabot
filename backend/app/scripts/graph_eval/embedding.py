import hashlib
import math
from collections.abc import Sequence
from typing import Protocol

from app.llm.embeddings import content_hash
from app.llm.types import EmbeddingResult
from app.services.retrieval import STOPWORDS, TOKEN_PATTERN

HASHED_MODEL = "eval/hashed-words"
HASHED_DIMENSION = 256


class MissingVector(KeyError):
    pass


class VectorSource(Protocol):
    @property
    def model(self) -> str: ...

    @property
    def dimension(self) -> int: ...

    @property
    def label(self) -> str: ...

    def vector_for(self, text: str) -> list[float]: ...

    async def embed_texts(self, texts: Sequence[str]) -> EmbeddingResult: ...


def word_bucket(word: str, dimension: int) -> int:
    return int.from_bytes(hashlib.sha256(word.encode("utf-8")).digest()[:4], "big") % dimension


def hashed_vector(text: str, dimension: int = HASHED_DIMENSION) -> list[float]:
    vector = [0.0] * dimension
    for word in TOKEN_PATTERN.findall(text.casefold()):
        if word not in STOPWORDS:
            vector[word_bucket(word, dimension)] += 1.0
    norm = math.sqrt(sum(value * value for value in vector))
    if norm == 0:
        vector[0] = 1.0
        return vector
    return [value / norm for value in vector]


class HashedVectors:
    model = HASHED_MODEL
    dimension = HASHED_DIMENSION
    label = "hashed words (offline, no requests)"

    def vector_for(self, text: str) -> list[float]:
        return hashed_vector(text, self.dimension)

    async def embed_texts(self, texts: Sequence[str]) -> EmbeddingResult:
        vectors = [self.vector_for(text) for text in texts]
        return EmbeddingResult(vectors=vectors, model=self.model, cache_hits=0, requests=0, latency_ms=0)


class StoredVectors:
    def __init__(self, model: str, dimension: int, vectors_by_hash: dict[str, list[float]]) -> None:
        self.model = model
        self.dimension = dimension
        self.label = f"{model} (saved vectors, no requests during the run)"
        self._vectors_by_hash = vectors_by_hash

    def vector_for(self, text: str) -> list[float]:
        vector = self._vectors_by_hash.get(content_hash(text))
        if vector is None:
            raise MissingVector(f"No saved vector for: {text[:60]}")
        return vector

    async def embed_texts(self, texts: Sequence[str]) -> EmbeddingResult:
        vectors = [self.vector_for(text) for text in texts]
        return EmbeddingResult(vectors=vectors, model=self.model, cache_hits=len(texts), requests=0, latency_ms=0)
