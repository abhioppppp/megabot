import hashlib
import json
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import AnswerCacheEntry, Document

SEMANTIC_CANDIDATE_LIMIT = 200
TRAILING_PUNCTUATION = re.compile(r"[\s?!.]+$")
WHITESPACE = re.compile(r"\s+")

CacheMatchKind = Literal["exact", "semantic"]


def normalize_question(question: str) -> str:
    collapsed = WHITESPACE.sub(" ", question.strip().lower())
    return TRAILING_PUNCTUATION.sub("", collapsed)


def scope_hash(document_versions: Sequence[str]) -> str:
    return hashlib.sha256("\n".join(sorted(document_versions)).encode("utf-8")).hexdigest()


def cache_key(normalized_question: str, user_id: str, scope: str, mode: str) -> str:
    payload = json.dumps([normalized_question, user_id, scope, mode], ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    if len(left) != len(right) or not left:
        return 0.0
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    norms = math.sqrt(sum(a * a for a in left)) * math.sqrt(sum(b * b for b in right))
    return 0.0 if norms == 0 else dot / norms


@dataclass(frozen=True)
class CacheScope:
    user_id: str
    mode: str
    normalized_question: str
    scope_hash: str

    @property
    def key(self) -> str:
        return cache_key(self.normalized_question, self.user_id, self.scope_hash, self.mode)


@dataclass(frozen=True)
class CachedAnswer:
    question: str
    route: str | None
    answer: str
    citations: list[Any]
    extra: dict[str, Any] | None
    requests_spent: int


@dataclass(frozen=True)
class CacheMatch:
    answer: CachedAnswer
    kind: CacheMatchKind
    similarity: float | None = None


@dataclass(frozen=True)
class QueryEmbedding:
    vector: list[float]
    model: str


@dataclass(frozen=True)
class AnswerToStore:
    question: str
    route: str | None
    answer: str
    citations: list[Any]
    extra: dict[str, Any] | None
    requests_spent: int
    embedding: QueryEmbedding | None = None


def cached_answer(entry: AnswerCacheEntry) -> CachedAnswer:
    return CachedAnswer(
        question=entry.question,
        route=entry.route,
        answer=entry.answer,
        citations=list(entry.citations or []),
        extra=entry.extra,
        requests_spent=entry.requests_spent,
    )


def document_scope_query(user_id: str, document_ids: Sequence[str] | None) -> Any:
    query = select(Document.id, Document.version).where(Document.user_id == user_id, Document.status == "ready")
    if document_ids is not None:
        query = query.where(Document.id.in_(list(document_ids)))
    return query


class AnswerCache:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def scope_for(
        self,
        user_id: str,
        mode: str,
        question: str,
        document_ids: Sequence[str] | None,
        retrieval_marker: str = "",
    ) -> CacheScope:
        async with self._session_factory() as session:
            rows = await session.execute(document_scope_query(user_id, document_ids))
            versions = [f"{row[0]}:{row[1]}" for row in rows]
        marker = "selected" if document_ids is not None else "all"
        parts = [marker, *versions, *([retrieval_marker] if retrieval_marker else [])]
        return CacheScope(user_id, mode, normalize_question(question), scope_hash(parts))

    async def find_exact(self, scope: CacheScope) -> CacheMatch | None:
        async with self._session_factory() as session:
            entry = await session.scalar(
                select(AnswerCacheEntry).where(
                    AnswerCacheEntry.cache_key == scope.key, AnswerCacheEntry.user_id == scope.user_id
                )
            )
            return None if entry is None else CacheMatch(cached_answer(entry), "exact")

    async def find_similar(self, scope: CacheScope, embedding: QueryEmbedding, threshold: float) -> CacheMatch | None:
        async with self._session_factory() as session:
            entries = await session.scalars(
                select(AnswerCacheEntry)
                .where(
                    AnswerCacheEntry.user_id == scope.user_id,
                    AnswerCacheEntry.scope_hash == scope.scope_hash,
                    AnswerCacheEntry.mode == scope.mode,
                    AnswerCacheEntry.embedding_model == embedding.model,
                )
                .order_by(AnswerCacheEntry.created_at.desc())
                .limit(SEMANTIC_CANDIDATE_LIMIT)
            )
            best: tuple[float, AnswerCacheEntry] | None = None
            for entry in entries:
                similarity = cosine_similarity(embedding.vector, entry.embedding or [])
                if similarity >= threshold and (best is None or similarity > best[0]):
                    best = (similarity, entry)
            if best is None:
                return None
            return CacheMatch(cached_answer(best[1]), "semantic", round(best[0], 4))

    async def store(self, scope: CacheScope, answer: AnswerToStore) -> None:
        embedding = answer.embedding
        async with self._session_factory() as session:
            await session.execute(
                delete(AnswerCacheEntry).where(
                    AnswerCacheEntry.cache_key == scope.key, AnswerCacheEntry.user_id == scope.user_id
                )
            )
            session.add(
                AnswerCacheEntry(
                    user_id=scope.user_id,
                    cache_key=scope.key,
                    scope_hash=scope.scope_hash,
                    mode=scope.mode,
                    question=answer.question,
                    route=answer.route,
                    answer=answer.answer,
                    citations=answer.citations or None,
                    extra=answer.extra,
                    embedding=None if embedding is None else embedding.vector,
                    embedding_model=None if embedding is None else embedding.model,
                    requests_spent=answer.requests_spent,
                )
            )
            await session.commit()


async def forget_answer(session: AsyncSession, user_id: str, answer: str) -> int:
    result = await session.execute(
        delete(AnswerCacheEntry).where(AnswerCacheEntry.user_id == user_id, AnswerCacheEntry.answer == answer)
    )
    return int(getattr(result, "rowcount", 0) or 0)


async def invalidate_user_answers(session: AsyncSession, user_id: str) -> int:
    result = await session.execute(delete(AnswerCacheEntry).where(AnswerCacheEntry.user_id == user_id))
    return int(getattr(result, "rowcount", 0) or 0)


async def invalidate_answers_for_document(session: AsyncSession, document_id: str) -> int:
    user_id = await session.scalar(select(Document.user_id).where(Document.id == document_id))
    if user_id is None:
        return 0
    return await invalidate_user_answers(session, user_id)
