import sqlite3
from pathlib import Path

DATASET_WRITER_PRAGMAS: tuple[str, ...] = (
    "PRAGMA journal_mode=WAL",
    "PRAGMA busy_timeout=5000",
    "PRAGMA synchronous=NORMAL",
)


def initialize_datasets_database(database_path: Path) -> None:
    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = open_dataset_writer(database_path)
    connection.close()


def open_dataset_writer(database_path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(database_path)
    for pragma in DATASET_WRITER_PRAGMAS:
        connection.execute(pragma)
    return connection


def read_only_uri(database_path: Path) -> str:
    return f"{database_path.resolve().as_uri()}?mode=ro"


def open_dataset_reader(database_path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(read_only_uri(database_path), uri=True, check_same_thread=False)
    connection.execute("PRAGMA query_only=ON")
    connection.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
    return connection
