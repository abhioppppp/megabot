import asyncio
import sqlite3
from pathlib import Path

import pytest

from app.db.datasets import (
    initialize_datasets_database,
    open_dataset_reader,
    open_dataset_writer,
)
from app.services.sql_executor import (
    SqlExecutionError,
    SqlExecutionRequest,
    execute_readonly,
    run_readonly_query,
)

ALICE_TABLES = frozenset({"ds_alice_sales", "ds_alice_numbers"})


@pytest.fixture
def datasets_path(tmp_path: Path) -> Path:
    path = tmp_path / "datasets.db"
    initialize_datasets_database(path)
    connection = open_dataset_writer(path)
    connection.execute("CREATE TABLE ds_alice_sales (region TEXT, revenue REAL)")
    connection.executemany(
        "INSERT INTO ds_alice_sales VALUES (?, ?)", [("North", 120.0), ("South", 80.5), ("North", 30.0)]
    )
    connection.execute("CREATE TABLE ds_alice_numbers (n INTEGER)")
    connection.executemany("INSERT INTO ds_alice_numbers VALUES (?)", [(value,) for value in range(3000)])
    connection.execute("CREATE TABLE ds_bob_salaries (name TEXT, salary REAL)")
    connection.execute("INSERT INTO ds_bob_salaries VALUES ('Bob', 99000)")
    connection.commit()
    connection.close()
    return path


def request_for(path: Path, sql: str, max_rows: int = 100, timeout_seconds: float = 5.0) -> SqlExecutionRequest:
    return SqlExecutionRequest(
        database_path=path, sql=sql, allowed_tables=ALICE_TABLES, max_rows=max_rows, timeout_seconds=timeout_seconds
    )


def failure(path: Path, sql: str) -> str:
    with pytest.raises(SqlExecutionError) as raised:
        execute_readonly(request_for(path, sql))
    return str(raised.value)


def table_rows(path: Path, table: str) -> list[tuple[object, ...]]:
    connection = sqlite3.connect(path)
    try:
        return connection.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall()
    finally:
        connection.close()


def test_allowed_query_returns_columns_rows_and_timing(datasets_path: Path) -> None:
    result = execute_readonly(
        request_for(
            datasets_path,
            "SELECT region, SUM(revenue) AS total FROM ds_alice_sales GROUP BY region ORDER BY total DESC",
        )
    )

    assert result.columns == ["region", "total"]
    assert result.rows == [["North", 150.0], ["South", 80.5]]
    assert (result.row_count, result.truncated) == (2, False)
    assert result.elapsed_ms >= 0


@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO ds_alice_sales VALUES ('West', 1)",
        "UPDATE ds_alice_sales SET revenue = 0",
        "DELETE FROM ds_alice_sales",
        "DROP TABLE ds_alice_sales",
        "CREATE TABLE ds_alice_new (x INTEGER)",
        "ALTER TABLE ds_alice_sales ADD COLUMN x INTEGER",
        "INSERT INTO ds_bob_salaries VALUES ('Eve', 1)",
    ],
)
def test_writes_fail_without_the_validator(datasets_path: Path, sql: str) -> None:
    failure(datasets_path, sql)

    assert len(table_rows(datasets_path, "ds_alice_sales")) == 3
    assert table_rows(datasets_path, "ds_bob_salaries") == [("Bob", 99000.0)]


def test_attaching_a_file_fails_and_creates_nothing(datasets_path: Path, tmp_path: Path) -> None:
    target = tmp_path / "stolen.db"

    failure(datasets_path, f"ATTACH DATABASE '{target.as_posix()}' AS stolen")

    assert not target.exists()


def test_another_users_table_cannot_be_read(datasets_path: Path) -> None:
    assert "ds_bob_salaries" in failure(datasets_path, "SELECT * FROM ds_bob_salaries")
    failure(datasets_path, "SELECT region FROM ds_alice_sales UNION SELECT name FROM ds_bob_salaries")
    failure(datasets_path, "WITH b AS (SELECT * FROM ds_bob_salaries) SELECT * FROM b")
    failure(datasets_path, "SELECT (SELECT salary FROM ds_bob_salaries) FROM ds_alice_sales")


def test_extensions_system_tables_and_pragmas_are_denied(datasets_path: Path) -> None:
    assert "load_extension" in failure(datasets_path, "SELECT load_extension('C:/evil.dll')")
    failure(datasets_path, "SELECT name FROM sqlite_master")
    failure(datasets_path, "PRAGMA writable_schema = 1")
    failure(datasets_path, "PRAGMA query_only = OFF")
    failure(datasets_path, "SELECT * FROM pragma_table_info('ds_bob_salaries')")


def test_read_only_connection_alone_refuses_writes(datasets_path: Path) -> None:
    connection = open_dataset_reader(datasets_path)
    try:
        with pytest.raises(sqlite3.Error):
            connection.execute("DELETE FROM ds_alice_sales")
        with pytest.raises(sqlite3.Error):
            connection.execute("ATTACH DATABASE ':memory:' AS extra")
    finally:
        connection.close()
    assert len(table_rows(datasets_path, "ds_alice_sales")) == 3


def test_heavy_query_is_interrupted(datasets_path: Path) -> None:
    heavy = (
        "SELECT COUNT(*) FROM ds_alice_numbers AS a, ds_alice_numbers AS b, ds_alice_numbers AS c "
        "WHERE a.n + b.n + c.n = -1"
    )

    with pytest.raises(SqlExecutionError) as raised:
        execute_readonly(request_for(datasets_path, heavy, timeout_seconds=0.3))

    assert "longer than 0.3 seconds" in str(raised.value)


def test_row_cap_holds_without_a_limit_clause(datasets_path: Path) -> None:
    result = execute_readonly(request_for(datasets_path, "SELECT n FROM ds_alice_numbers", max_rows=25))

    assert result.row_count == 25
    assert result.truncated is True
    assert result.rows[-1] == [24]


async def test_queries_run_off_the_event_loop(datasets_path: Path) -> None:
    ticks = 0

    async def count_ticks() -> None:
        nonlocal ticks
        while True:
            ticks += 1
            await asyncio.sleep(0.01)

    ticker = asyncio.create_task(count_ticks())
    heavy = "SELECT COUNT(*) FROM ds_alice_numbers AS a, ds_alice_numbers AS b WHERE a.n * b.n = -1"
    try:
        with pytest.raises(SqlExecutionError):
            await run_readonly_query(request_for(datasets_path, heavy, timeout_seconds=0.3))
    finally:
        ticker.cancel()

    assert ticks >= 5
