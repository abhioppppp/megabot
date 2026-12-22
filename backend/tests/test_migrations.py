import sqlite3
import struct
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
import sqlite_vec

from app.core.config import Settings
from app.db.migrations import downgrade_database, upgrade_database

EXPECTED_TABLES: frozenset[str] = frozenset(
    {
        "users",
        "documents",
        "jobs",
        "chunks",
        "chunk_vectors",
        "chunks_fts",
        "embedding_cache",
        "embedding_indexes",
        "datasets",
        "threads",
        "messages",
        "trace_events",
        "quota_usage",
        "entities",
        "chunk_entities",
    }
)

EXPECTED_TRIGGERS: frozenset[str] = frozenset(
    {
        "chunks_fts_after_insert",
        "chunks_fts_after_update",
        "chunks_fts_after_delete",
        "chunk_vectors_after_chunk_delete",
    }
)


@contextmanager
def open_app_database(settings: Settings) -> Iterator[sqlite3.Connection]:
    connection = sqlite3.connect(settings.app_db_path)
    connection.enable_load_extension(True)
    sqlite_vec.load(connection)
    connection.enable_load_extension(False)
    connection.execute("PRAGMA foreign_keys=ON")
    try:
        yield connection
    finally:
        connection.close()


def object_names(connection: sqlite3.Connection, object_type: str) -> set[str]:
    rows = connection.execute("SELECT name FROM sqlite_master WHERE type = ?", (object_type,))
    return {row[0] for row in rows}


def insert_user_and_document(connection: sqlite3.Connection) -> None:
    connection.execute(
        "INSERT INTO users (id, email, created_at) VALUES ('u1', 'a@example.com', '2026-01-01')"
    )
    connection.execute(
        "INSERT INTO documents (id, user_id, filename, mime_type, size_bytes, content_hash, "
        "version, detected_type, store, status, created_at) VALUES "
        "('d1', 'u1', 'notes.txt', 'text/plain', 10, 'hash', 1, 'unknown', 'none', 'uploaded', "
        "'2026-01-01')"
    )


def insert_chunk(connection: sqlite3.Connection, content: str, parent_id: int | None = None) -> int:
    if parent_id is None:
        parent_id = insert_parent_chunk(connection, f"parent of {content}")
    cursor = connection.execute(
        "INSERT INTO chunks (document_id, user_id, parent_chunk_id, ordinal, content, content_hash, metadata) "
        "VALUES ('d1', 'u1', ?, 0, ?, 'hash', '{}')",
        (parent_id, content),
    )
    assert cursor.lastrowid is not None
    return cursor.lastrowid


def insert_parent_chunk(connection: sqlite3.Connection, content: str) -> int:
    cursor = connection.execute(
        "INSERT INTO chunks (document_id, user_id, ordinal, content, content_hash, metadata) "
        "VALUES ('d1', 'u1', 0, ?, 'hash', '{}')",
        (content,),
    )
    assert cursor.lastrowid is not None
    return cursor.lastrowid


def fts_matches(connection: sqlite3.Connection, term: str) -> list[int]:
    rows = connection.execute("SELECT rowid FROM chunks_fts WHERE chunks_fts MATCH ?", (term,))
    return [row[0] for row in rows]


def test_upgrade_creates_all_tables_and_triggers(settings: Settings) -> None:
    upgrade_database(settings)

    with open_app_database(settings) as connection:
        assert EXPECTED_TABLES <= object_names(connection, "table")
        assert EXPECTED_TRIGGERS <= object_names(connection, "trigger")
        vector_definition = connection.execute(
            "SELECT sql FROM sqlite_master WHERE name = 'chunk_vectors'"
        ).fetchone()[0]
        assert "float[1024]" in vector_definition
        assert "distance_metric=cosine" in vector_definition
        assert "user_id TEXT PARTITION KEY" in vector_definition


def test_downgrade_removes_everything(settings: Settings) -> None:
    upgrade_database(settings)

    downgrade_database(settings)

    with open_app_database(settings) as connection:
        remaining_tables = object_names(connection, "table")
        assert not (EXPECTED_TABLES & remaining_tables)
        assert not any(name.startswith(("chunks_fts", "chunk_vectors")) for name in remaining_tables)
        assert not object_names(connection, "trigger")


def test_fts_index_follows_chunk_changes(settings: Settings) -> None:
    upgrade_database(settings)

    with open_app_database(settings) as connection:
        insert_user_and_document(connection)
        chunk_id = insert_chunk(connection, "the quick brown fox")
        assert fts_matches(connection, "fox") == [chunk_id]

        connection.execute("UPDATE chunks SET content = 'a lazy dog' WHERE id = ?", (chunk_id,))
        assert fts_matches(connection, "fox") == []
        assert fts_matches(connection, "dog") == [chunk_id]

        connection.execute("DELETE FROM chunks WHERE id = ?", (chunk_id,))
        assert fts_matches(connection, "dog") == []


def test_parent_chunks_are_not_in_the_text_index(settings: Settings) -> None:
    upgrade_database(settings)

    with open_app_database(settings) as connection:
        insert_user_and_document(connection)
        parent_id = insert_parent_chunk(connection, "a wide parent passage about otters")
        child_id = insert_chunk(connection, "otters hold hands", parent_id)

        assert fts_matches(connection, "otters") == [child_id]
        connection.execute("DELETE FROM chunks WHERE id = ?", (parent_id,))
        assert fts_matches(connection, "otters") == []
        assert connection.execute("SELECT COUNT(*) FROM chunks").fetchone()[0] == 0


def test_deleting_a_document_removes_its_chunks_text_index_and_vectors(settings: Settings) -> None:
    upgrade_database(settings)

    with open_app_database(settings) as connection:
        insert_user_and_document(connection)
        chunk_id = insert_chunk(connection, "vectors follow chunks")
        embedding = struct.pack(f"{settings.embedding_dim}f", *([0.5] * settings.embedding_dim))
        connection.execute(
            "INSERT INTO chunk_vectors (chunk_id, user_id, document_id, embedding) VALUES (?, 'u1', 'd1', ?)",
            (chunk_id, embedding),
        )

        connection.execute("DELETE FROM documents WHERE id = 'd1'")

        assert connection.execute("SELECT COUNT(*) FROM chunks").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM chunk_vectors").fetchone()[0] == 0
        assert fts_matches(connection, "vectors") == []


def test_enum_columns_reject_unknown_values(settings: Settings) -> None:
    upgrade_database(settings)

    with open_app_database(settings) as connection:
        insert_user_and_document(connection)
        try:
            connection.execute("UPDATE documents SET status = 'exploded' WHERE id = 'd1'")
        except sqlite3.IntegrityError:
            return
        raise AssertionError("CHECK constraint did not reject an unknown status")


def test_partition_migration_keeps_existing_vectors(settings: Settings) -> None:
    upgrade_database(settings, "0003")
    embedding = struct.pack(f"{settings.embedding_dim}f", *([0.25] * settings.embedding_dim))
    with open_app_database(settings) as connection:
        insert_user_and_document(connection)
        chunk_id = insert_chunk(connection, "kept across the migration")
        connection.execute("INSERT INTO chunk_vectors (chunk_id, embedding) VALUES (?, ?)", (chunk_id, embedding))
        connection.commit()

    upgrade_database(settings)

    with open_app_database(settings) as connection:
        rows = connection.execute("SELECT chunk_id, user_id, document_id, embedding FROM chunk_vectors").fetchall()
    assert rows == [(chunk_id, "u1", "d1", embedding)]


def test_entity_links_follow_chunk_deletes_and_jobs_default_to_ingest(settings: Settings) -> None:
    upgrade_database(settings)

    with open_app_database(settings) as connection:
        insert_user_and_document(connection)
        parent_id = insert_parent_chunk(connection, "Ravi leads Project Atlas.")
        connection.execute(
            "INSERT INTO entities (user_id, name, normalized_name, type) VALUES ('u1', 'Ravi', 'ravi', 'person')"
        )
        connection.execute("INSERT INTO chunk_entities (user_id, chunk_id, entity_id) VALUES ('u1', ?, 1)", (parent_id,))
        connection.execute("INSERT INTO jobs (id, document_id, status, attempts, created_at, updated_at) "
                           "VALUES ('j1', 'd1', 'queued', 0, '2026-01-01', '2026-01-01')")

        connection.execute("DELETE FROM chunks WHERE id = ?", (parent_id,))

        assert connection.execute("SELECT count(*) FROM chunk_entities").fetchone()[0] == 0
        assert connection.execute("SELECT kind FROM jobs").fetchone()[0] == "ingest"
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("UPDATE jobs SET kind = 'other'")
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "INSERT INTO entities (user_id, name, normalized_name, type) VALUES ('u1', 'Ravi', 'ravi', 'person')"
            )


def test_entity_graph_migration_keeps_existing_documents_chunks_and_jobs(settings: Settings) -> None:
    upgrade_database(settings)
    downgrade_database(settings, "0008")
    with open_app_database(settings) as connection:
        insert_user_and_document(connection)
        child_id = insert_chunk(connection, "kept text")
        connection.execute("INSERT INTO jobs (id, document_id, status, attempts, created_at, updated_at) "
                           "VALUES ('j1', 'd1', 'done', 1, '2026-01-01', '2026-01-01')")
        connection.commit()

    upgrade_database(settings)

    with open_app_database(settings) as connection:
        assert connection.execute("SELECT count(*) FROM documents").fetchone()[0] == 1
        assert connection.execute("SELECT count(*) FROM chunks").fetchone()[0] == 2
        assert fts_matches(connection, "kept") == [child_id]
        assert connection.execute("SELECT kind, status FROM jobs").fetchone() == ("ingest", "done")
        assert connection.execute("SELECT entities_version FROM documents").fetchone()[0] is None



def fts_definition(connection: sqlite3.Connection) -> str:
    return str(connection.execute("SELECT sql FROM sqlite_master WHERE name = 'chunks_fts'").fetchone()[0])


def test_porter_migration_rebuilds_the_keyword_index_from_child_chunks(settings: Settings) -> None:
    upgrade_database(settings, "0009")
    with open_app_database(settings) as connection:
        insert_user_and_document(connection)
        parent_id = insert_parent_chunk(connection, "parent text about supplies")
        child_id = insert_chunk(connection, "Nimbus supplied the sensors", parent_id)
        connection.commit()
        assert fts_matches(connection, "supplies") == []

    upgrade_database(settings)

    with open_app_database(settings) as connection:
        assert "porter unicode61" in fts_definition(connection)
        assert fts_matches(connection, "supplies") == [child_id]
        assert fts_matches(connection, "parent") == []
        connection.execute("UPDATE chunks SET content = 'Nimbus delivered sensors' WHERE id = ?", (child_id,))
        assert fts_matches(connection, "supplies") == []
        assert fts_matches(connection, "delivering") == [child_id]
        connection.commit()

    downgrade_database(settings, "0009")

    with open_app_database(settings) as connection:
        assert "porter" not in fts_definition(connection)
        assert fts_matches(connection, "delivering") == []
        assert fts_matches(connection, "delivered") == [child_id]
        assert fts_matches(connection, "parent") == []
