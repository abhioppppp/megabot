import hashlib
import math
from collections.abc import Sequence

from app.llm.types import EmbeddingResult
from app.services.retrieval import STOPWORDS, TOKEN_PATTERN

HASHED_MODEL = "eval/hashed-words"
HASHED_DIMENSION = 256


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


class HashedEmbedder:
    model = HASHED_MODEL

    async def embed_texts(self, texts: Sequence[str]) -> EmbeddingResult:
        vectors = [hashed_vector(text) for text in texts]
        return EmbeddingResult(vectors=vectors, model=HASHED_MODEL, cache_hits=0, requests=0, latency_ms=0)
