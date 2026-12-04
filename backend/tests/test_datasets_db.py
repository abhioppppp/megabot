import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from app.db.datasets import (
    initialize_datasets_database,
    open_dataset_reader,
    open_dataset_writer,
)

FORBIDDEN_STATEMENTS: tuple[str, ...] = (
    "CREATE TABLE ds_new (id INTEGER)",
    "INSERT INTO ds_sales (region, amount) VALUES ('south', 5)",
    "UPDATE ds_sales SET amount = 0",
    "DELETE FROM ds_sales",
    "DROP TABLE ds_sales",
)


@pytest.fixture
def datasets_path(tmp_path: Path) -> Path:
    path = tmp_path / "data" / "datasets.db"
    initialize_datasets_database(path)
    writer = open_dataset_writer(path)
    with writer:
        writer.execute("CREATE TABLE ds_sales (region TEXT, amount INTEGER)")
        writer.execute("INSERT INTO ds_sales VALUES ('north', 10)")
    writer.close()
    return path


@pytest.fixture
def reader(datasets_path: Path) -> Iterator[sqlite3.Connection]:
    connection = open_dataset_reader(datasets_path)
    yield connection
    connection.close()


def test_writer_uses_wal_mode(datasets_path: Path) -> None:
    writer = open_dataset_writer(datasets_path)
    try:
        assert writer.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    finally:
        writer.close()


def test_reader_can_select(reader: sqlite3.Connection) -> None:
    assert reader.execute("SELECT region, amount FROM ds_sales").fetchall() == [("north", 10)]


@pytest.mark.parametrize("statement", FORBIDDEN_STATEMENTS)
def test_reader_cannot_change_anything(reader: sqlite3.Connection, statement: str) -> None:
    with pytest.raises(sqlite3.OperationalError):
        reader.execute(statement)


def test_reader_cannot_attach_another_file(reader: sqlite3.Connection, tmp_path: Path) -> None:
    other_path = tmp_path / "data" / "app.db"
    sqlite3.connect(other_path).close()

    with pytest.raises(sqlite3.OperationalError):
        reader.execute("ATTACH DATABASE ? AS other", (str(other_path),))


def test_reader_cannot_see_app_database_tables(
    reader: sqlite3.Connection, tmp_path: Path
) -> None:
    app_db = sqlite3.connect(tmp_path / "data" / "app.db")
    with app_db:
        app_db.execute("CREATE TABLE users (id TEXT)")
    app_db.close()

    visible_tables = {
        row[0] for row in reader.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }

    assert visible_tables == {"ds_sales"}
    with pytest.raises(sqlite3.OperationalError):
        reader.execute("SELECT * FROM users")


def test_reader_cannot_turn_query_only_off_and_write(reader: sqlite3.Connection) -> None:
    reader.execute("PRAGMA query_only=OFF")

    with pytest.raises(sqlite3.OperationalError):
        reader.execute("INSERT INTO ds_sales VALUES ('east', 1)")
