import asyncio
import hashlib
import json
import sqlite3
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.db.session import build_engine, build_session_factory
from app.ingestion.file_types import extension_of, require_matching_content
from app.ingestion.parsed import load_parsed_document
from app.ingestion.pipeline import (
    IngestionContext,
    IngestionServices,
    PermanentStepError,
    Pipeline,
    PipelineStep,
    StepError,
    document_directory,
    original_file_path,
)
from app.ingestion.pool import ParserPool
from app.ingestion.worker import IngestionSignal, IngestionWorker
from app.llm.errors import QuotaExceeded
from app.models import AnswerCacheEntry, Document, Job, User
from tests.ingestion_fakes import FakeEmbedder, FakeGateway


@dataclass
class FakeUtcClock:
    now: datetime = field(default_factory=lambda: datetime.now(UTC))

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


@dataclass
class WorkerEnvironment:
    settings: Settings
    engine: AsyncEngine
    session_factory: async_sessionmaker[AsyncSession]
    pool: ParserPool
    user_id: str
    clock: FakeUtcClock

    def worker(self, pipeline: Pipeline) -> IngestionWorker:
        return IngestionWorker(
            self.settings, self.session_factory, self.pool, IngestionSignal(), pipeline, self.clock
        )

    def default_worker(self, embedder: FakeEmbedder | None = None) -> IngestionWorker:
        return IngestionWorker(
            self.settings,
            self.session_factory,
            self.pool,
            IngestionSignal(),
            utc_clock=self.clock,
            services=IngestionServices(self.session_factory, FakeGateway(), embedder or FakeEmbedder()),
        )

    def query(self, sql: str, *parameters: object) -> list[tuple[Any, ...]]:
        with sqlite3.connect(self.settings.app_db_path) as connection:
            return connection.execute(sql, parameters).fetchall()


@pytest.fixture
async def environment(migrated_settings: Settings) -> AsyncIterator[WorkerEnvironment]:
    engine = build_engine(migrated_settings.app_db_path)
    session_factory = build_session_factory(engine)
    async with session_factory() as session:
        user = User(email="alice@example.com")
        session.add(user)
        await session.commit()
    pool = ParserPool(1)
    try:
        yield WorkerEnvironment(migrated_settings, engine, session_factory, pool, user.id, FakeUtcClock())
    finally:
        await asyncio.to_thread(pool.shutdown)
        await engine.dispose()


async def seed_document(
    environment: WorkerEnvironment, filename: str, content: bytes, job_values: dict[str, Any] | None = None
) -> tuple[str, str]:
    extension = extension_of(filename)
    async with environment.session_factory() as session:
        document = Document(
            user_id=environment.user_id,
            filename=filename,
            mime_type="text/plain",
            size_bytes=len(content),
            content_hash=hashlib.sha256(content).hexdigest(),
            status="queued",
        )
        session.add(document)
        await session.flush()
        job = Job(document_id=document.id, **{"status": "queued", **(job_values or {})})
        session.add(job)
        await session.commit()
    directory = document_directory(environment.settings.uploads_dir, environment.user_id, document.id)
    directory.mkdir(parents=True, exist_ok=True)
    original_file_path(directory, extension).write_bytes(content)
    return document.id, job.id


async def drain(worker: IngestionWorker) -> None:
    while await worker.run_once():
        pass


def recording_pipeline(processed: list[str]) -> Pipeline:
    async def record(context: IngestionContext) -> IngestionContext:
        processed.append(context.job_id)
        await asyncio.sleep(0.002)
        return context

    return (PipelineStep("record", record),)


def failing_pipeline() -> Pipeline:
    async def explode(context: IngestionContext) -> IngestionContext:
        raise StepError("the parser could not read page 3")

    return (PipelineStep("parse_document", explode),)


async def test_two_workers_never_process_the_same_job(environment: WorkerEnvironment) -> None:
    job_ids = [(await seed_document(environment, f"file_{index}.txt", f"text {index}".encode()))[1] for index in range(12)]
    processed: list[str] = []
    workers = [environment.worker(recording_pipeline(processed)) for _ in range(2)]
    for worker in workers:
        await worker.open()

    try:
        await asyncio.gather(*(drain(worker) for worker in workers))
    finally:
        for worker in workers:
            await worker.close()

    assert sorted(processed) == sorted(job_ids)
    assert len(set(processed)) == len(processed)
    assert environment.query("SELECT DISTINCT status, attempts FROM jobs") == [("done", 1)]
    assert environment.query("SELECT DISTINCT status FROM documents") == [("ready",)]


async def test_stale_running_job_is_requeued_and_processed_on_startup(environment: WorkerEnvironment) -> None:
    timeout = environment.settings.ingestion_job_timeout_seconds
    stale_document, stale_job = await seed_document(
        environment,
        "stale.txt",
        b"stale",
        {"status": "running", "attempts": 1, "locked_at": environment.clock() - timedelta(seconds=timeout + 60)},
    )
    _fresh_document, fresh_job = await seed_document(
        environment,
        "fresh.txt",
        b"fresh",
        {"status": "running", "attempts": 1, "locked_at": environment.clock() - timedelta(seconds=5)},
    )
    environment.query("UPDATE documents SET status = 'processing' WHERE id = ?", stale_document)
    processed: list[str] = []
    worker = environment.worker(recording_pipeline(processed))

    await worker.start()
    try:
        for _ in range(200):
            if environment.query("SELECT status FROM jobs WHERE id = ?", stale_job) == [("done",)]:
                break
            await asyncio.sleep(0.025)
    finally:
        await worker.stop()

    assert processed == [stale_job]
    assert environment.query("SELECT status, attempts FROM jobs WHERE id = ?", stale_job) == [("done", 2)]
    assert environment.query("SELECT status FROM jobs WHERE id = ?", fresh_job) == [("running",)]


async def test_failed_job_retries_with_backoff_then_fails_with_readable_error(environment: WorkerEnvironment) -> None:
    document_id, job_id = await seed_document(environment, "broken.txt", b"broken")
    worker = environment.worker(failing_pipeline())
    await worker.open()
    try:
        assert await worker.run_once()
        first = environment.query("SELECT status, attempts, error FROM jobs WHERE id = ?", job_id)
        assert first == [("queued", 1, "parse_document: the parser could not read page 3")]
        assert environment.query("SELECT status FROM documents WHERE id = ?", document_id) == [("queued",)]

        assert not await worker.run_once()
        environment.clock.advance(environment.settings.ingestion_retry_base_seconds)
        assert await worker.run_once()
        assert environment.query("SELECT status, attempts FROM jobs WHERE id = ?", job_id) == [("queued", 2)]

        environment.clock.advance(environment.settings.ingestion_retry_base_seconds * 2 - 1)
        assert not await worker.run_once()
        environment.clock.advance(1)
        assert await worker.run_once()
    finally:
        await worker.close()

    expected_error = "Failed after 3 attempts. parse_document: the parser could not read page 3"
    assert environment.query("SELECT status, attempts, error FROM jobs WHERE id = ?", job_id) == [
        ("failed", 3, expected_error)
    ]
    assert environment.query("SELECT status, error FROM documents WHERE id = ?", document_id) == [
        ("failed", expected_error)
    ]


async def test_cancelled_job_goes_back_to_the_queue(environment: WorkerEnvironment) -> None:
    document_id, job_id = await seed_document(environment, "slow.txt", b"slow")
    started = asyncio.Event()

    async def hang(context: IngestionContext) -> IngestionContext:
        started.set()
        await asyncio.Event().wait()
        return context

    worker = environment.worker((PipelineStep("parse_document", hang),))
    await worker.open()
    try:
        task = asyncio.create_task(worker.run_once())
        await asyncio.wait_for(started.wait(), timeout=5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    finally:
        await worker.close()

    assert environment.query("SELECT status, locked_at FROM jobs WHERE id = ?", job_id) == [("queued", None)]
    assert environment.query("SELECT status FROM documents WHERE id = ?", document_id) == [("queued",)]


async def test_default_pipeline_parses_in_the_process_pool_and_marks_ready(environment: WorkerEnvironment) -> None:
    document_id, job_id = await seed_document(environment, "notes.md", b"# Title\n\nSome notes.")
    worker = environment.default_worker()
    await worker.open()
    try:
        assert await worker.run_once()
    finally:
        await worker.close()

    assert environment.query("SELECT status, step FROM jobs WHERE id = ?", job_id) == [("done", "store_chunks")]
    assert environment.query(
        "SELECT status, store, detected_type, error FROM documents WHERE id = ?", document_id
    ) == [("ready", "vector", "unstructured", None)]
    parsed = load_parsed_document(
        document_directory(environment.settings.uploads_dir, environment.user_id, document_id)
    )
    assert [block.text for block in parsed.blocks] == ["Title", "Some notes."]


async def test_tampered_file_fails_validation(environment: WorkerEnvironment) -> None:
    environment.settings.ingestion_retry_base_seconds = 0
    document_id, job_id = await seed_document(environment, "notes.txt", b"original text")
    directory = document_directory(environment.settings.uploads_dir, environment.user_id, document_id)
    original_file_path(directory, "txt").write_bytes(b"changed text!")
    assert require_matching_content(original_file_path(directory, "txt"), "txt") == "text/plain"
    worker = environment.default_worker()
    await worker.open()
    try:
        await drain(worker)
    finally:
        await worker.close()

    [(status, error)] = environment.query("SELECT status, error FROM documents WHERE id = ?", document_id)
    assert status == "failed"
    assert error == "Failed after 3 attempts. validate_file: The stored file content does not match the upload hash"
    assert environment.query("SELECT status FROM jobs WHERE id = ?", job_id) == [("failed",)]


async def test_deleted_document_job_is_skipped(environment: WorkerEnvironment) -> None:
    document_id, _job_id = await seed_document(environment, "gone.txt", b"gone")
    processed: list[str] = []
    worker = environment.worker(recording_pipeline(processed))
    await worker.open()
    try:
        async with environment.session_factory() as session:
            await session.execute(delete(Document).where(Document.id == document_id))
            await session.commit()
        assert not await worker.run_once()
    finally:
        await worker.close()

    assert processed == []


def read_log(environment: WorkerEnvironment, document_id: str) -> list[dict[str, Any]]:
    [(raw,)] = environment.query("SELECT ingestion_log FROM documents WHERE id = ?", document_id)
    return json.loads(raw)


async def test_every_step_is_logged_on_the_document_and_job(environment: WorkerEnvironment) -> None:
    document_id, job_id = await seed_document(environment, "notes.md", b"# Title\n\nSome notes.")
    worker = environment.default_worker()
    await worker.open()
    try:
        assert await worker.run_once()
    finally:
        await worker.close()

    log = read_log(environment, document_id)
    assert [entry["step"] for entry in log] == [
        "validate_file",
        "parse_document",
        "profile_document",
        "route_document",
        "clear_document_index",
        "store_tables",
        "store_chunks",
    ]
    assert all(entry["status"] == "ok" and entry["attempt"] == 1 for entry in log)
    assert log[3]["detail"]["decided_by"] == "rules"
    assert log[6]["requests"] == 1
    [(job_log,)] = environment.query("SELECT log FROM jobs WHERE id = ?", job_id)
    assert json.loads(job_log) == log


async def test_permanent_step_error_fails_without_retrying(environment: WorkerEnvironment) -> None:
    document_id, job_id = await seed_document(environment, "notes.txt", b"notes")

    async def refuse(context: IngestionContext) -> IngestionContext:
        raise PermanentStepError("Marked as structured, but the document has no tables to load into SQL")

    worker = environment.worker((PipelineStep("route_document", refuse),))
    await worker.open()
    try:
        assert await worker.run_once()
    finally:
        await worker.close()

    expected = "route_document: Marked as structured, but the document has no tables to load into SQL"
    assert environment.query("SELECT status, attempts, error FROM jobs WHERE id = ?", job_id) == [
        ("failed", 1, expected)
    ]
    assert read_log(environment, document_id)[0]["status"] == "failed"


async def test_quota_exhaustion_defers_the_job_without_using_an_attempt(environment: WorkerEnvironment) -> None:
    document_id, job_id = await seed_document(environment, "notes.md", b"# Title\n\nSome notes.")
    resets_at = environment.clock.now + timedelta(hours=5)
    worker = environment.default_worker(FakeEmbedder(error=QuotaExceeded(resets_at)))
    await worker.open()
    try:
        assert await worker.run_once()
        assert not await worker.run_once()
    finally:
        await worker.close()

    [(status, attempts, available_at)] = environment.query(
        "SELECT status, attempts, available_at FROM jobs WHERE id = ?", job_id
    )
    assert (status, attempts) == ("queued", 0)
    assert available_at.startswith(resets_at.astimezone(UTC).strftime("%Y-%m-%d %H:%M"))
    assert read_log(environment, document_id)[-1]["status"] == "deferred"


async def test_a_finished_ingestion_clears_the_users_cached_answers(environment: WorkerEnvironment) -> None:
    await seed_document(environment, "notes.txt", b"fresh notes")
    async with environment.session_factory() as session:
        session.add(
            AnswerCacheEntry(
                user_id=environment.user_id,
                cache_key="k" * 64,
                scope_hash="s" * 64,
                mode="auto",
                question="What changed?",
                answer="Nothing yet.",
            )
        )
        await session.commit()
    worker = environment.worker(recording_pipeline([]))
    await worker.open()

    try:
        await drain(worker)
    finally:
        await worker.close()

    assert environment.query("SELECT COUNT(*) FROM answer_cache") == [(0,)]
