import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import aiosqlite
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import Document, Job
from app.models.job import INGEST_JOB

SQLITE_TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M:%S.%f"

CLAIM_NEXT_JOB_SQL = """
UPDATE jobs
SET status = 'running', locked_at = :now, updated_at = :now, attempts = attempts + 1
WHERE id = (
    SELECT id FROM jobs
    WHERE status = 'queued' AND (available_at IS NULL OR available_at <= :now)
    ORDER BY created_at, rowid
    LIMIT 1
)
RETURNING *
"""


@dataclass(frozen=True)
class ClaimedJob:
    id: str
    document_id: str
    attempts: int
    kind: str = INGEST_JOB
    log: list[dict[str, Any]] = field(default_factory=list)


def sqlite_timestamp(moment: datetime) -> str:
    return moment.astimezone(UTC).replace(tzinfo=None).strftime(SQLITE_TIMESTAMP_FORMAT)


async def claim_next_job(connection: aiosqlite.Connection, now: datetime) -> ClaimedJob | None:
    await connection.execute("BEGIN IMMEDIATE")
    try:
        cursor = await connection.execute(CLAIM_NEXT_JOB_SQL, {"now": sqlite_timestamp(now)})
        row = await cursor.fetchone()
        columns = [description[0] for description in cursor.description or ()]
        await cursor.close()
        await connection.execute("COMMIT")
    except BaseException:
        await connection.execute("ROLLBACK")
        raise
    if row is None:
        return None
    values = dict(zip(columns, row, strict=True))
    return ClaimedJob(
        id=values["id"],
        document_id=values["document_id"],
        attempts=int(values["attempts"]),
        kind=str(values.get("kind") or INGEST_JOB),
        log=decode_log(values.get("log")),
    )


def decode_log(raw: object) -> list[dict[str, Any]]:
    if not isinstance(raw, str) or not raw:
        return []
    decoded = json.loads(raw)
    return decoded if isinstance(decoded, list) else []


async def requeue_stale_jobs(
    session_factory: async_sessionmaker[AsyncSession], locked_before: datetime
) -> list[str]:
    async with session_factory() as session:
        stale = (
            await session.execute(
                select(Job.id, Job.document_id, Job.kind).where(
                    Job.status == "running", Job.locked_at < locked_before
                )
            )
        ).all()
        if not stale:
            return []
        job_ids = [job_id for job_id, _document_id, _kind in stale]
        await session.execute(
            update(Job)
            .where(Job.id.in_(job_ids))
            .values(status="queued", locked_at=None, available_at=None)
        )
        await session.execute(
            update(Document)
            .where(Document.id.in_([document_id for _job_id, document_id, kind in stale if kind == INGEST_JOB]))
            .values(status="queued")
        )
        await session.commit()
        return job_ids


async def update_job_and_document(
    session_factory: async_sessionmaker[AsyncSession],
    job: ClaimedJob,
    job_values: dict[str, object],
    document_values: dict[str, object],
) -> None:
    async with session_factory() as session:
        await session.execute(update(Job).where(Job.id == job.id).values(**job_values))
        await session.execute(update(Document).where(Document.id == job.document_id).values(**document_values))
        await session.commit()


async def mark_step(
    session_factory: async_sessionmaker[AsyncSession], job: ClaimedJob, step_name: str
) -> None:
    await update_job_and_document(session_factory, job, {"step": step_name}, {"status": "processing"})


@dataclass(frozen=True)
class RoutingOutcome:
    detected_type: str
    store: str
    confidence: float | None
    reason: str | None


async def save_logs(
    session_factory: async_sessionmaker[AsyncSession],
    job: ClaimedJob,
    job_log: list[dict[str, Any]],
    document_log: list[dict[str, Any]],
) -> None:
    await update_job_and_document(session_factory, job, {"log": job_log}, {"ingestion_log": document_log})


async def mark_done(
    session_factory: async_sessionmaker[AsyncSession], job: ClaimedJob, outcome: RoutingOutcome
) -> None:
    await update_job_and_document(
        session_factory,
        job,
        {"status": "done", "error": None, "locked_at": None},
        {
            "status": "ready",
            "error": None,
            "detected_type": outcome.detected_type,
            "store": outcome.store,
            "router_confidence": outcome.confidence,
            "router_reason": outcome.reason,
        },
    )


async def mark_deferred(
    session_factory: async_sessionmaker[AsyncSession], job: ClaimedJob, error: str, available_at: datetime
) -> None:
    await update_job_and_document(
        session_factory,
        job,
        {
            "status": "queued",
            "error": error,
            "locked_at": None,
            "available_at": available_at,
            "attempts": max(job.attempts - 1, 0),
        },
        {"status": "queued"},
    )


async def mark_retry(
    session_factory: async_sessionmaker[AsyncSession], job: ClaimedJob, error: str, available_at: datetime
) -> None:
    await update_job_and_document(
        session_factory,
        job,
        {"status": "queued", "error": error, "locked_at": None, "available_at": available_at},
        {"status": "queued"},
    )


async def mark_failed(
    session_factory: async_sessionmaker[AsyncSession], job: ClaimedJob, error: str
) -> None:
    await update_job_and_document(
        session_factory,
        job,
        {"status": "failed", "error": error, "locked_at": None},
        {"status": "failed", "error": error},
    )


async def mark_interrupted(session_factory: async_sessionmaker[AsyncSession], job: ClaimedJob) -> None:
    await update_job_and_document(
        session_factory,
        job,
        {"status": "queued", "locked_at": None, "available_at": None},
        {"status": "queued"},
    )


async def update_job_only(
    session_factory: async_sessionmaker[AsyncSession], job: ClaimedJob, values: dict[str, object]
) -> None:
    async with session_factory() as session:
        await session.execute(update(Job).where(Job.id == job.id).values(**values))
        await session.commit()


async def finish_entities_job(
    session_factory: async_sessionmaker[AsyncSession], job: ClaimedJob, entry: dict[str, Any]
) -> None:
    await update_job_only(
        session_factory,
        job,
        {"status": "done", "error": None, "locked_at": None, "step": "extract_entities", "log": [*job.log, entry]},
    )


async def fail_entities_job(
    session_factory: async_sessionmaker[AsyncSession], job: ClaimedJob, error: str, entry: dict[str, Any]
) -> None:
    await update_job_only(
        session_factory,
        job,
        {"status": "failed", "error": error, "locked_at": None, "step": "extract_entities", "log": [*job.log, entry]},
    )


async def requeue_entities_job(session_factory: async_sessionmaker[AsyncSession], job: ClaimedJob) -> None:
    await update_job_only(session_factory, job, {"status": "queued", "locked_at": None, "available_at": None})


async def load_document(session_factory: async_sessionmaker[AsyncSession], document_id: str) -> Document | None:
    async with session_factory() as session:
        return await session.get(Document, document_id)
