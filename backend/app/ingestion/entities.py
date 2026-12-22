from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

import structlog
from sqlalchemy import Exists, exists, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.ingestion.entity_extraction import (
    EntityExtractionRequest,
    entities_version,
    extract_entities_in_worker,
)
from app.ingestion.pipeline import IngestionContext
from app.models import Chunk, Document, Job
from app.models.job import ENTITIES_JOB
from app.services.entity_store import (
    EntityRefresh,
    parent_texts,
    save_document_entities,
)
from app.services.entity_terms import EntityTerms, load_entity_terms

logger = structlog.get_logger(__name__)

ACTIVE_JOB_STATUSES: tuple[str, ...] = ("queued", "running")


class WorkerPool(Protocol):
    async def run[ArgumentType, ResultType](
        self, function: Callable[[ArgumentType], ResultType], argument: ArgumentType
    ) -> ResultType: ...


@dataclass(frozen=True)
class BackfillResult:
    queued: int
    already_queued: int
    up_to_date: int


async def refresh_document_entities(
    session_factory: async_sessionmaker[AsyncSession],
    pool: WorkerPool,
    terms: EntityTerms,
    document_id: str,
    user_id: str,
) -> EntityRefresh:
    async with session_factory() as session:
        parents = await parent_texts(session, document_id, user_id)
    request = EntityExtractionRequest(tuple(content for _chunk, content in parents), terms.patterns, terms.digest)
    extracted = await pool.run(extract_entities_in_worker, request) if parents else []
    found = [(chunk_id, entities) for (chunk_id, _content), entities in zip(parents, extracted, strict=True)]
    async with session_factory() as session:
        refresh = await save_document_entities(session, document_id, user_id, found, entities_version(terms))
        await session.commit()
    return refresh


async def extract_entities_step(context: IngestionContext) -> IngestionContext:
    services = context.services
    if services is None:
        context.step_detail = {"skipped": "no database services"}
        return context
    try:
        terms = load_entity_terms(context.settings.graph_entity_terms_file)
        refresh = await refresh_document_entities(
            services.session_factory, context.pool, terms, context.document_id, context.user_id
        )
    except Exception as error:
        logger.exception("entity_extraction_failed", document_id=context.document_id, job_id=context.job_id)
        context.step_detail = {"skipped": f"entity extraction failed: {type(error).__name__}: {error}"}
        return context
    context.step_detail = refresh.as_detail()
    return context


async def run_entities_job(
    session_factory: async_sessionmaker[AsyncSession], pool: WorkerPool, settings: Settings, document_id: str
) -> dict[str, object]:
    async with session_factory() as session:
        user_id = await session.scalar(select(Document.user_id).where(Document.id == document_id))
    if user_id is None:
        return {"skipped": "the document no longer exists"}
    terms = load_entity_terms(settings.graph_entity_terms_file)
    refresh = await refresh_document_entities(session_factory, pool, terms, document_id, user_id)
    return dict(refresh.as_detail())


def has_parent_chunks() -> Exists:
    return exists().where(Chunk.document_id == Document.id, Chunk.parent_chunk_id.is_(None))


def has_active_entities_job() -> Exists:
    return exists().where(
        Job.document_id == Document.id, Job.kind == ENTITIES_JOB, Job.status.in_(ACTIVE_JOB_STATUSES)
    )


async def queue_entity_backfill(session_factory: async_sessionmaker[AsyncSession], version: str) -> BackfillResult:
    async with session_factory() as session:
        rows = (
            await session.execute(
                select(Document.id, Document.entities_version, has_active_entities_job())
                .where(Document.status == "ready", has_parent_chunks())
                .order_by(Document.created_at, Document.id)
            )
        ).all()
        queued = already_queued = up_to_date = 0
        for document_id, current_version, active in rows:
            if current_version == version:
                up_to_date += 1
            elif active:
                already_queued += 1
            else:
                session.add(Job(document_id=document_id, kind=ENTITIES_JOB, status="queued"))
                queued += 1
        await session.commit()
    return BackfillResult(queued=queued, already_queued=already_queued, up_to_date=up_to_date)
