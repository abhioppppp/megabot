import json
import sqlite3
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.security import create_access_token
from app.db.session import build_engine, build_session_factory
from app.main import create_app
from app.models import User
from tests.ingestion_files import write_docx, write_text_pdf

UploadFileTuple = tuple[str, bytes, str]


@dataclass
class DocumentsHarness:
    client: TestClient
    settings: Settings
    alice_id: str
    alice: dict[str, str]
    bob: dict[str, str]


async def insert_user(settings: Settings, email: str) -> str:
    engine = build_engine(settings.app_db_path)
    try:
        async with build_session_factory(engine)() as session:
            user = User(email=email)
            session.add(user)
            await session.commit()
            return user.id
    finally:
        await engine.dispose()


@pytest.fixture
async def harness(migrated_settings: Settings) -> AsyncIterator[DocumentsHarness]:
    alice_id = await insert_user(migrated_settings, "alice@example.com")
    bob_id = await insert_user(migrated_settings, "bob@example.com")
    with TestClient(create_app(migrated_settings)) as client:
        yield DocumentsHarness(
            client=client,
            settings=migrated_settings,
            alice_id=alice_id,
            alice={"Authorization": f"Bearer {create_access_token(alice_id, migrated_settings)}"},
            bob={"Authorization": f"Bearer {create_access_token(bob_id, migrated_settings)}"},
        )


def text_file(name: str, content: str) -> UploadFileTuple:
    return (name, content.encode("utf-8"), "text/plain")


def upload(harness: DocumentsHarness, headers: dict[str, str], *files: UploadFileTuple) -> list[dict[str, Any]]:
    response = harness.client.post(
        "/documents", files=[("files", file) for file in files], headers=headers
    )
    assert response.status_code == 200, response.text
    return list(response.json()["results"])


def query(settings: Settings, sql: str, *parameters: object) -> list[tuple[Any, ...]]:
    with sqlite3.connect(settings.app_db_path) as connection:
        return connection.execute(sql, parameters).fetchall()


def jobs_for(settings: Settings, document_id: str) -> list[tuple[Any, ...]]:
    return query(settings, "SELECT status FROM jobs WHERE document_id = ? ORDER BY created_at", document_id)


def test_upload_stores_file_and_queues_one_job(harness: DocumentsHarness) -> None:
    [result] = upload(harness, harness.alice, text_file("notes.txt", "hello world"))

    assert (result["outcome"], result["duplicate"]) == ("created", False)
    document = result["document"]
    assert (document["status"], document["version"]) == ("queued", 1)
    assert (document["detected_type"], document["store"]) == ("unknown", "none")
    stored = harness.settings.uploads_dir / harness.alice_id / document["id"] / "original.txt"
    assert stored.read_text(encoding="utf-8") == "hello world"
    assert jobs_for(harness.settings, document["id"]) == [("queued",)]
    assert not any((harness.settings.uploads_dir / harness.alice_id / ".incoming").iterdir())


def test_same_content_is_a_duplicate_without_a_new_job(harness: DocumentsHarness) -> None:
    [first] = upload(harness, harness.alice, text_file("notes.txt", "same bytes"))

    [second] = upload(harness, harness.alice, text_file("renamed.txt", "same bytes"))

    assert (second["outcome"], second["duplicate"]) == ("duplicate", True)
    assert second["document"]["id"] == first["document"]["id"]
    assert query(harness.settings, "SELECT COUNT(*) FROM documents") == [(1,)]
    assert query(harness.settings, "SELECT COUNT(*) FROM jobs") == [(1,)]


def test_same_content_for_another_user_is_not_a_duplicate(harness: DocumentsHarness) -> None:
    upload(harness, harness.alice, text_file("notes.txt", "shared bytes"))

    [bobs] = upload(harness, harness.bob, text_file("notes.txt", "shared bytes"))

    assert bobs["outcome"] == "created"
    assert bobs["document"]["version"] == 1


def test_same_filename_with_new_content_creates_next_version(harness: DocumentsHarness) -> None:
    [first] = upload(harness, harness.alice, text_file("plan.md", "# Plan v1"))

    [second] = upload(harness, harness.alice, text_file("plan.md", "# Plan v2"))
    [third] = upload(harness, harness.alice, text_file("plan.md", "# Plan v3"))

    assert second["document"]["version"] == 2
    assert second["document"]["previous_version_id"] == first["document"]["id"]
    assert third["document"]["version"] == 3
    assert third["document"]["previous_version_id"] == second["document"]["id"]
    assert query(harness.settings, "SELECT COUNT(*) FROM jobs") == [(3,)]


def test_unsupported_extension_is_rejected(harness: DocumentsHarness) -> None:
    [result] = upload(harness, harness.alice, ("tool.exe", b"MZ\x90\x00", "application/octet-stream"))

    assert result["outcome"] == "rejected"
    assert ".exe" in result["error"]
    assert query(harness.settings, "SELECT COUNT(*) FROM documents") == [(0,)]


def test_file_over_the_size_limit_is_rejected(harness: DocumentsHarness) -> None:
    harness.settings.max_upload_bytes = 1024

    [result] = upload(harness, harness.alice, text_file("big.txt", "x" * 2048))

    assert result["outcome"] == "rejected"
    assert "limit" in result["error"]
    assert query(harness.settings, "SELECT COUNT(*) FROM documents") == [(0,)]
    assert not any((harness.settings.uploads_dir / harness.alice_id / ".incoming").iterdir())


def test_content_that_does_not_match_the_extension_is_rejected(harness: DocumentsHarness, tmp_path: Path) -> None:
    pdf_bytes = write_text_pdf(tmp_path / "real.pdf").read_bytes()

    [pdf_named_docx, text_named_pdf] = upload(
        harness,
        harness.alice,
        ("report.docx", pdf_bytes, "application/octet-stream"),
        text_file("fake.pdf", "just some text"),
    )

    assert pdf_named_docx["outcome"] == "rejected"
    assert "application/pdf" in pdf_named_docx["error"]
    assert text_named_pdf["outcome"] == "rejected"
    assert query(harness.settings, "SELECT COUNT(*) FROM documents") == [(0,)]


def test_real_office_and_pdf_files_are_accepted(harness: DocumentsHarness, tmp_path: Path) -> None:
    docx_bytes = write_docx(tmp_path / "guide.docx").read_bytes()
    pdf_bytes = write_text_pdf(tmp_path / "report.pdf").read_bytes()

    results = upload(
        harness,
        harness.alice,
        ("guide.docx", docx_bytes, "application/octet-stream"),
        ("report.pdf", pdf_bytes, "application/pdf"),
    )

    assert [result["outcome"] for result in results] == ["created", "created"]


def test_mixed_batch_reports_each_file(harness: DocumentsHarness) -> None:
    results = upload(
        harness,
        harness.alice,
        text_file("a.txt", "alpha"),
        text_file("b.png", "not allowed"),
        text_file("c.txt", "alpha"),
        text_file("empty.txt", ""),
    )

    assert [result["outcome"] for result in results] == ["created", "rejected", "duplicate", "rejected"]
    assert results[3]["error"] == "The file is empty"


def test_documents_are_listed_newest_first_and_scoped_to_the_owner(harness: DocumentsHarness) -> None:
    [first] = upload(harness, harness.alice, text_file("one.txt", "1"))
    [second] = upload(harness, harness.alice, text_file("two.txt", "2"))
    document_id = first["document"]["id"]

    alice_list = harness.client.get("/documents", headers=harness.alice).json()["documents"]
    bob_list = harness.client.get("/documents", headers=harness.bob).json()["documents"]

    assert [document["id"] for document in alice_list] == [second["document"]["id"], document_id]
    assert bob_list == []
    assert harness.client.get(f"/documents/{document_id}", headers=harness.alice).status_code == 200
    assert harness.client.get(f"/documents/{document_id}", headers=harness.bob).status_code == 404
    assert harness.client.delete(f"/documents/{document_id}", headers=harness.bob).status_code == 404
    assert harness.client.post(f"/documents/{document_id}/reindex", json={}, headers=harness.bob).status_code == 404


def test_delete_removes_rows_and_files(harness: DocumentsHarness) -> None:
    [result] = upload(harness, harness.alice, text_file("notes.txt", "to delete"))
    document_id = result["document"]["id"]
    document_dir = harness.settings.uploads_dir / harness.alice_id / document_id

    response = harness.client.delete(f"/documents/{document_id}", headers=harness.alice)

    assert response.status_code == 204
    assert not document_dir.exists()
    assert query(harness.settings, "SELECT COUNT(*) FROM documents") == [(0,)]
    assert query(harness.settings, "SELECT COUNT(*) FROM jobs") == [(0,)]


def test_delete_is_refused_while_a_job_is_running(harness: DocumentsHarness) -> None:
    [result] = upload(harness, harness.alice, text_file("notes.txt", "busy"))
    document_id = result["document"]["id"]
    query(harness.settings, "UPDATE jobs SET status = 'running' WHERE document_id = ?", document_id)

    response = harness.client.delete(f"/documents/{document_id}", headers=harness.alice)

    assert response.status_code == 409


def test_reindex_creates_a_new_job_only_when_none_is_active(harness: DocumentsHarness) -> None:
    [result] = upload(harness, harness.alice, text_file("notes.txt", "reindex me"))
    document_id = result["document"]["id"]

    refused = harness.client.post(f"/documents/{document_id}/reindex", json={}, headers=harness.alice)
    query(harness.settings, "UPDATE jobs SET status = 'done' WHERE document_id = ?", document_id)
    query(harness.settings, "UPDATE documents SET status = 'ready' WHERE id = ?", document_id)
    accepted = harness.client.post(f"/documents/{document_id}/reindex", json={}, headers=harness.alice)

    assert refused.status_code == 409
    assert accepted.status_code == 202
    assert accepted.json()["status"] == "queued"
    assert jobs_for(harness.settings, document_id) == [("done",), ("queued",)]


def test_too_many_files_in_one_request_is_rejected(harness: DocumentsHarness) -> None:
    harness.settings.max_files_per_upload = 2
    files = [("files", text_file(f"{index}.txt", str(index))) for index in range(3)]

    response = harness.client.post("/documents", files=files, headers=harness.alice)

    assert response.status_code == 422


def test_upload_requires_authentication(harness: DocumentsHarness) -> None:
    response = harness.client.post("/documents", files=[("files", text_file("a.txt", "a"))])

    assert response.status_code == 401


def finish_jobs(harness: DocumentsHarness, document_id: str) -> None:
    query(harness.settings, "UPDATE jobs SET status = 'done' WHERE document_id = ?", document_id)
    query(harness.settings, "UPDATE documents SET status = 'ready' WHERE id = ?", document_id)


def seed_index(harness: DocumentsHarness, document_id: str) -> str:
    table_name = f"ds_{document_id.replace('-', '')[:12]}_1"
    schema = {
        "table_name": table_name,
        "source_table": "sheet_1",
        "sheet": "Sales",
        "row_count": 2,
        "columns": [{"name": "product", "source_name": "Product", "type": "TEXT", "description": None}],
        "sample_rows": [["A"], ["B"]],
    }
    query(
        harness.settings,
        "INSERT INTO datasets (id, document_id, user_id, table_name, schema_json, row_count) VALUES (?, ?, ?, ?, ?, 2)",
        "dataset-1",
        document_id,
        harness.alice_id,
        table_name,
        json.dumps(schema),
    )
    with sqlite3.connect(harness.settings.datasets_db_path) as connection:
        connection.execute(f'CREATE TABLE "{table_name}" (product TEXT)')
    log = [
        {"attempt": 1, "step": "route_document", "status": "ok", "requests": 1, "detail": {"decided_by": "llm"}},
        {"attempt": 1, "step": "store_chunks", "status": "ok", "requests": 2, "detail": {"children": 3}},
    ]
    query(
        harness.settings,
        "UPDATE documents SET ingestion_log = ?, router_reason = 'Two clean sheets', router_confidence = 0.95 "
        "WHERE id = ?",
        json.dumps(log),
        document_id,
    )
    query(harness.settings, "UPDATE jobs SET log = ? WHERE document_id = ?", json.dumps(log), document_id)
    return table_name


def test_details_show_routing_tables_log_and_requests(harness: DocumentsHarness) -> None:
    [result] = upload(harness, harness.alice, text_file("notes.txt", "details please"))
    document_id = result["document"]["id"]
    seed_index(harness, document_id)

    response = harness.client.get(f"/documents/{document_id}/details", headers=harness.alice)

    assert response.status_code == 200
    details = response.json()
    assert details["router_reason"] == "Two clean sheets"
    assert details["document"]["router_confidence"] == 0.95
    assert [entry["step"] for entry in details["ingestion_log"]] == ["route_document", "store_chunks"]
    assert details["requests_spent"] == 3
    assert details["tables"][0]["sheet"] == "Sales"
    assert details["tables"][0]["sample_rows"] == [["A"], ["B"]]
    assert details["chunk_count"] == 0
    assert harness.client.get(f"/documents/{document_id}/details", headers=harness.bob).status_code == 404


def test_reindex_sets_and_clears_the_route_override(harness: DocumentsHarness) -> None:
    [result] = upload(harness, harness.alice, text_file("notes.txt", "override me"))
    document_id = result["document"]["id"]
    finish_jobs(harness, document_id)

    forced = harness.client.post(
        f"/documents/{document_id}/reindex", json={"route_override": "structured"}, headers=harness.alice
    )
    finish_jobs(harness, document_id)
    kept = harness.client.post(f"/documents/{document_id}/reindex", json={}, headers=harness.alice)
    finish_jobs(harness, document_id)
    cleared = harness.client.post(
        f"/documents/{document_id}/reindex", json={"route_override": "auto"}, headers=harness.alice
    )
    invalid = harness.client.post(
        f"/documents/{document_id}/reindex", json={"route_override": "sql"}, headers=harness.alice
    )

    assert forced.json()["route_override"] == "structured"
    assert kept.json()["route_override"] == "structured"
    assert cleared.json()["route_override"] is None
    assert invalid.status_code == 422


def test_delete_drops_the_documents_sql_tables(harness: DocumentsHarness) -> None:
    [result] = upload(harness, harness.alice, text_file("notes.txt", "drop my tables"))
    document_id = result["document"]["id"]
    finish_jobs(harness, document_id)
    table_name = seed_index(harness, document_id)

    assert harness.client.delete(f"/documents/{document_id}", headers=harness.alice).status_code == 204

    with sqlite3.connect(harness.settings.datasets_db_path) as connection:
        names = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert table_name not in names
    assert query(harness.settings, "SELECT COUNT(*) FROM datasets") == [(0,)]
