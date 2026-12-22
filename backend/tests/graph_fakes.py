import sqlite3
from collections.abc import AsyncIterator, Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

import sqlite_vec
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.llm.types import ChatMessage, EmbeddingResult, StructuredResult, Tier
from app.services.entity_names import normalize_name
from app.services.retrieval import FusedHit, HybridResult, RetrievalService

USER_A = "user-a"
USER_B = "user-b"
VOLATILE_TRACE_KEYS = frozenset({"duration_ms", "started_at", "ended_at", "at", "ts", "timestamp"})


@dataclass(frozen=True)
class Passage:
    parent: int
    child: int
    document_id: str


class GraphCorpus:
    def __init__(self, settings: Settings) -> None:
        self.connection = sqlite3.connect(settings.app_db_path)
        self.connection.enable_load_extension(True)
        sqlite_vec.load(self.connection)
        self.connection.execute("PRAGMA foreign_keys=ON")
        self.entity_ids: dict[tuple[str, str], int] = {}

    def user(self, user_id: str) -> None:
        self.connection.execute(
            "INSERT INTO users (id, email, created_at) VALUES (?, ?, '2026-01-01')", (user_id, f"{user_id}@example.com")
        )
        self.connection.commit()

    def document(self, document_id: str, user_id: str, filename: str) -> None:
        self.connection.execute(
            "INSERT INTO documents (id, user_id, filename, mime_type, size_bytes, content_hash, version, "
            "detected_type, store, status, created_at) VALUES (?, ?, ?, 'text/plain', 1, ?, 1, 'unstructured', "
            "'vector', 'ready', '2026-01-01')",
            (document_id, user_id, filename, document_id),
        )
        self.connection.commit()

    def chunk(self, document_id: str, user_id: str, content: str, parent_id: int | None) -> int:
        cursor = self.connection.execute(
            "INSERT INTO chunks (document_id, user_id, parent_chunk_id, ordinal, content, content_hash, page, metadata) "
            "VALUES (?, ?, ?, 0, ?, 'hash', 1, '{}')",
            (document_id, user_id, parent_id, content),
        )
        assert cursor.lastrowid is not None
        return cursor.lastrowid

    def passage(self, document_id: str, user_id: str, text: str) -> Passage:
        parent = self.chunk(document_id, user_id, text, None)
        child = self.chunk(document_id, user_id, text, parent)
        self.connection.commit()
        return Passage(parent, child, document_id)

    def entity(self, user_id: str, name: str, entity_type: str = "organisation") -> int:
        normalized = normalize_name(name)
        key = (user_id, normalized)
        if key not in self.entity_ids:
            cursor = self.connection.execute(
                "INSERT INTO entities (user_id, name, normalized_name, type) VALUES (?, ?, ?, ?)",
                (user_id, name, normalized, entity_type),
            )
            assert cursor.lastrowid is not None
            self.entity_ids[key] = cursor.lastrowid
        return self.entity_ids[key]

    def link(self, user_id: str, chunk_id: int, entity_id: int) -> None:
        self.connection.execute(
            "INSERT INTO chunk_entities (user_id, chunk_id, entity_id) VALUES (?, ?, ?)", (user_id, chunk_id, entity_id)
        )
        self.connection.commit()

    def mention(self, user_id: str, passage: Passage, *names: str) -> None:
        for name in names:
            self.link(user_id, passage.parent, self.entity(user_id, name))

    def scalar(self, sql: str, *parameters: object) -> Any:
        return self.connection.execute(sql, parameters).fetchone()[0]

    def close(self) -> None:
        self.connection.commit()
        self.connection.close()


def fused(passage: Passage, rank: int) -> FusedHit:
    return FusedHit(
        chunk_id=passage.child,
        parent_id=passage.parent,
        document_id=passage.document_id,
        vector_rank=rank,
        keyword_rank=None,
        vector_distance=0.1,
        fused_score=1 / (60 + rank),
    )


class NoEmbedder:
    async def embed_texts(self, texts: Sequence[str]) -> EmbeddingResult:
        raise AssertionError("scripted retrieval never embeds")


class ScriptedRetrieval(RetrievalService):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession], hits: list[FusedHit]) -> None:
        super().__init__(session_factory, NoEmbedder(), 0.6)
        self.hits = hits

    async def hybrid_search(
        self, query: str, k: int, user_id: str, document_ids: Sequence[str] | None = None
    ) -> HybridResult:
        return HybridResult(list(self.hits), len(self.hits), 0, 1, 0, searched=True)


@dataclass
class ScriptedAnswerGateway:
    reply: list[str] = field(default_factory=lambda: ["The answer [1]."])
    calls: list[list[ChatMessage]] = field(default_factory=list)

    def chat_stream(self, messages: Sequence[ChatMessage], tier: Tier) -> AsyncIterator[str]:
        self.calls.append(list(messages))
        return self._stream()

    async def _stream(self) -> AsyncIterator[str]:
        for part in self.reply:
            yield part

    def system_prompt(self) -> str:
        return str(self.calls[-1][0]["content"])


@dataclass
class ScriptedStructured:
    answer: Callable[[type[BaseModel]], BaseModel]
    calls: list[str] = field(default_factory=list)

    async def generate_structured[SchemaType: BaseModel](
        self, schema: type[SchemaType], messages: Sequence[ChatMessage], tier: Tier
    ) -> StructuredResult[SchemaType]:
        self.calls.append(schema.__name__)
        value = self.answer(schema)
        assert isinstance(value, schema)
        return StructuredResult(value=value)


@dataclass
class RecordingEmitter:
    events: list[tuple[str, dict[str, Any]]] = field(default_factory=list)

    async def emit(self, event_type: str, payload: dict[str, Any]) -> None:
        self.events.append((event_type, payload))

    def nodes(self) -> list[str]:
        return [payload["node"] for kind, payload in self.events if kind == "trace" and payload["status"] == "end"]

    def trace_end(self, node: str) -> dict[str, Any]:
        return next(
            payload["data"]
            for kind, payload in self.events
            if kind == "trace" and payload["node"] == node and payload["status"] == "end"
        )

    def stable(self) -> list[tuple[str, Any]]:
        return [(kind, without_volatile(payload)) for kind, payload in self.events]


def without_volatile(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: without_volatile(item) for key, item in value.items() if key not in VOLATILE_TRACE_KEYS}
    if isinstance(value, list):
        return [without_volatile(item) for item in value]
    return value


class InlinePool:
    def __init__(self) -> None:
        self.calls = 0

    async def run[ArgumentType, ResultType](
        self, function: Callable[[ArgumentType], ResultType], argument: ArgumentType
    ) -> ResultType:
        self.calls += 1
        return function(argument)


class FailingPool:
    async def run[ArgumentType, ResultType](
        self, function: Callable[[ArgumentType], ResultType], argument: ArgumentType
    ) -> ResultType:
        raise RuntimeError("the entity model could not be loaded")
