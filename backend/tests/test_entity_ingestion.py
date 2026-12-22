import sqlite3
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.db.session import build_engine, build_session_factory
from app.ingestion.entities import queue_entity_backfill, refresh_document_entities
from app.ingestion.entity_extraction import (
    EntityExtractionRequest,
    entities_version,
    extract_entities_in_worker,
)
from app.ingestion.jobs import requeue_stale_jobs
from app.ingestion.pipeline import IngestionServices
from app.ingestion.pool import ParserPool
from app.ingestion.steps import DEFAULT_PIPELINE, ENTITY_STEP, pipeline_for
from app.ingestion.worker import IngestionSignal, IngestionWorker
from app.models import Chunk, Document, Job, User
from app.models.job import ENTITIES_JOB
from app.scripts.backfill_entities import BackfillRefused, queue_backfill
from app.services.documents import (
    delete_document,
    list_documents,
    read_document_details,
    reindex_document,
)
from app.services.entity_names import normalize_name, question_ngrams
from app.services.entity_terms import NO_TERMS, EntityTermsError, load_entity_terms
from tests.graph_fakes import FailingPool, InlinePool

INGEST_LOG = [{"attempt": 1, "step": "store_chunks", "status": "ok", "duration_ms": 5, "requests": 2, "at": "x"}]


def found_names(text: str, patterns: tuple[str, ...] = (), digest: str = "none") -> dict[str, str]:
    [entities] = extract_entities_in_worker(EntityExtractionRequest((text,), patterns, digest))
    return {entity.normalized_name: entity.type for entity in entities}


def test_names_are_normalized_the_same_way_for_documents_and_questions() -> None:
    assert normalize_name("The Falcon Database") == "falcon database"
    assert normalize_name("Ravi\u2019s") == "ravi"
    assert normalize_name("  Project   ATLAS ") == "project atlas"
    grams = question_ngrams("Was Ravi's project affected by the Falcon database outage?")
    assert {"ravi", "project", "falcon database", "ravi project affected by"} <= set(grams)
    assert "was" not in grams
    assert "the" not in grams


def test_spacy_keeps_people_organisations_and_places_and_drops_dates() -> None:
    names = found_names("Meera Iyer manages the team at Orbis Labs in London since 3 March 2026, with 40 people.")

    assert names["meera iyer"] == "person"
    assert names["orbis labs"] == "organisation"
    assert names["london"] == "place"
    assert not any(character.isdigit() for name in names for character in name)


def test_custom_terms_add_names_the_model_misses(tmp_path: Path) -> None:
    terms_file = tmp_path / "terms.jsonl"
    terms_file.write_text(
        '{"label": "PERSON", "pattern": "Ravi"}\n\n{"label": "PRODUCT", "pattern": "falcon"}\n', encoding="utf-8"
    )
    terms = load_entity_terms(terms_file)

    without_terms = found_names("Ravi leads Project Atlas, which runs on Falcon.")
    with_terms = found_names("Ravi leads Project Atlas, which runs on Falcon.", terms.patterns, terms.digest)

    assert "ravi" not in without_terms
    assert with_terms["ravi"] == "person"
    assert with_terms["falcon"] == "product"
    assert entities_version(terms) != entities_version(NO_TERMS)


def test_invalid_terms_file_is_reported(tmp_path: Path) -> None:
    terms_file = tmp_path / "terms.jsonl"
    terms_file.write_text('{"label": "DATE", "pattern": "Monday"}\n', encoding="utf-8")

    with pytest.raises(EntityTermsError, match="line 1"):
        load_entity_terms(terms_file)


def test_entity_step_runs_only_when_the_graph_is_enabled(settings: Settings) -> None:
    assert pipeline_for(settings) == DEFAULT_PIPELINE
    assert pipeline_for(settings.model_copy(update={"graph_enabled": True}))[-1] == ENTITY_STEP


@dataclass
class Store:
    settings: Settings
    engine: AsyncEngine
    session_factory: async_sessionmaker[AsyncSession]
    user_id: str

    def rows(self, sql: str, *parameters: object) -> list[tuple[Any, ...]]:
        with sqlite3.connect(self.settings.app_db_path) as connection:
            return connection.execute(sql, parameters).fetchall()

    async def document(self, name: str, parents: list[str], job_status: str = "done") -> str:
        async with self.session_factory() as session:
            document = Document(
                user_id=self.user_id,
                filename=name,
                mime_type="text/plain",
                size_bytes=1,
                content_hash=name,
                status="ready",
                detected_type="unstructured",
                store="vector",
                ingestion_log=INGEST_LOG,
            )
            session.add(document)
            await session.flush()
            session.add(Job(document_id=document.id, status=job_status, step="store_chunks", log=INGEST_LOG))
            for ordinal, content in enumerate(parents):
                session.add(
                    Chunk(document_id=document.id, user_id=self.user_id, ordinal=ordinal, content=content, content_hash="h")
                )
            await session.commit()
            return document.id

    async def refresh(self, document_id: str) -> None:
        await refresh_document_entities(self.session_factory, InlinePool(), NO_TERMS, document_id, self.user_id)

    def entity_names(self) -> set[str]:
        return {row[0] for row in self.rows("SELECT normalized_name FROM entities")}

    def worker(self, pool: Any = None) -> IngestionWorker:
        return IngestionWorker(
            self.settings,
            self.session_factory,
            cast(ParserPool, pool or InlinePool()),
            IngestionSignal(),
            services=IngestionServices(self.session_factory),
        )


@pytest.fixture
async def store(migrated_settings: Settings) -> AsyncIterator[Store]:
    engine = build_engine(migrated_settings.app_db_path)
    session_factory = build_session_factory(engine)
    async with session_factory() as session:
        user = User(email="graph@example.com")
        session.add(user)
        await session.commit()
    try:
        yield Store(migrated_settings, engine, session_factory, user.id)
    finally:
        await engine.dispose()


ATLAS_PARENTS = ["Meera Iyer runs Orbis Labs in London.", "Orbis Labs partners with Nimbus Systems in Berlin."]


async def test_refresh_stores_entities_and_links_and_is_idempotent(store: Store) -> None:
    document_id = await store.document("atlas.txt", ATLAS_PARENTS)

    await store.refresh(document_id)
    first = (store.rows("SELECT * FROM entities ORDER BY id"), store.rows("SELECT * FROM chunk_entities ORDER BY 2, 3"))
    await store.refresh(document_id)
    second = (store.rows("SELECT * FROM entities ORDER BY id"), store.rows("SELECT * FROM chunk_entities ORDER BY 2, 3"))

    assert first == second
    assert {"meera iyer", "orbis labs", "london", "nimbus systems", "berlin"} <= store.entity_names()
    orbis_links = store.rows(
        "SELECT count(*) FROM chunk_entities JOIN entities ON entities.id = entity_id WHERE normalized_name = 'orbis labs'"
    )
    assert orbis_links == [(2,)]
    assert store.rows("SELECT entities_version FROM documents") == [(entities_version(NO_TERMS),)]


async def test_deleting_a_document_removes_its_links_and_orphan_entities(store: Store) -> None:
    first = await store.document("first.txt", ["Meera Iyer joined Orbis Labs in London."])
    second = await store.document("second.txt", ["Orbis Labs opened an office in Berlin."])
    await store.refresh(first)
    await store.refresh(second)

    async with store.session_factory() as session:
        assert await delete_document(session, store.settings, store.user_id, first)

    assert store.entity_names() == {"orbis labs", "berlin"}
    remaining_chunks = {row[0] for row in store.rows("SELECT chunk_id FROM chunk_entities")}
    second_chunks = {row[0] for row in store.rows("SELECT id FROM chunks WHERE document_id = ?", second)}
    assert remaining_chunks == second_chunks


async def test_failed_extraction_still_finishes_ingestion(store: Store) -> None:
    document_id = await store.document("broken.txt", ATLAS_PARENTS, job_status="queued")
    async with store.session_factory() as session:
        await session.execute(update(Document).values(status="queued"))
        await session.commit()
    worker = IngestionWorker(
        store.settings,
        store.session_factory,
        cast(ParserPool, FailingPool()),
        IngestionSignal(),
        (ENTITY_STEP,),
        services=IngestionServices(store.session_factory),
    )
    await worker.open()
    try:
        assert await worker.run_once()
    finally:
        await worker.close()

    assert store.rows("SELECT status FROM documents WHERE id = ?", document_id) == [("ready",)]
    assert store.rows("SELECT status FROM jobs") == [("done",)]
    [(ingestion_log,)] = store.rows("SELECT ingestion_log FROM documents")
    assert "entity extraction failed" in ingestion_log
    assert store.entity_names() == set()


async def test_backfill_queues_one_job_per_stale_document(store: Store) -> None:
    document_id = await store.document("atlas.txt", ATLAS_PARENTS)
    await store.document("empty.txt", [])
    version = entities_version(NO_TERMS)

    first = await queue_entity_backfill(store.session_factory, version)
    second = await queue_entity_backfill(store.session_factory, version)
    await store.refresh(document_id)
    third = await queue_entity_backfill(store.session_factory, version)

    assert (first.queued, first.already_queued, first.up_to_date) == (1, 0, 0)
    assert (second.queued, second.already_queued, second.up_to_date) == (0, 1, 0)
    assert (third.queued, third.already_queued, third.up_to_date) == (0, 0, 1)
    assert store.rows("SELECT count(*) FROM jobs WHERE kind = 'entities'") == [(1,)]


async def test_entities_jobs_never_touch_document_state_or_checks(store: Store) -> None:
    document_id = await store.document("atlas.txt", ATLAS_PARENTS)
    await queue_entity_backfill(store.session_factory, entities_version(NO_TERMS))
    before = store.rows("SELECT status, error, ingestion_log, detected_type, store FROM documents")
    async with store.session_factory() as session:
        await session.execute(
            update(Job).where(Job.kind == ENTITIES_JOB).values(status="running", step="extract_entities", log=[{"requests": 9}])
        )
        await session.commit()

    async with store.session_factory() as session:
        [listed] = await list_documents(session, store.user_id)
        details = await read_document_details(session, store.user_id, document_id)
    assert listed.step == "store_chunks"
    assert details is not None and details.requests_spent == 2
    assert store.rows("SELECT status, error, ingestion_log, detected_type, store FROM documents") == before
    async with store.session_factory() as session:
        assert await reindex_document(session, store.user_id, document_id)

    other_id = await store.document("other.txt", ["Orbis Labs is in London."])
    async with store.session_factory() as session:
        session.add(Job(document_id=other_id, kind=ENTITIES_JOB, status="running"))
        await session.commit()
    async with store.session_factory() as session:
        assert await delete_document(session, store.settings, store.user_id, other_id)


async def test_worker_runs_entities_jobs_without_changing_the_document(store: Store) -> None:
    document_id = await store.document("atlas.txt", ATLAS_PARENTS)
    await queue_entity_backfill(store.session_factory, entities_version(NO_TERMS))
    before = store.rows("SELECT status, error, ingestion_log, detected_type, store, router_reason FROM documents")
    worker = store.worker()
    await worker.open()
    try:
        assert await worker.run_once()
    finally:
        await worker.close()

    assert store.rows("SELECT status, error, ingestion_log, detected_type, store, router_reason FROM documents") == before
    assert store.rows("SELECT status FROM jobs WHERE kind = 'entities'") == [("done",)]
    assert "orbis labs" in store.entity_names()
    async with store.session_factory() as session:
        [listed] = await list_documents(session, store.user_id)
        version = await session.scalar(select(Document.entities_version).where(Document.id == document_id))
    assert listed.step == "store_chunks"
    assert version == entities_version(NO_TERMS)


async def test_stale_entities_job_requeue_leaves_the_document_alone(store: Store) -> None:
    document_id = await store.document("atlas.txt", ATLAS_PARENTS)
    async with store.session_factory() as session:
        session.add(Job(document_id=document_id, kind=ENTITIES_JOB, status="running", locked_at=datetime.now(UTC)))
        await session.commit()

    requeued = await requeue_stale_jobs(store.session_factory, datetime.now(UTC) + timedelta(hours=1))

    assert len(requeued) == 1
    assert store.rows("SELECT status FROM documents") == [("ready",)]
    assert store.rows("SELECT status FROM jobs WHERE kind = 'entities'") == [("queued",)]


async def test_reindexing_clears_entity_links_and_the_version(store: Store) -> None:
    from app.ingestion.indexing import clear_document_index
    from app.ingestion.pipeline import IngestionContext

    document_id = await store.document("atlas.txt", ATLAS_PARENTS)
    await store.refresh(document_id)
    context = IngestionContext(
        job_id="job",
        document_id=document_id,
        user_id=store.user_id,
        filename="atlas.txt",
        extension="txt",
        size_bytes=1,
        content_hash="atlas.txt",
        document_dir=store.settings.uploads_dir,
        settings=store.settings,
        pool=cast(ParserPool, InlinePool()),
        services=IngestionServices(store.session_factory),
    )

    await clear_document_index(context)

    assert store.entity_names() == set()
    assert store.rows("SELECT entities_version FROM documents") == [(None,)]
    assert context.step_detail["orphan_entities_removed"] == 5


async def test_backfill_script_refuses_when_the_graph_is_disabled(migrated_settings: Settings) -> None:
    with pytest.raises(BackfillRefused, match="GRAPH_ENABLED"):
        await queue_backfill(migrated_settings)


async def test_backfill_script_queues_jobs_on_a_test_database(store: Store) -> None:
    await store.document("atlas.txt", ATLAS_PARENTS)

    result = await queue_backfill(store.settings.model_copy(update={"graph_enabled": True}))

    assert result.queued == 1
