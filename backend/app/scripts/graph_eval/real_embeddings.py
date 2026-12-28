import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.db.migrations import upgrade_database
from app.db.session import build_engine, build_session_factory
from app.llm.embeddings import batched, content_hash, unpack_vector
from app.llm.services import build_llm_services
from app.models import EmbeddingCache
from app.scripts.graph_eval.build import EVAL_ROOT
from app.scripts.graph_eval.embedding import StoredVectors

EMBEDDING_CACHE_DIRECTORY = EVAL_ROOT / "embedding-cache"
CACHE_LOOKUP_SIZE = 500


@dataclass(frozen=True)
class EmbeddingPlan:
    model: str
    dimension: int
    total: int
    missing: list[str]
    batch_size: int
    directory: Path

    @property
    def requests(self) -> int:
        return math.ceil(len(self.missing) / self.batch_size)

    def describe(self) -> str:
        return (
            f"Real embeddings with {self.model} ({self.dimension} dimensions): {self.total} texts, "
            f"{self.total - len(self.missing)} already saved in {self.directory}, {len(self.missing)} to embed. "
            f"This sends {self.requests} embedding request(s) of up to {self.batch_size} texts."
        )


def configuration_problem(settings: Settings) -> str | None:
    if not settings.openrouter_api_key:
        return "OPENROUTER_API_KEY is not set in .env."
    if not settings.embedding_model:
        return "EMBEDDING_MODEL is not set in .env."
    return None


def cache_settings(settings: Settings, directory: Path = EMBEDDING_CACHE_DIRECTORY) -> Settings:
    return settings.model_copy(
        update={"data_dir": directory, "embedding_document_prefix": "", "embedding_query_prefix": ""}
    )


async def saved_vectors(
    session_factory: async_sessionmaker[AsyncSession], model: str, dimension: int, texts: Sequence[str]
) -> dict[str, list[float]]:
    hashes = list(dict.fromkeys(content_hash(text) for text in texts))
    found: dict[str, list[float]] = {}
    async with session_factory() as session:
        for chunk in batched(hashes, CACHE_LOOKUP_SIZE):
            rows = await session.execute(
                select(EmbeddingCache.content_hash, EmbeddingCache.embedding).where(
                    EmbeddingCache.model == model, EmbeddingCache.content_hash.in_(chunk)
                )
            )
            for hash_value, blob in rows:
                vector = unpack_vector(blob)
                if len(vector) == dimension:
                    found[hash_value] = vector
    return found


async def read_saved(settings: Settings, texts: Sequence[str]) -> dict[str, list[float]]:
    upgrade_database(settings)
    engine = build_engine(settings.app_db_path)
    try:
        return await saved_vectors(build_session_factory(engine), settings.embedding_model, settings.embedding_dim, texts)
    finally:
        await engine.dispose()


async def plan_embeddings(settings: Settings, texts: Sequence[str]) -> EmbeddingPlan:
    saved = await read_saved(settings, texts)
    missing = [text for text in dict.fromkeys(texts) if content_hash(text) not in saved]
    return EmbeddingPlan(
        model=settings.embedding_model,
        dimension=settings.embedding_dim,
        total=len(dict.fromkeys(texts)),
        missing=missing,
        batch_size=settings.embed_batch_size,
        directory=settings.data_dir,
    )


async def fetch_missing(settings: Settings, plan: EmbeddingPlan, http_client: httpx.AsyncClient | None = None) -> int:
    if not plan.missing:
        return 0
    engine = build_engine(settings.app_db_path)
    services = build_llm_services(settings, engine, build_session_factory(engine), http_client=http_client)
    try:
        result = await services.embeddings.embed_texts(plan.missing)
    finally:
        await services.close()
        await engine.dispose()
    return result.requests


async def stored_vectors(settings: Settings, texts: Sequence[str]) -> StoredVectors:
    saved = await read_saved(settings, texts)
    return StoredVectors(settings.embedding_model, settings.embedding_dim, saved)
