import argparse
import asyncio
import json
import math
import sys
from dataclasses import dataclass

import aiosqlite
import httpx
import sqlite_vec
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.db.migrations import current_revision, head_revision
from app.db.session import (
    build_engine,
    build_session_factory,
    open_autocommit_connection,
)
from app.ingestion.chunking import embedding_text
from app.llm.embeddings import batched, content_hash
from app.llm.errors import LLMError
from app.llm.services import build_llm_services
from app.models import EmbeddingCache, EmbeddingIndex
from app.models.base import new_uuid, utc_now

FREE_MODEL_SUFFIX = ":free"
LOOKUP_SIZE = 500
TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M:%S.%f"

CHILD_CHUNKS_SQL = (
    "SELECT id, user_id, document_id, content, json_extract(metadata, '$.heading_path') "
    "FROM chunks WHERE parent_chunk_id IS NOT NULL ORDER BY id"
)
UNFINISHED_JOBS_SQL = "SELECT count(*) FROM jobs WHERE status IN ('queued', 'running')"
INSERT_VECTOR_SQL = "INSERT INTO chunk_vectors (chunk_id, user_id, document_id, embedding) VALUES (?, ?, ?, ?)"
UPDATE_CHUNK_MODEL_SQL = (
    "UPDATE chunks SET metadata = json_set(metadata, '$.embedding_model', ?) WHERE parent_chunk_id IS NOT NULL"
)
INSERT_INDEX_SQL = "INSERT INTO embedding_indexes (id, model, dimension, created_at) VALUES (?, ?, ?, ?)"


class ReembedRefused(RuntimeError):
    pass


@dataclass(frozen=True)
class StoredChild:
    chunk_id: int
    user_id: str
    document_id: str
    embed_text: str


@dataclass(frozen=True)
class ReembedPlan:
    current_model: str
    target_model: str
    children: list[StoredChild]
    missing: int
    batch_size: int

    @property
    def requests(self) -> int:
        return math.ceil(self.missing / self.batch_size)

    def describe(self) -> str:
        return (
            f"Re-embed {len(self.children)} passages from {self.current_model} to {self.target_model}: "
            f"{self.missing} distinct texts still need a vector, which takes {self.requests} embedding request(s) "
            "if none has to be retried."
        )


def target_settings(settings: Settings, model: str) -> Settings:
    if not model.endswith(FREE_MODEL_SUFFIX):
        raise ReembedRefused(f"{model!r} is not a free model. Only ids ending in ':free' are allowed.")
    return settings.model_copy(update={"embedding_model": model})


async def read_children(connection: aiosqlite.Connection) -> list[StoredChild]:
    rows = await connection.execute_fetchall(CHILD_CHUNKS_SQL)
    return [
        StoredChild(int(row[0]), str(row[1]), str(row[2]), embedding_text(tuple(json.loads(row[4] or "[]")), str(row[3])))
        for row in rows
    ]


async def ensure_no_unfinished_jobs(connection: aiosqlite.Connection) -> None:
    rows = list(await connection.execute_fetchall(UNFINISHED_JOBS_SQL))
    if rows[0][0]:
        raise ReembedRefused(f"{rows[0][0]} ingestion job(s) are queued or running. Let them finish first.")


async def active_index(session_factory: async_sessionmaker[AsyncSession]) -> EmbeddingIndex:
    async with session_factory() as session:
        index = await session.scalar(select(EmbeddingIndex).order_by(EmbeddingIndex.created_at.desc()).limit(1))
    if index is None:
        raise ReembedRefused("There is no embedding index yet. Set EMBEDDING_MODEL in .env and start the API instead.")
    return index


async def count_missing(
    session_factory: async_sessionmaker[AsyncSession], model: str, children: list[StoredChild]
) -> int:
    hashes = list({content_hash(child.embed_text) for child in children})
    saved = 0
    async with session_factory() as session:
        for chunk in batched(hashes, LOOKUP_SIZE):
            saved += int(
                await session.scalar(
                    select(func.count())
                    .select_from(EmbeddingCache)
                    .where(EmbeddingCache.model == model, EmbeddingCache.content_hash.in_(chunk))
                )
                or 0
            )
    return len(hashes) - saved


async def build_plan(settings: Settings, engine: AsyncEngine) -> ReembedPlan:
    if await current_revision(engine) != head_revision(settings):
        raise ReembedRefused("The database schema is not current. Run 'npm run db:upgrade' from the repo root.")
    session_factory = build_session_factory(engine)
    index = await active_index(session_factory)
    if index.model == settings.embedding_model:
        raise ReembedRefused(f"The embedding index already uses {index.model}.")
    if index.dimension != settings.embedding_dim:
        raise ReembedRefused(f"EMBEDDING_DIM is {settings.embedding_dim} but the index uses {index.dimension}.")
    connection = await open_autocommit_connection(settings.app_db_path)
    try:
        children = await read_children(connection)
    finally:
        await connection.close()
    missing = await count_missing(session_factory, settings.embedding_model, children)
    return ReembedPlan(index.model, settings.embedding_model, children, missing, settings.embed_batch_size)


async def fetch_vectors(
    settings: Settings, engine: AsyncEngine, plan: ReembedPlan, http_client: httpx.AsyncClient | None
) -> tuple[list[list[float]], int]:
    services = build_llm_services(settings, engine, build_session_factory(engine), http_client=http_client)
    try:
        result = await services.embeddings.embed_texts([child.embed_text for child in plan.children])
    finally:
        await services.close()
    return result.vectors, result.requests


async def replace_vectors(
    connection: aiosqlite.Connection, settings: Settings, children: list[StoredChild], vectors: list[list[float]]
) -> None:
    await ensure_no_unfinished_jobs(connection)
    if await read_children(connection) != children:
        raise ReembedRefused("Documents changed while the vectors were being fetched. Run the command again.")
    rows = [
        (child.chunk_id, child.user_id, child.document_id, sqlite_vec.serialize_float32(vector))
        for child, vector in zip(children, vectors, strict=True)
    ]
    model = settings.embedding_model
    await connection.execute("DELETE FROM chunk_vectors")
    await connection.executemany(INSERT_VECTOR_SQL, rows)
    await connection.execute(UPDATE_CHUNK_MODEL_SQL, (model,))
    created_at = utc_now().strftime(TIMESTAMP_FORMAT)
    await connection.execute(INSERT_INDEX_SQL, (new_uuid(), model, settings.embedding_dim, created_at))


async def swap_vectors(settings: Settings, children: list[StoredChild], vectors: list[list[float]]) -> None:
    connection = await open_autocommit_connection(settings.app_db_path)
    try:
        await connection.execute("BEGIN IMMEDIATE")
        try:
            await replace_vectors(connection, settings, children, vectors)
            await connection.execute("COMMIT")
        except BaseException:
            await connection.execute("ROLLBACK")
            raise
    finally:
        await connection.close()


async def reembed(
    settings: Settings, confirmed: bool, fetch_only: bool = False, http_client: httpx.AsyncClient | None = None
) -> bool:
    engine = build_engine(settings.app_db_path)
    try:
        plan = await build_plan(settings, engine)
        print(plan.describe())
        if not confirmed:
            print("Nothing was sent or changed. Run again with --yes to continue.")
            return False
        vectors, requests = await fetch_vectors(settings, engine, plan, http_client)
        print(f"All vectors are saved in the embedding cache ({requests} request(s) used).")
        if fetch_only:
            print("The index was not changed. Stop the API and run again without --fetch-only to switch it.")
            return True
        await swap_vectors(settings, plan.children, vectors)
    finally:
        await engine.dispose()
    print(f"The index now uses {plan.target_model}. Set EMBEDDING_MODEL={plan.target_model} in .env and start the API.")
    return True


def parse_arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Rebuild every document vector with another free embedding model. Stop the API and back up data first."
    )
    parser.add_argument("--model", required=True, help="Embedding model id to switch to, ending in ':free'")
    parser.add_argument("--fetch-only", action="store_true", help="Fetch and save the vectors without switching the index")
    parser.add_argument("--yes", action="store_true", help="Confirm the printed number of requests")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    arguments = parse_arguments(argv)
    try:
        settings = target_settings(get_settings(), arguments.model)
        done = asyncio.run(reembed(settings, arguments.yes, arguments.fetch_only))
    except (ReembedRefused, LLMError) as error:
        print(f"Stopped, the index was not changed: {error}")
        return 1
    return 0 if done else 1


if __name__ == "__main__":
    sys.exit(main())
