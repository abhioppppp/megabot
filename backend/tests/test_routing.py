import asyncio
import hashlib
import json
import sqlite3
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
import sqlite_vec
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.config import OPENROUTER_BASE_URL, Settings
from app.db.datasets import open_dataset_reader
from app.db.session import build_engine, build_session_factory
from app.ingestion.file_types import extension_of
from app.ingestion.indexing import ColumnDescription, ColumnDescriptions
from app.ingestion.pipeline import (
    IngestionServices,
    document_directory,
    original_file_path,
)
from app.ingestion.pool import ParserPool
from app.ingestion.router import RouterVerdict
from app.ingestion.worker import IngestionSignal, IngestionWorker
from app.llm.errors import AllModelsFailed, FailedAttempt
from app.llm.services import build_llm_services
from app.models import Document, Job, User
from tests.ingestion_fakes import FakeEmbedder, FakeGateway
from tests.ingestion_files import (
    write_csv,
    write_messy_xlsx,
    write_prose_pdf,
    write_single_column_csv,
    write_table_and_prose_pdf,
    write_two_sheet_xlsx,
)
from tests.llm_fakes import EMBEDDINGS_URL, embedding_reply, request_body

FileWriter = Callable[[Path], Path]


@dataclass
class RoutingEnvironment:
    settings: Settings
    engine: AsyncEngine
    session_factory: async_sessionmaker[AsyncSession]
    pool: ParserPool
    user_id: str
    scratch: Path
    gateway: FakeGateway = field(default_factory=FakeGateway)
    embedder: FakeEmbedder = field(default_factory=FakeEmbedder)

    def services(self) -> IngestionServices:
        return IngestionServices(self.session_factory, self.gateway, self.embedder)

    def query(self, sql: str, *parameters: object) -> list[tuple[Any, ...]]:
        with sqlite3.connect(self.settings.app_db_path) as connection:
            return connection.execute(sql, parameters).fetchall()

    def scalar(self, sql: str, *parameters: object) -> Any:
        return self.query(sql, *parameters)[0][0]

    async def run_jobs(self, services: IngestionServices | None = None) -> None:
        worker = IngestionWorker(
            self.settings, self.session_factory, self.pool, IngestionSignal(), services=services or self.services()
        )
        await worker.open()
        try:
            while await worker.run_once():
                pass
        finally:
            await worker.close()

    async def add_document(self, filename: str, writer: FileWriter) -> str:
        content = writer(self.scratch / filename).read_bytes()
        async with self.session_factory() as session:
            document = Document(
                user_id=self.user_id,
                filename=filename,
                mime_type="application/octet-stream",
                size_bytes=len(content),
                content_hash=hashlib.sha256(content).hexdigest(),
                status="queued",
            )
            session.add(document)
            await session.flush()
            session.add(Job(document_id=document.id, status="queued"))
            await session.commit()
        directory = document_directory(self.settings.uploads_dir, self.user_id, document.id)
        directory.mkdir(parents=True, exist_ok=True)
        original_file_path(directory, extension_of(filename)).write_bytes(content)
        return document.id

    async def ingest(self, filename: str, writer: FileWriter, services: IngestionServices | None = None) -> str:
        document_id = await self.add_document(filename, writer)
        await self.run_jobs(services)
        return document_id

    async def reindex(
        self, document_id: str, override: str | None = None, services: IngestionServices | None = None
    ) -> None:
        async with self.session_factory() as session:
            document = await session.get(Document, document_id)
            assert document is not None
            document.route_override = override
            document.status = "queued"
            session.add(Job(document_id=document_id, status="queued"))
            await session.commit()
        await self.run_jobs(services)

    def document(self, document_id: str) -> dict[str, Any]:
        [row] = self.query(
            "SELECT status, detected_type, store, router_confidence, router_reason, error "
            "FROM documents WHERE id = ?",
            document_id,
        )
        return dict(zip(("status", "detected_type", "store", "confidence", "reason", "error"), row, strict=True))

    def dataset_tables(self, document_id: str) -> list[str]:
        return [row[0] for row in self.query("SELECT table_name FROM datasets WHERE document_id = ?", document_id)]

    def index_counts(self, document_id: str) -> tuple[int, int, int, int]:
        children = self.scalar(
            "SELECT COUNT(*) FROM chunks WHERE document_id = ? AND parent_chunk_id IS NOT NULL", document_id
        )
        parents = self.scalar(
            "SELECT COUNT(*) FROM chunks WHERE document_id = ? AND parent_chunk_id IS NULL", document_id
        )
        with sqlite3.connect(self.settings.app_db_path) as connection:
            connection.enable_load_extension(True)
            sqlite_vec.load(connection)
            vectors = connection.execute(
                "SELECT COUNT(*) FROM chunk_vectors WHERE chunk_id IN (SELECT id FROM chunks WHERE document_id = ?)",
                (document_id,),
            ).fetchone()[0]
            fts = connection.execute(
                "SELECT COUNT(*) FROM chunks_fts_docsize WHERE id IN (SELECT id FROM chunks WHERE document_id = ?)",
                (document_id,),
            ).fetchone()[0]
        return parents, children, vectors, fts


@pytest.fixture
async def routing(migrated_settings: Settings, tmp_path: Path) -> AsyncIterator[RoutingEnvironment]:
    engine = build_engine(migrated_settings.app_db_path)
    session_factory = build_session_factory(engine)
    async with session_factory() as session:
        user = User(email="alice@example.com")
        session.add(user)
        await session.commit()
    scratch = tmp_path / "files"
    scratch.mkdir()
    pool = ParserPool(1)
    try:
        yield RoutingEnvironment(migrated_settings, engine, session_factory, pool, user.id, scratch)
    finally:
        await asyncio.to_thread(pool.shutdown)
        await engine.dispose()


@pytest.mark.parametrize(
    ("filename", "writer", "detected_type", "store", "table_count"),
    [
        ("cities.csv", write_csv, "structured", "sql", 1),
        ("industries.csv", write_single_column_csv, "structured", "sql", 1),
        ("book.xlsx", write_two_sheet_xlsx, "structured", "sql", 2),
        ("otters.pdf", write_prose_pdf, "unstructured", "vector", 0),
        ("survey.pdf", write_table_and_prose_pdf, "hybrid", "both", 1),
    ],
)
async def test_confident_rules_route_without_any_llm_call(
    routing: RoutingEnvironment,
    filename: str,
    writer: FileWriter,
    detected_type: str,
    store: str,
    table_count: int,
) -> None:
    document_id = await routing.ingest(filename, writer)

    document = routing.document(document_id)
    assert document["status"] == "ready", document["error"]
    assert (document["detected_type"], document["store"]) == (detected_type, store)
    assert document["confidence"] >= routing.settings.router_confidence_threshold
    assert document["reason"]
    assert routing.gateway.calls == []
    assert len(routing.dataset_tables(document_id)) == table_count
    _parents, children, _vectors, _fts = routing.index_counts(document_id)
    assert (children > 0) == (store in ("vector", "both"))


async def test_messy_sheet_asks_the_router_model_once(routing: RoutingEnvironment) -> None:
    routing.gateway.replies.append(RouterVerdict(detected_type="unstructured", reason="Notes laid out as a sheet"))

    document_id = await routing.ingest("summary.xlsx", write_messy_xlsx)

    assert [call[0] for call in routing.gateway.calls] == ["RouterVerdict"]
    assert routing.gateway.calls[0][2] == "router"
    document = routing.document(document_id)
    assert (document["status"], document["detected_type"], document["store"]) == ("ready", "unstructured", "vector")
    assert document["reason"] == "Notes laid out as a sheet"
    contents = [row[0] for row in routing.query("SELECT content FROM chunks WHERE document_id = ?", document_id)]
    assert any("See notes" in content for content in contents)
    log = json.loads(routing.scalar("SELECT ingestion_log FROM documents WHERE id = ?", document_id))
    route_entry = next(entry for entry in log if entry["step"] == "route_document")
    assert route_entry["requests"] == 1
    assert route_entry["detail"]["decided_by"] == "llm"


async def test_router_failure_keeps_the_rules_guess(routing: RoutingEnvironment) -> None:
    routing.gateway.replies.append(AllModelsFailed([FailedAttempt("test/router-a:free", "HTTP 503")]))

    document_id = await routing.ingest("summary.xlsx", write_messy_xlsx)

    document = routing.document(document_id)
    assert (document["status"], document["detected_type"]) == ("ready", "unstructured")
    assert "router model was unavailable" in document["reason"]


async def test_hybrid_document_does_not_chunk_its_clean_table(routing: RoutingEnvironment) -> None:
    document_id = await routing.ingest("survey.pdf", write_table_and_prose_pdf)

    contents = " ".join(row[0] for row in routing.query("SELECT content FROM chunks WHERE document_id = ?", document_id))
    assert "otters share food" in contents
    assert "Mill pond" not in contents
    [table_name] = routing.dataset_tables(document_id)
    schema = json.loads(routing.scalar("SELECT schema_json FROM datasets WHERE table_name = ?", table_name))
    assert [column["name"] for column in schema["columns"]] == ["site", "otters", "year"]
    assert schema["sample_rows"][0] == ["North bank", 12, 2023]


async def test_children_carry_heading_path_and_page(routing: RoutingEnvironment) -> None:
    document_id = await routing.ingest("otters.pdf", write_prose_pdf)

    [(metadata, page)] = routing.query(
        "SELECT metadata, page FROM chunks WHERE document_id = ? AND parent_chunk_id IS NOT NULL LIMIT 1", document_id
    )
    assert json.loads(metadata)["heading_path"] == ["Otter Field Notes"]
    assert page == 1
    embedded = routing.embedder.calls[0][0]
    assert embedded.startswith("Otter Field Notes\n\n")


async def test_dataset_reader_selects_ds_tables_but_cannot_see_app_db(routing: RoutingEnvironment) -> None:
    document_id = await routing.ingest("cities.csv", write_csv)
    [table_name] = routing.dataset_tables(document_id)

    connection = open_dataset_reader(routing.settings.datasets_db_path)
    try:
        rows = connection.execute(f'SELECT city, population FROM "{table_name}" ORDER BY city').fetchall()
        assert rows == [("Berlin", 3600000), ("Madrid", 3300000), ("Paris", 2100000)]
        with pytest.raises(sqlite3.OperationalError):
            connection.execute("SELECT * FROM documents")
        with pytest.raises(sqlite3.OperationalError):
            connection.execute("ATTACH DATABASE ? AS app", (str(routing.settings.app_db_path),))
        with pytest.raises(sqlite3.OperationalError):
            connection.execute(f'DELETE FROM "{table_name}"')
    finally:
        connection.close()


async def test_reindex_rebuilds_the_index_with_matching_counts(routing: RoutingEnvironment) -> None:
    document_id = await routing.ingest("otters.pdf", write_prose_pdf)
    first = routing.index_counts(document_id)

    await routing.reindex(document_id)

    second = routing.index_counts(document_id)
    parents, children, vectors, fts = second
    assert second == first
    assert parents > 0
    assert children == vectors == fts > 0


async def test_override_to_unstructured_drops_sql_tables(routing: RoutingEnvironment) -> None:
    document_id = await routing.ingest("cities.csv", write_csv)
    [table_name] = routing.dataset_tables(document_id)

    await routing.reindex(document_id, "unstructured")

    document = routing.document(document_id)
    assert (document["detected_type"], document["store"], document["confidence"]) == ("unstructured", "vector", 1.0)
    assert routing.dataset_tables(document_id) == []
    with sqlite3.connect(routing.settings.datasets_db_path) as connection:
        names = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert table_name not in names
    _parents, children, vectors, fts = routing.index_counts(document_id)
    assert children == vectors == fts > 0


async def test_override_to_structured_without_tables_fails_once_with_a_readable_error(
    routing: RoutingEnvironment,
) -> None:
    document_id = await routing.ingest("otters.pdf", write_prose_pdf)

    await routing.reindex(document_id, "structured")

    document = routing.document(document_id)
    assert document["status"] == "failed"
    assert document["error"] == (
        "route_document: Marked as structured, but the document has no tables to load into SQL"
    )
    assert routing.scalar("SELECT attempts FROM jobs WHERE document_id = ? ORDER BY rowid DESC", document_id) == 1


async def test_column_descriptions_take_one_call_per_table(routing: RoutingEnvironment) -> None:
    routing.settings.describe_columns = True
    routing.gateway.replies.append(
        ColumnDescriptions(
            columns=[
                ColumnDescription(name="city", description="City name"),
                ColumnDescription(name="population", description="Number of residents"),
            ]
        )
    )

    document_id = await routing.ingest("cities.csv", write_csv)

    assert [call[0] for call in routing.gateway.calls] == ["ColumnDescriptions"]
    schema = json.loads(routing.scalar("SELECT schema_json FROM datasets WHERE document_id = ?", document_id))
    assert [column["description"] for column in schema["columns"]] == ["City name", "Number of residents"]


def long_vector(text: str) -> list[float]:
    seed = sum(ord(character) for character in text) or 1
    return [float((seed * (position + 3)) % 17 + 1) for position in range(1024)]


async def test_reindex_reuses_cached_embeddings_without_http_requests(routing: RoutingEnvironment) -> None:
    http_client = httpx.AsyncClient(base_url=f"{OPENROUTER_BASE_URL}/")
    llm = build_llm_services(routing.settings, routing.engine, routing.session_factory, http_client=http_client)
    services = IngestionServices(routing.session_factory, routing.gateway, llm.embeddings)
    try:
        with respx.mock:
            route = respx.post(EMBEDDINGS_URL).mock(
                side_effect=lambda request: embedding_reply(
                    [long_vector(text) for text in request_body(request)["input"]]
                )
            )
            document_id = await routing.ingest("otters.pdf", write_prose_pdf, services)
            requests_after_first = route.call_count
            quota_after_first = (await llm.quota.status()).used

            await routing.reindex(document_id, services=services)

        assert routing.document(document_id)["status"] == "ready"
        assert requests_after_first == 1
        assert route.call_count == 1
        assert (await llm.quota.status()).used == quota_after_first
        _parents, children, vectors, fts = routing.index_counts(document_id)
        assert children == vectors == fts > 0
    finally:
        await llm.close()


async def test_rejected_embedding_input_fails_once_without_retrying(routing: RoutingEnvironment) -> None:
    rejection = FailedAttempt(
        "test/embedding-model:free", "HTTP 422: input rejected by content safety screening", input_rejected=True
    )
    routing.embedder.error = AllModelsFailed([rejection])

    document_id = await routing.ingest("otters.pdf", write_prose_pdf)

    document = routing.document(document_id)
    assert document["status"] == "failed"
    assert document["error"].startswith("store_chunks: The embedding model refused this document's text")
    assert "content safety screening" in document["error"]
    assert routing.scalar("SELECT attempts FROM jobs WHERE document_id = ?", document_id) == 1
