import asyncio
import contextlib
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import aiosqlite
import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.db.session import open_autocommit_connection
from app.ingestion.entities import run_entities_job
from app.ingestion.file_types import extension_of
from app.ingestion.jobs import (
    ClaimedJob,
    RoutingOutcome,
    claim_next_job,
    fail_entities_job,
    finish_entities_job,
    load_document,
    mark_deferred,
    mark_done,
    mark_failed,
    mark_interrupted,
    mark_retry,
    mark_step,
    requeue_entities_job,
    requeue_stale_jobs,
    save_logs,
)
from app.ingestion.pipeline import (
    IngestionContext,
    IngestionServices,
    PermanentStepError,
    Pipeline,
    StepError,
    document_directory,
)
from app.ingestion.pool import ParserPool
from app.ingestion.steps import pipeline_for
from app.llm.errors import QuotaExceeded
from app.models.base import utc_now
from app.models.job import ENTITIES_JOB
from app.services.answer_cache import invalidate_answers_for_document

logger = structlog.get_logger(__name__)

UtcClock = Callable[[], datetime]


async def forget_cached_answers(session_factory: async_sessionmaker[AsyncSession], document_id: str) -> None:
    async with session_factory() as session:
        await invalidate_answers_for_document(session, document_id)
        await session.commit()


class JobFailed(Exception):
    def __init__(self, message: str, permanent: bool = False) -> None:
        super().__init__(message)
        self.permanent = permanent


class JobDeferred(Exception):
    def __init__(self, message: str, resume_at: datetime) -> None:
        super().__init__(message)
        self.resume_at = resume_at


class JobLog:
    def __init__(self, job: ClaimedJob) -> None:
        self.attempt = job.attempts
        self.job_entries: list[dict[str, Any]] = list(job.log)
        self.attempt_entries: list[dict[str, Any]] = []

    def add(self, entry: dict[str, Any]) -> None:
        full_entry = {"attempt": self.attempt, **entry}
        self.job_entries.append(full_entry)
        self.attempt_entries.append(full_entry)


class IngestionSignal:
    def __init__(self) -> None:
        self._event = asyncio.Event()

    def notify(self) -> None:
        self._event.set()

    async def wait(self, timeout_seconds: float) -> None:
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self._event.wait(), timeout_seconds)
        self._event.clear()


class IngestionWorker:
    def __init__(
        self,
        settings: Settings,
        session_factory: async_sessionmaker[AsyncSession],
        pool: ParserPool,
        signal: IngestionSignal,
        pipeline: Pipeline | None = None,
        utc_clock: UtcClock = utc_now,
        services: IngestionServices | None = None,
    ) -> None:
        self._settings = settings
        self._session_factory = session_factory
        self._pool = pool
        self._signal = signal
        self._pipeline = pipeline if pipeline is not None else pipeline_for(settings)
        self._utc_clock = utc_clock
        self._services = services or IngestionServices(session_factory=session_factory)
        self._connection: aiosqlite.Connection | None = None
        self._task: asyncio.Task[None] | None = None

    async def open(self) -> None:
        if self._connection is None:
            self._connection = await open_autocommit_connection(self._settings.app_db_path)

    async def close(self) -> None:
        if self._connection is not None:
            await self._connection.close()
            self._connection = None

    async def requeue_stale_jobs(self) -> list[str]:
        cutoff = self._utc_clock() - timedelta(seconds=self._settings.ingestion_job_timeout_seconds)
        job_ids = await requeue_stale_jobs(self._session_factory, cutoff)
        if job_ids:
            logger.warning("ingestion_jobs_requeued", job_ids=job_ids)
        return job_ids

    async def start(self) -> None:
        await self.requeue_stale_jobs()
        await self.open()
        self._task = asyncio.create_task(self.run_forever(), name="ingestion-worker")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None
        await self.close()

    async def run_forever(self) -> None:
        while True:
            try:
                processed = await self.run_once()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("ingestion_worker_error")
                processed = False
            if not processed:
                await self._signal.wait(self._settings.ingestion_poll_seconds)

    async def run_once(self) -> bool:
        if self._connection is None:
            raise RuntimeError("Call open() before running the ingestion worker")
        job = await claim_next_job(self._connection, self._utc_clock())
        if job is None:
            return False
        await self.process(job)
        return True

    async def process(self, job: ClaimedJob) -> None:
        if job.kind == ENTITIES_JOB:
            await self.process_entities(job)
            return
        context = await self._build_context(job)
        if context is None:
            logger.info("ingestion_document_missing", job_id=job.id, document_id=job.document_id)
            return
        logger.info("ingestion_job_started", job_id=job.id, document_id=job.document_id, attempt=job.attempts)
        log = JobLog(job)
        await save_logs(self._session_factory, job, log.job_entries, log.attempt_entries)
        try:
            context = await self._run_steps(job, context, log)
        except asyncio.CancelledError:
            await mark_interrupted(self._session_factory, job)
            raise
        except JobDeferred as deferral:
            await mark_deferred(self._session_factory, job, str(deferral), deferral.resume_at)
            logger.warning("ingestion_job_deferred", job_id=job.id, resume_at=deferral.resume_at.isoformat())
            return
        except JobFailed as failure:
            await self._handle_failure(job, str(failure), failure.permanent)
            return
        await mark_done(self._session_factory, job, routing_outcome(context))
        await forget_cached_answers(self._session_factory, job.document_id)
        logger.info("ingestion_job_done", job_id=job.id, document_id=job.document_id)

    def entities_entry(self, job: ClaimedJob, started: float, status: str, **values: Any) -> dict[str, Any]:
        return {
            "attempt": job.attempts,
            "step": "extract_entities",
            "status": status,
            "duration_ms": round((time.perf_counter() - started) * 1000),
            "requests": 0,
            "at": self._utc_clock().isoformat(),
            **values,
        }

    async def process_entities(self, job: ClaimedJob) -> None:
        started = time.perf_counter()
        try:
            detail = await run_entities_job(self._session_factory, self._pool, self._settings, job.document_id)
        except asyncio.CancelledError:
            await requeue_entities_job(self._session_factory, job)
            raise
        except Exception as error:
            logger.exception("entities_job_failed", job_id=job.id, document_id=job.document_id)
            message = f"{type(error).__name__}: {error}"
            await fail_entities_job(self._session_factory, job, message, self.entities_entry(job, started, "failed", error=message))
            return
        await finish_entities_job(self._session_factory, job, self.entities_entry(job, started, "ok", detail=detail))
        await forget_cached_answers(self._session_factory, job.document_id)
        logger.info("entities_job_done", job_id=job.id, document_id=job.document_id)

    async def _build_context(self, job: ClaimedJob) -> IngestionContext | None:
        document = await load_document(self._session_factory, job.document_id)
        if document is None:
            return None
        return IngestionContext(
            job_id=job.id,
            document_id=document.id,
            user_id=document.user_id,
            filename=document.filename,
            extension=extension_of(document.filename),
            size_bytes=document.size_bytes,
            content_hash=document.content_hash,
            document_dir=document_directory(self._settings.uploads_dir, document.user_id, document.id),
            settings=self._settings,
            pool=self._pool,
            services=self._services,
            route_override=document.route_override,
        )

    async def _record(self, job: ClaimedJob, log: JobLog, entry: dict[str, Any]) -> None:
        log.add(entry)
        await save_logs(self._session_factory, job, log.job_entries, log.attempt_entries)

    async def _run_steps(self, job: ClaimedJob, context: IngestionContext, log: JobLog) -> IngestionContext:
        for step in self._pipeline:
            await mark_step(self._session_factory, job, step.name)
            context.step_detail = {}
            timer = StepTimer(step.name, time.perf_counter(), context.requests_spent)

            try:
                context = await step.run(context)
            except asyncio.CancelledError:
                raise
            except QuotaExceeded as error:
                await self._record(job, log, timer.entry(context, self._utc_clock(), "deferred", error=str(error)))
                raise JobDeferred(f"{step.name}: {error}", error.resets_at) from error
            except StepError as error:
                await self._record(job, log, timer.entry(context, self._utc_clock(), "failed", error=str(error)))
                raise JobFailed(f"{step.name}: {error}", isinstance(error, PermanentStepError)) from error
            except Exception as error:
                logger.exception("ingestion_step_crashed", job_id=job.id, step=step.name)
                message = f"{type(error).__name__}: {error}"
                await self._record(job, log, timer.entry(context, self._utc_clock(), "failed", error=message))
                raise JobFailed(f"{step.name} failed unexpectedly: {message}") from error
            await self._record(job, log, timer.entry(context, self._utc_clock(), "ok", detail=context.step_detail))
        return context

    def _retry_delay(self, attempts: int) -> timedelta:
        return timedelta(seconds=self._settings.ingestion_retry_base_seconds * 2 ** (attempts - 1))

    async def _handle_failure(self, job: ClaimedJob, message: str, permanent: bool) -> None:
        if permanent or job.attempts >= self._settings.ingestion_max_attempts:
            error = message if permanent else f"Failed after {job.attempts} attempts. {message}"
            await mark_failed(self._session_factory, job, error)
            logger.warning("ingestion_job_failed", job_id=job.id, error=error)
            return
        available_at = self._utc_clock() + self._retry_delay(job.attempts)
        await mark_retry(self._session_factory, job, message, available_at)
        logger.warning("ingestion_job_retrying", job_id=job.id, attempt=job.attempts, error=message)


@dataclass(frozen=True)
class StepTimer:
    step_name: str
    started: float
    requests_before: int

    def entry(self, context: IngestionContext, at: datetime, status: str, **values: Any) -> dict[str, Any]:
        return {
            "step": self.step_name,
            "status": status,
            "duration_ms": round((time.perf_counter() - self.started) * 1000),
            "requests": context.requests_spent - self.requests_before,
            "at": at.isoformat(),
            **values,
        }


def routing_outcome(context: IngestionContext) -> RoutingOutcome:
    route = context.route
    return RoutingOutcome(
        detected_type=context.detected_type,
        store=context.store,
        confidence=route.confidence if route is not None else None,
        reason=route.reason if route is not None else None,
    )
