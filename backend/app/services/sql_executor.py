import asyncio
import math
import sqlite3
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from app.db.datasets import open_dataset_reader
from app.services.sql_validator import SAFE_FUNCTIONS

MAIN_DATABASE = "main"
INTERRUPTED_MESSAGE = "interrupted"

ACTION_NAMES: dict[int, str] = {
    getattr(sqlite3, f"SQLITE_{name}"): name.replace("_", " ").lower()
    for name in (
        "INSERT", "UPDATE", "DELETE", "CREATE_TABLE", "CREATE_INDEX", "CREATE_VIEW", "CREATE_TRIGGER",
        "CREATE_TEMP_TABLE", "DROP_TABLE", "DROP_INDEX", "DROP_VIEW", "DROP_TRIGGER", "ALTER_TABLE",
        "PRAGMA", "ATTACH", "DETACH", "TRANSACTION", "SAVEPOINT", "RECURSIVE", "REINDEX", "ANALYZE",
        "CREATE_VTABLE", "DROP_VTABLE",
    )
    if hasattr(sqlite3, f"SQLITE_{name}")
}

ResultValue = int | float | str | None
Authorizer = Callable[[int, str | None, str | None, str | None, str | None], int]


class SqlExecutionError(Exception):
    pass


@dataclass(frozen=True)
class SqlExecutionRequest:
    database_path: Path
    sql: str
    allowed_tables: frozenset[str]
    max_rows: int
    timeout_seconds: float


@dataclass(frozen=True)
class SqlResultSet:
    columns: list[str]
    rows: list[list[ResultValue]]
    row_count: int
    truncated: bool
    elapsed_ms: int


@dataclass
class AccessLog:
    denied: list[str] = field(default_factory=list)

    def deny(self, description: str) -> int:
        self.denied.append(description)
        return sqlite3.SQLITE_DENY


def is_allowed_read(table: str | None, database: str | None, allowed_tables: frozenset[str]) -> bool:
    return table is not None and database == MAIN_DATABASE and table.lower() in allowed_tables


def build_authorizer(allowed_tables: frozenset[str], log: AccessLog) -> Authorizer:
    allowed = frozenset(name.lower() for name in allowed_tables)

    def authorize(action: int, first: str | None, second: str | None, database: str | None, _source: str | None) -> int:
        if action == sqlite3.SQLITE_SELECT:
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_READ:
            if is_allowed_read(first, database, allowed):
                return sqlite3.SQLITE_OK
            return log.deny(f"reading table {first}")
        if action == sqlite3.SQLITE_FUNCTION:
            if second is not None and second.lower() in SAFE_FUNCTIONS:
                return sqlite3.SQLITE_OK
            return log.deny(f"calling function {second}()")
        return log.deny(ACTION_NAMES.get(action, f"operation code {action}"))

    return authorize


def json_safe_value(value: object) -> ResultValue:
    if value is None or isinstance(value, (int, str)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, bytes):
        return f"<{len(value)} bytes>"
    return str(value)


def describe_failure(error: sqlite3.Error, log: AccessLog, timeout_seconds: float) -> str:
    message = str(error)
    if INTERRUPTED_MESSAGE in message.lower():
        return f"The query took longer than {timeout_seconds:g} seconds and was stopped"
    if log.denied:
        return f"The query is not allowed: {'; '.join(log.denied)}"
    return f"SQLite error: {message}"


def fetch_rows(cursor: sqlite3.Cursor, max_rows: int) -> tuple[list[list[ResultValue]], bool]:
    fetched = cursor.fetchmany(max_rows + 1)
    rows = [[json_safe_value(value) for value in row] for row in fetched[:max_rows]]
    return rows, len(fetched) > max_rows


def run_guarded(connection: sqlite3.Connection, request: SqlExecutionRequest) -> SqlResultSet:
    started = time.perf_counter()
    cursor = connection.execute(request.sql)
    rows, truncated = fetch_rows(cursor, request.max_rows)
    columns = [str(description[0]) for description in cursor.description or []]
    return SqlResultSet(
        columns=columns,
        rows=rows,
        row_count=len(rows),
        truncated=truncated,
        elapsed_ms=round((time.perf_counter() - started) * 1000),
    )


def execute_readonly(request: SqlExecutionRequest) -> SqlResultSet:
    log = AccessLog()
    connection = open_dataset_reader(request.database_path)
    timer = threading.Timer(request.timeout_seconds, connection.interrupt)
    try:
        connection.set_authorizer(build_authorizer(request.allowed_tables, log))
        timer.start()
        return run_guarded(connection, request)
    except sqlite3.Error as error:
        raise SqlExecutionError(describe_failure(error, log, request.timeout_seconds)) from error
    finally:
        timer.cancel()
        connection.close()


async def run_readonly_query(request: SqlExecutionRequest) -> SqlResultSet:
    return await asyncio.to_thread(execute_readonly, request)
