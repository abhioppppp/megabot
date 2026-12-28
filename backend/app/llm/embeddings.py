import hashlib
import math
import struct
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.llm.attempts import FallbackRunner
from app.llm.errors import EmbeddingDimensionError, LLMConfigurationError, ModelRejected
from app.llm.local_embeddings import LocalEmbeddingModel
from app.llm.responses import (
    raise_for_embedded_error,
    raise_for_failed_response,
    read_json_body,
    transport_failure,
)
from app.llm.telemetry import CallMeter, report_call
from app.llm.types import EmbeddingResult, MonotonicClock
from app.models import EmbeddingCache
from app.models.base import utc_now

EMBEDDINGS_PATH = "embeddings"
CACHE_LOOKUP_CHUNK_SIZE = 500
EMBEDDING_TIER = "embedding"


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def truncate_and_normalize(vector: Sequence[float], dimension: int) -> list[float]:
    if len(vector) < dimension:
        raise EmbeddingDimensionError(
            f"The model returned {len(vector)} dimensions but EMBEDDING_DIM is {dimension}"
        )
    truncated = [float(value) for value in vector[:dimension]]
    norm = math.sqrt(sum(value * value for value in truncated))
    if norm == 0.0:
        raise EmbeddingDimensionError("The model returned an all-zero vector")
    return [value / norm for value in truncated]


def with_prefix(prefix: str, text: str) -> str:
    return f"{prefix.strip()} {text}" if prefix.strip() else text


def pack_vector(vector: Sequence[float]) -> bytes:
    return struct.pack(f"<{len(vector)}f", *vector)


def unpack_vector(blob: bytes) -> list[float]:
    return list(struct.unpack(f"<{len(blob) // 4}f", blob))


def as_float32(vector: Sequence[float]) -> list[float]:
    return unpack_vector(pack_vector(vector))


def batched[ItemType](items: Sequence[ItemType], size: int) -> list[Sequence[ItemType]]:
    return [items[start : start + size] for start in range(0, len(items), size)]


@dataclass(frozen=True)
class EmbeddingBatch:
    vectors: list[list[float]]
    prompt_tokens: int | None


def read_embedding_batch(model: str, body: Any, expected_count: int) -> EmbeddingBatch:
    if not isinstance(body, dict):
        raise ModelRejected(model, "response body is not a JSON object")
    raise_for_embedded_error(model, body)
    items = body.get("data")
    if not isinstance(items, list) or len(items) != expected_count:
        raise ModelRejected(model, f"expected {expected_count} embeddings in the response")
    ordered = sorted(items, key=lambda item: item.get("index", 0))
    vectors = [item.get("embedding") for item in ordered]
    if not all(isinstance(vector, list) for vector in vectors):
        raise ModelRejected(model, "an embedding in the response is not a list of numbers")
    usage = body.get("usage")
    prompt_tokens = usage.get("prompt_tokens") if isinstance(usage, dict) else None
    return EmbeddingBatch(vectors=vectors, prompt_tokens=prompt_tokens)


class EmbeddingClient:
    def __init__(
        self,
        settings: Settings,
        http_client: httpx.AsyncClient,
        runner: FallbackRunner,
        session_factory: async_sessionmaker[AsyncSession],
        clock: MonotonicClock = time.perf_counter,
        local_model: LocalEmbeddingModel | None = None,
        prefix: str = "",
    ) -> None:
        self._settings = settings
        self._http = http_client
        self._runner = runner
        self._session_factory = session_factory
        self._clock = clock
        self._local_model = local_model
        self._prefix = prefix

    @property
    def model(self) -> str:
        return self._settings.embedding_model

    def _ensure_configured(self) -> None:
        if self._local_model is None and not self._settings.openrouter_api_key:
            raise LLMConfigurationError("OPENROUTER_API_KEY is not set in .env")
        if not self.model:
            raise LLMConfigurationError("EMBEDDING_MODEL is not set in .env")

    async def _load_cached(self, hashes: list[str]) -> dict[str, list[float]]:
        cached: dict[str, list[float]] = {}
        async with self._session_factory() as session:
            for chunk in batched(hashes, CACHE_LOOKUP_CHUNK_SIZE):
                rows = await session.execute(
                    select(EmbeddingCache.content_hash, EmbeddingCache.embedding).where(
                        EmbeddingCache.model == self.model,
                        EmbeddingCache.content_hash.in_(chunk),
                    )
                )
                for hash_value, blob in rows:
                    vector = unpack_vector(blob)
                    if len(vector) == self._settings.embedding_dim:
                        cached[hash_value] = vector
        return cached

    async def _store(self, vectors_by_hash: dict[str, list[float]]) -> None:
        if not vectors_by_hash:
            return
        stored_at = utc_now()
        rows = [
            {
                "content_hash": hash_value,
                "model": self.model,
                "embedding": pack_vector(vector),
                "created_at": stored_at,
            }
            for hash_value, vector in vectors_by_hash.items()
        ]
        statement = sqlite_insert(EmbeddingCache).values(rows).on_conflict_do_nothing()
        async with self._session_factory() as session:
            await session.execute(statement)
            await session.commit()

    async def _request_batch(self, texts: Sequence[str], meter: CallMeter) -> EmbeddingBatch:
        if self._local_model is not None:
            return EmbeddingBatch(vectors=await self._local_model.embed(texts), prompt_tokens=None)

        async def send(model: str) -> EmbeddingBatch:
            try:
                response = await self._http.post(
                    EMBEDDINGS_PATH, json={"model": model, "input": list(texts)}
                )
            except httpx.HTTPError as error:
                raise transport_failure(model, error) from error
            body = read_json_body(response)
            if response.status_code != 200:
                raise_for_failed_response(model, response, body)
            return read_embedding_batch(model, body, len(texts))

        batch, _attempts = await self._runner.run([self.model], send, meter)
        return batch

    async def embed_texts(self, texts: Sequence[str]) -> EmbeddingResult:
        started = self._clock()
        if not texts:
            return EmbeddingResult([], self.model, cache_hits=0, requests=0, latency_ms=0)
        self._ensure_configured()
        prepared = [with_prefix(self._prefix, text) for text in texts]
        hashes = [content_hash(text) for text in prepared]
        vectors_by_hash = await self._load_cached(list(dict.fromkeys(hashes)))
        cache_hits = sum(1 for hash_value in hashes if hash_value in vectors_by_hash)
        missing = {
            hash_value: text
            for hash_value, text in zip(hashes, prepared, strict=True)
            if hash_value not in vectors_by_hash
        }
        meter = CallMeter(first_model=self.model)
        try:
            new_vectors, requests, prompt_tokens = await self._embed_missing(missing, meter)
        except BaseException as error:
            elapsed = round((self._clock() - started) * 1000)
            await report_call(
                meter.build_record("embedding", EMBEDDING_TIER, elapsed, cache_hits=cache_hits, error=error)
            )
            raise
        vectors_by_hash.update(new_vectors)
        result = EmbeddingResult(
            vectors=[vectors_by_hash[hash_value] for hash_value in hashes],
            model=self.model,
            cache_hits=cache_hits,
            requests=requests,
            latency_ms=round((self._clock() - started) * 1000),
            prompt_tokens=prompt_tokens,
        )
        await report_call(
            meter.build_record(
                "embedding",
                EMBEDDING_TIER,
                result.latency_ms,
                final_model=self.model,
                prompt_tokens=prompt_tokens,
                cache_hits=cache_hits,
            )
        )
        return result

    async def _embed_missing(
        self, missing: dict[str, str], meter: CallMeter
    ) -> tuple[dict[str, list[float]], int, int | None]:
        new_vectors: dict[str, list[float]] = {}
        prompt_tokens: int | None = None
        missing_hashes = list(missing)
        batches = batched(missing_hashes, self._settings.embed_batch_size)
        for hash_batch in batches:
            batch = await self._request_batch([missing[hash_value] for hash_value in hash_batch], meter)
            normalized = {
                hash_value: as_float32(truncate_and_normalize(vector, self._settings.embedding_dim))
                for hash_value, vector in zip(hash_batch, batch.vectors, strict=True)
            }
            await self._store(normalized)
            new_vectors.update(normalized)
            if batch.prompt_tokens is not None:
                prompt_tokens = (prompt_tokens or 0) + batch.prompt_tokens
        requests = 0 if self._local_model is not None else len(batches)
        return new_vectors, requests, prompt_tokens
