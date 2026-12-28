import shutil
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import sqlite_vec
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import REPO_ROOT, Settings
from app.db.migrations import upgrade_database
from app.ingestion.entities import refresh_document_entities
from app.scripts.graph_eval.corpus import GraphCorpus
from app.scripts.graph_eval.embedding import VectorSource
from app.services.entity_terms import load_entity_terms

EVAL_ROOT = REPO_ROOT / "data" / "evals" / "graph"
EVAL_USER = "graph-eval-user"


class UnsafeEvalDirectory(RuntimeError):
    pass


class InProcessPool:
    async def run[ArgumentType, ResultType](
        self, function: Callable[[ArgumentType], ResultType], argument: ArgumentType
    ) -> ResultType:
        return function(argument)


@dataclass(frozen=True)
class BuiltCorpus:
    settings: Settings
    passage_of_chunk: dict[int, str]


def checked_variant_directory(name: str, root: Path = EVAL_ROOT) -> Path:
    directory = (root / name).resolve()
    if directory.parent != root.resolve():
        raise UnsafeEvalDirectory(f"Refusing to use {directory}: evaluation data must stay directly under {root}")
    return directory


def fresh_directory(directory: Path) -> Path:
    if directory.exists():
        shutil.rmtree(directory)
    directory.mkdir(parents=True)
    return directory


def eval_settings(data_dir: Path, terms_file: Path | None, vectors: VectorSource) -> Settings:
    values: dict[str, Any] = {
        "_env_file": None,
        "data_dir": data_dir,
        "openrouter_api_key": "",
        "router_models": [],
        "answer_models": [],
        "embedding_model": vectors.model,
        "embedding_dim": vectors.dimension,
        "planner_mode": "llm",
        "cache_enabled": False,
        "rerank_with_llm": False,
        "grade_chunks": False,
        "critic_enabled": False,
        "graph_enabled": True,
        "graph_entity_terms_file": terms_file,
    }
    return Settings(**values)


def open_connection(settings: Settings) -> sqlite3.Connection:
    connection = sqlite3.connect(settings.app_db_path)
    connection.enable_load_extension(True)
    sqlite_vec.load(connection)
    connection.enable_load_extension(False)
    connection.execute("PRAGMA foreign_keys=ON")
    return connection


def insert_chunk(connection: sqlite3.Connection, document_id: str, text: str, parent_id: int | None, ordinal: int) -> int:
    cursor = connection.execute(
        "INSERT INTO chunks (document_id, user_id, parent_chunk_id, ordinal, content, content_hash, page, metadata) "
        "VALUES (?, ?, ?, ?, ?, 'eval', 1, '{}')",
        (document_id, EVAL_USER, parent_id, ordinal, text),
    )
    assert cursor.lastrowid is not None
    return cursor.lastrowid


def write_corpus(settings: Settings, corpus: GraphCorpus, vectors: VectorSource) -> dict[int, str]:
    passage_of_chunk: dict[int, str] = {}
    connection = open_connection(settings)
    try:
        connection.execute(
            "INSERT INTO users (id, email, created_at) VALUES (?, 'graph-eval@example.com', '2026-01-01')", (EVAL_USER,)
        )
        for document in corpus.documents:
            connection.execute(
                "INSERT INTO documents (id, user_id, filename, mime_type, size_bytes, content_hash, version, "
                "detected_type, store, status, created_at) VALUES (?, ?, ?, 'application/pdf', 1, ?, 1, "
                "'unstructured', 'vector', 'ready', '2026-01-01')",
                (document.id, EVAL_USER, document.filename, document.id),
            )
            for ordinal, passage in enumerate(document.passages):
                parent = insert_chunk(connection, document.id, passage.text, None, ordinal)
                child = insert_chunk(connection, document.id, passage.text, parent, ordinal)
                connection.execute(
                    "INSERT INTO chunk_vectors (chunk_id, user_id, document_id, embedding) VALUES (?, ?, ?, ?)",
                    (child, EVAL_USER, document.id, sqlite_vec.serialize_float32(vectors.vector_for(passage.text))),
                )
                passage_of_chunk[parent] = passage.id
                passage_of_chunk[child] = passage.id
        connection.commit()
    finally:
        connection.close()
    return passage_of_chunk


async def extract_entities(
    settings: Settings, session_factory: async_sessionmaker[AsyncSession], corpus: GraphCorpus
) -> None:
    terms = load_entity_terms(settings.graph_entity_terms_file)
    for document in corpus.documents:
        await refresh_document_entities(session_factory, InProcessPool(), terms, document.id, EVAL_USER)


def build_database(
    directory: Path, terms_file: Path | None, corpus: GraphCorpus, vectors: VectorSource
) -> BuiltCorpus:
    settings = eval_settings(fresh_directory(directory), terms_file, vectors)
    upgrade_database(settings)
    return BuiltCorpus(settings=settings, passage_of_chunk=write_corpus(settings, corpus, vectors))
