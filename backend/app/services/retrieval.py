import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import sqlite_vec
from sqlalchemy import bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.llm.types import EmbeddingResult

RRF_CONSTANT = 60
APOSTROPHES = str.maketrans({"\u2019": "'", "\u2018": "'", "\u02bc": "'"})
TOKEN_PATTERN = re.compile(r"[^\W_]+(?:[.'\-][^\W_]+)*")
STOPWORDS: frozenset[str] = frozenset(
    {
        "a", "about", "an", "and", "any", "are", "as", "at", "be", "been", "but", "by", "can", "could",
        "did", "do", "does", "for", "from", "had", "has", "have", "how", "i", "if", "in", "into", "is",
        "it", "its", "me", "my", "near", "not", "of", "on", "or", "our", "please", "should", "so", "tell",
        "than", "that", "the", "their", "them", "then", "there", "these", "they", "this", "to", "was",
        "we", "were", "what", "when", "where", "which", "who", "why", "will", "with", "would", "you", "your",
    }
)


class QueryEmbedder(Protocol):
    async def embed_texts(self, texts: Sequence[str]) -> EmbeddingResult: ...


@dataclass(frozen=True)
class VectorHit:
    chunk_id: int
    parent_id: int | None
    document_id: str
    distance: float


@dataclass(frozen=True)
class KeywordHit:
    chunk_id: int
    parent_id: int | None
    document_id: str
    bm25: float


@dataclass(frozen=True)
class FusedHit:
    chunk_id: int
    parent_id: int | None
    document_id: str
    vector_rank: int | None
    keyword_rank: int | None
    vector_distance: float | None
    fused_score: float

    def as_trace(self) -> dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "parent_id": self.parent_id,
            "document_id": self.document_id,
            "vector_rank": self.vector_rank,
            "keyword_rank": self.keyword_rank,
            "vector_distance": None if self.vector_distance is None else round(self.vector_distance, 4),
            "fused_score": round(self.fused_score, 5),
        }


@dataclass(frozen=True)
class HybridResult:
    hits: list[FusedHit]
    vector_hits: int
    keyword_hits: int
    embedding_requests: int
    embedding_cache_hits: int
    searched: bool


@dataclass(frozen=True)
class SourceChunk:
    chunk_id: int
    document_id: str
    filename: str
    page: int | None
    heading_path: list[str]
    content: str


def without_possessive(token: str) -> str:
    if len(token) > 2 and token[-2:].lower() == "'s":
        return token[:-2]
    return token


def sanitize_fts_query(query: str) -> str | None:
    tokens: list[str] = []
    for raw_token in TOKEN_PATTERN.findall(query.translate(APOSTROPHES)):
        token = without_possessive(raw_token)
        if token.lower() in STOPWORDS or token in tokens:
            continue
        tokens.append(token)
    if not tokens:
        return None
    return " OR ".join('"' + token.replace('"', '""') + '"' for token in tokens)


def reciprocal_rank_fusion(
    vector_hits: Sequence[VectorHit], keyword_hits: Sequence[KeywordHit], constant: int = RRF_CONSTANT
) -> list[FusedHit]:
    vector_ranks = {hit.chunk_id: (rank, hit) for rank, hit in enumerate(vector_hits, start=1)}
    keyword_ranks = {hit.chunk_id: (rank, hit) for rank, hit in enumerate(keyword_hits, start=1)}
    fused: list[FusedHit] = []
    for chunk_id in dict.fromkeys([*vector_ranks, *keyword_ranks]):
        vector_entry = vector_ranks.get(chunk_id)
        keyword_entry = keyword_ranks.get(chunk_id)
        source = vector_entry[1] if vector_entry else keyword_entry[1] if keyword_entry else None
        assert source is not None
        score = sum(1 / (constant + entry[0]) for entry in (vector_entry, keyword_entry) if entry is not None)
        fused.append(
            FusedHit(
                chunk_id=chunk_id,
                parent_id=source.parent_id,
                document_id=source.document_id,
                vector_rank=vector_entry[0] if vector_entry else None,
                keyword_rank=keyword_entry[0] if keyword_entry else None,
                vector_distance=vector_entry[1].distance if vector_entry else None,
                fused_score=score,
            )
        )
    return sorted(fused, key=fusion_sort_key)


def fusion_sort_key(hit: FusedHit) -> tuple[float, int, int]:
    best_rank = min(rank for rank in (hit.vector_rank, hit.keyword_rank) if rank is not None)
    return (-hit.fused_score, best_rank, hit.chunk_id)


def document_filter(column: str, document_ids: Sequence[str] | None) -> str:
    return "" if document_ids is None else f" AND {column} IN :document_ids"


def scoped_parameters(user_id: str, document_ids: Sequence[str] | None, **values: Any) -> dict[str, Any]:
    parameters: dict[str, Any] = {"user_id": user_id, **values}
    if document_ids is not None:
        parameters["document_ids"] = list(document_ids)
    return parameters


def scoped_text(sql: str, document_ids: Sequence[str] | None) -> Any:
    statement = text(sql)
    if document_ids is not None:
        statement = statement.bindparams(bindparam("document_ids", expanding=True))
    return statement


def vector_search_sql(document_ids: Sequence[str] | None) -> str:
    return (
        "WITH knn AS MATERIALIZED ("
        " SELECT chunk_id, distance FROM chunk_vectors"
        " WHERE embedding MATCH :query AND k = :k AND user_id = :user_id"
        f"{document_filter('document_id', document_ids)}"
        ") "
        "SELECT knn.chunk_id, chunks.parent_chunk_id, chunks.document_id, knn.distance "
        "FROM knn JOIN chunks ON chunks.id = knn.chunk_id "
        "WHERE chunks.user_id = :user_id AND chunks.parent_chunk_id IS NOT NULL"
        f"{document_filter('chunks.document_id', document_ids)} "
        "ORDER BY knn.distance, knn.chunk_id"
    )


def keyword_search_sql(document_ids: Sequence[str] | None) -> str:
    return (
        "SELECT chunks.id, chunks.parent_chunk_id, chunks.document_id, bm25(chunks_fts) AS score "
        "FROM chunks_fts JOIN chunks ON chunks.id = chunks_fts.rowid "
        "WHERE chunks_fts MATCH :query AND chunks.user_id = :user_id AND chunks.parent_chunk_id IS NOT NULL"
        f"{document_filter('chunks.document_id', document_ids)} "
        "ORDER BY score, chunks.id LIMIT :k"
    )


def indexed_chunk_sql(document_ids: Sequence[str] | None) -> str:
    return (
        "SELECT 1 FROM chunks WHERE user_id = :user_id AND parent_chunk_id IS NOT NULL"
        f"{document_filter('document_id', document_ids)} LIMIT 1"
    )


def source_chunks_sql() -> str:
    return (
        "SELECT chunks.id, chunks.document_id, documents.filename, chunks.page, chunks.metadata, chunks.content "
        "FROM chunks JOIN documents ON documents.id = chunks.document_id "
        "WHERE chunks.user_id = :user_id AND chunks.id IN :chunk_ids"
    )


def heading_path_of(metadata: Any) -> list[str]:
    if isinstance(metadata, str):
        metadata = json.loads(metadata)
    path = metadata.get("heading_path") if isinstance(metadata, dict) else None
    return [str(item) for item in path] if isinstance(path, list) else []


class RetrievalService:
    def __init__(
        self, session_factory: async_sessionmaker[AsyncSession], embedder: QueryEmbedder, max_vector_distance: float
    ) -> None:
        self._session_factory = session_factory
        self._embedder = embedder
        self._max_vector_distance = max_vector_distance

    async def has_indexed_chunks(self, user_id: str, document_ids: Sequence[str] | None = None) -> bool:
        if document_ids is not None and not document_ids:
            return False
        async with self._session_factory() as session:
            row = await session.execute(
                scoped_text(indexed_chunk_sql(document_ids), document_ids), scoped_parameters(user_id, document_ids)
            )
            return row.first() is not None

    async def vector_search(
        self, query_embedding: Sequence[float], k: int, user_id: str, document_ids: Sequence[str] | None = None
    ) -> list[VectorHit]:
        if document_ids is not None and not document_ids:
            return []
        parameters = scoped_parameters(
            user_id, document_ids, query=sqlite_vec.serialize_float32(list(query_embedding)), k=k
        )
        async with self._session_factory() as session:
            rows = await session.execute(scoped_text(vector_search_sql(document_ids), document_ids), parameters)
            return [VectorHit(int(row[0]), row[1], str(row[2]), float(row[3])) for row in rows]

    async def keyword_search(
        self, query_text: str, k: int, user_id: str, document_ids: Sequence[str] | None = None
    ) -> list[KeywordHit]:
        match = sanitize_fts_query(query_text)
        if match is None or (document_ids is not None and not document_ids):
            return []
        parameters = scoped_parameters(user_id, document_ids, query=match, k=k)
        async with self._session_factory() as session:
            rows = await session.execute(scoped_text(keyword_search_sql(document_ids), document_ids), parameters)
            return [KeywordHit(int(row[0]), row[1], str(row[2]), float(row[3])) for row in rows]

    async def embed_query(self, query: str) -> EmbeddingResult:
        return await self._embedder.embed_texts([query])

    async def hybrid_search(
        self, query: str, k: int, user_id: str, document_ids: Sequence[str] | None = None
    ) -> HybridResult:
        if not await self.has_indexed_chunks(user_id, document_ids):
            return HybridResult([], 0, 0, 0, 0, searched=False)
        embedded = await self._embedder.embed_texts([query])
        vector_hits = [
            hit
            for hit in await self.vector_search(embedded.vectors[0], k, user_id, document_ids)
            if hit.distance <= self._max_vector_distance
        ]
        keyword_hits = await self.keyword_search(query, k, user_id, document_ids)
        return HybridResult(
            hits=reciprocal_rank_fusion(vector_hits, keyword_hits),
            vector_hits=len(vector_hits),
            keyword_hits=len(keyword_hits),
            embedding_requests=embedded.requests,
            embedding_cache_hits=embedded.cache_hits,
            searched=True,
        )

    async def load_chunks(self, chunk_ids: Sequence[int], user_id: str) -> dict[int, SourceChunk]:
        if not chunk_ids:
            return {}
        statement = text(source_chunks_sql()).bindparams(bindparam("chunk_ids", expanding=True))
        async with self._session_factory() as session:
            rows = await session.execute(statement, {"user_id": user_id, "chunk_ids": list(chunk_ids)})
            return {
                int(row[0]): SourceChunk(
                    chunk_id=int(row[0]),
                    document_id=str(row[1]),
                    filename=str(row[2]),
                    page=row[3],
                    heading_path=heading_path_of(row[4]),
                    content=str(row[5]),
                )
                for row in rows
            }
