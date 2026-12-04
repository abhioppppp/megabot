import math
import re
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd
from pydantic import BaseModel, Field

from app.db.datasets import open_dataset_writer

DATASET_TABLE_PREFIX = "ds_"
SHORT_ID_LENGTH = 12
IDENTIFIER_PATTERN = re.compile(r"[^a-z0-9]+")
LIKE_ESCAPE = "\\"
SqlValue = int | float | str | bytes | None


class DatasetColumn(BaseModel):
    name: str
    source_name: str
    type: str
    description: str | None = None


class DatasetCatalog(BaseModel):
    table_name: str
    source_table: str
    sheet: str | None = None
    page: int | None = None
    row_count: int
    columns: list[DatasetColumn]
    sample_rows: list[list[Any]] = Field(default_factory=list)


@dataclass(frozen=True)
class SourceTable:
    name: str
    path: str
    sheet: str | None
    page: int | None


@dataclass(frozen=True)
class TableLoadRequest:
    datasets_db_path: str
    document_dir: str
    document_id: str
    tables: tuple[SourceTable, ...]
    sample_rows: int


def short_document_id(document_id: str) -> str:
    return document_id.replace("-", "").lower()[:SHORT_ID_LENGTH]


def dataset_table_prefix(document_id: str) -> str:
    return f"{DATASET_TABLE_PREFIX}{short_document_id(document_id)}_"


def dataset_table_name(document_id: str, index: int) -> str:
    return f"{dataset_table_prefix(document_id)}{index}"


def quote_identifier(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def sql_column_names(columns: list[str]) -> list[str]:
    names: list[str] = []
    seen: set[str] = set()
    for index, column in enumerate(columns, start=1):
        base = IDENTIFIER_PATTERN.sub("_", column.lower()).strip("_") or f"column_{index}"
        if base[0].isdigit():
            base = f"c_{base}"
        candidate = base
        suffix = 2
        while candidate in seen:
            candidate = f"{base}_{suffix}"
            suffix += 1
        seen.add(candidate)
        names.append(candidate)
    return names


def sqlite_type(series: pd.Series) -> str:
    if pd.api.types.is_bool_dtype(series) or pd.api.types.is_integer_dtype(series):
        return "INTEGER"
    if pd.api.types.is_float_dtype(series):
        return "REAL"
    return "TEXT"


def sql_value(value: Any) -> SqlValue:
    if value is None or value is pd.NaT:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    if hasattr(value, "item") and not isinstance(value, (str, bytes)):
        value = value.item()
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (datetime, date, pd.Timestamp)):
        return value.isoformat()
    if isinstance(value, (int, float, str, bytes)):
        return value
    if pd.isna(value):
        return None
    return str(value)


def blank_to_missing(series: pd.Series) -> pd.Series:
    return series.map(lambda value: None if value is None or (isinstance(value, str) and not value.strip()) else value)


def numeric_version(series: pd.Series) -> pd.Series | None:
    present = blank_to_missing(series).dropna()
    if present.empty:
        return None
    cleaned = present.astype(str).str.replace(",", "", regex=False).str.strip()
    converted = pd.to_numeric(cleaned, errors="coerce")
    if converted.isna().any():
        return None
    full = pd.to_numeric(
        blank_to_missing(series).astype("string").str.replace(",", "", regex=False).str.strip(), errors="coerce"
    )
    if (converted % 1 == 0).all():
        return full.astype("Int64")
    return full.astype("float64")


def coerce_numeric_columns(frame: pd.DataFrame) -> pd.DataFrame:
    coerced = frame.copy()
    for column in coerced.columns:
        series = coerced[column]
        if pd.api.types.is_numeric_dtype(series) or pd.api.types.is_bool_dtype(series):
            continue
        numeric = numeric_version(series)
        if numeric is not None:
            coerced[column] = numeric
    return coerced


def frame_rows(frame: pd.DataFrame) -> list[tuple[SqlValue, ...]]:
    return [tuple(sql_value(value) for value in row) for row in frame.itertuples(index=False, name=None)]


def create_table_sql(table_name: str, columns: list[DatasetColumn]) -> str:
    definitions = ", ".join(f"{quote_identifier(column.name)} {column.type}" for column in columns)
    return f"CREATE TABLE {quote_identifier(table_name)} ({definitions})"


def insert_sql(table_name: str, column_count: int) -> str:
    placeholders = ", ".join("?" for _ in range(column_count))
    return f"INSERT INTO {quote_identifier(table_name)} VALUES ({placeholders})"


def load_one_table(
    connection: sqlite3.Connection, request: TableLoadRequest, source: SourceTable, index: int
) -> DatasetCatalog:
    frame = coerce_numeric_columns(pd.read_parquet(Path(request.document_dir) / source.path))
    source_names = [str(column) for column in frame.columns]
    columns = [
        DatasetColumn(name=name, source_name=source_name, type=sqlite_type(frame[source_name]))
        for name, source_name in zip(sql_column_names(source_names), source_names, strict=True)
    ]
    table_name = dataset_table_name(request.document_id, index)
    rows = frame_rows(frame)
    connection.execute(create_table_sql(table_name, columns))
    connection.executemany(insert_sql(table_name, len(columns)), rows)
    return DatasetCatalog(
        table_name=table_name,
        source_table=source.name,
        sheet=source.sheet,
        page=source.page,
        row_count=len(rows),
        columns=columns,
        sample_rows=[list(row) for row in rows[: request.sample_rows]],
    )


def document_table_names(connection: sqlite3.Connection, document_id: str) -> list[str]:
    pattern = dataset_table_prefix(document_id).replace("_", LIKE_ESCAPE + "_") + "%"
    rows = connection.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name LIKE ? ESCAPE ?",
        (pattern, LIKE_ESCAPE),
    )
    return [row[0] for row in rows]


def drop_tables(connection: sqlite3.Connection, document_id: str) -> list[str]:
    names = document_table_names(connection, document_id)
    for name in names:
        connection.execute(f"DROP TABLE {quote_identifier(name)}")
    return names


def open_manual_transaction_writer(database_path: Path) -> sqlite3.Connection:
    connection = open_dataset_writer(database_path)
    connection.isolation_level = None
    return connection


def drop_document_tables(datasets_db_path: str, document_id: str) -> list[str]:
    connection = open_manual_transaction_writer(Path(datasets_db_path))
    try:
        connection.execute("BEGIN IMMEDIATE")
        dropped = drop_tables(connection, document_id)
        connection.execute("COMMIT")
        return dropped
    except BaseException:
        connection.execute("ROLLBACK")
        raise
    finally:
        connection.close()


def load_tables(request: TableLoadRequest) -> list[dict[str, object]]:
    connection = open_manual_transaction_writer(Path(request.datasets_db_path))
    try:
        connection.execute("BEGIN IMMEDIATE")
        drop_tables(connection, request.document_id)
        catalogs = [
            load_one_table(connection, request, source, index)
            for index, source in enumerate(request.tables, start=1)
        ]
        connection.execute("COMMIT")
    except BaseException:
        connection.execute("ROLLBACK")
        raise
    finally:
        connection.close()
    return [catalog.model_dump() for catalog in catalogs]
