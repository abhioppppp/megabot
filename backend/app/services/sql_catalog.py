import json
import re
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ingestion.table_loading import DatasetCatalog, DatasetColumn
from app.models import Dataset, Document
from app.services.retrieval import STOPWORDS

WORD_PATTERN = re.compile(r"[a-z0-9]+")
MIN_TOKEN_LENGTH = 2
PLURAL_SUFFIX = "s"
MIN_STEM_LENGTH = 4
NAME_WEIGHT = 2
COLUMN_WEIGHT = 2
DESCRIPTION_WEIGHT = 1
SAMPLE_VALUES_PER_COLUMN = 3
SAMPLE_VALUE_CHARACTERS = 40


@dataclass(frozen=True)
class CatalogTable:
    table_name: str
    document_id: str
    filename: str
    catalog: DatasetCatalog

    @property
    def label(self) -> str:
        if self.catalog.sheet:
            return f"{self.filename} (sheet {self.catalog.sheet})"
        if self.catalog.page is not None:
            return f"{self.filename} (table on page {self.catalog.page})"
        return self.filename


@dataclass(frozen=True)
class SchemaLink:
    tables: list[CatalogTable]
    scores: dict[str, int] = field(default_factory=dict)
    reason: str = ""

    def as_trace(self) -> dict[str, Any]:
        return {
            "tables": [table.table_name for table in self.tables],
            "scores": self.scores,
            "reason": self.reason,
        }


def stem(token: str) -> str:
    if len(token) >= MIN_STEM_LENGTH and token.endswith(PLURAL_SUFFIX) and not token.endswith("ss"):
        return token[:-1]
    return token


def identifier_tokens(text: str | None) -> set[str]:
    if not text:
        return set()
    words = WORD_PATTERN.findall(text.lower())
    return {stem(word) for word in words if len(word) >= MIN_TOKEN_LENGTH and word not in STOPWORDS}


def table_name_tokens(table: CatalogTable) -> set[str]:
    catalog = table.catalog
    return identifier_tokens(" ".join(filter(None, [table.filename, catalog.source_table, catalog.sheet])))


def column_tokens(columns: list[DatasetColumn]) -> set[str]:
    return identifier_tokens(" ".join(f"{column.name} {column.source_name}" for column in columns))


def description_tokens(columns: list[DatasetColumn]) -> set[str]:
    return identifier_tokens(" ".join(column.description or "" for column in columns))


def score_table(question_tokens: set[str], table: CatalogTable) -> int:
    columns = table.catalog.columns
    return (
        NAME_WEIGHT * len(question_tokens & table_name_tokens(table))
        + COLUMN_WEIGHT * len(question_tokens & column_tokens(columns))
        + DESCRIPTION_WEIGHT * len(question_tokens & description_tokens(columns))
    )


def total_columns(tables: list[CatalogTable]) -> int:
    return sum(len(table.catalog.columns) for table in tables)


def link_tables(question: str, tables: list[CatalogTable], max_tables: int, all_columns_limit: int) -> SchemaLink:
    question_tokens = identifier_tokens(question)
    scores = {table.table_name: score_table(question_tokens, table) for table in tables}
    if total_columns(tables) <= all_columns_limit:
        reason = f"{total_columns(tables)} columns in total, so every table is included"
        return SchemaLink(tables=list(tables), scores=scores, reason=reason)
    ranked = sorted(tables, key=lambda table: -scores[table.table_name])
    matching = [table for table in ranked if scores[table.table_name] > 0][:max_tables]
    if matching:
        reason = f"best {len(matching)} of {len(tables)} tables by word overlap with the question"
        return SchemaLink(tables=matching, scores=scores, reason=reason)
    reason = f"no table matched the question's words, so the {min(max_tables, len(tables))} newest tables are included"
    return SchemaLink(tables=list(tables[:max_tables]), scores=scores, reason=reason)


async def load_user_catalog(session_factory: async_sessionmaker[AsyncSession], user_id: str) -> list[CatalogTable]:
    statement = (
        select(Dataset, Document.filename)
        .join(Document, Document.id == Dataset.document_id)
        .where(Dataset.user_id == user_id, Document.user_id == user_id)
        .order_by(Document.created_at.desc(), Dataset.table_name)
    )
    async with session_factory() as session:
        rows = (await session.execute(statement)).all()
    return [
        CatalogTable(
            table_name=dataset.table_name.lower(),
            document_id=dataset.document_id,
            filename=filename,
            catalog=DatasetCatalog.model_validate(dataset.schema_json),
        )
        for dataset, filename in rows
    ]


def sample_values(catalog: DatasetCatalog, index: int) -> list[str]:
    values: list[str] = []
    for row in catalog.sample_rows:
        if index < len(row) and row[index] is not None:
            text = json.dumps(row[index], ensure_ascii=False, default=str)[:SAMPLE_VALUE_CHARACTERS]
            if text not in values:
                values.append(text)
        if len(values) == SAMPLE_VALUES_PER_COLUMN:
            break
    return values


def describe_column(catalog: DatasetCatalog, index: int, column: DatasetColumn) -> str:
    parts = [f"  - {column.name} {column.type}"]
    if column.source_name and column.source_name != column.name:
        parts.append(f'(original header "{column.source_name}")')
    if column.description:
        parts.append(f"- {column.description}")
    samples = sample_values(catalog, index)
    if samples:
        parts.append(f"e.g. {', '.join(samples)}")
    return " ".join(parts)


def describe_table(table: CatalogTable) -> str:
    catalog = table.catalog
    header = f"Table {table.table_name} from {table.label}, {catalog.row_count} rows. Columns:"
    columns = [describe_column(catalog, index, column) for index, column in enumerate(catalog.columns)]
    return "\n".join([header, *columns])


def describe_tables(tables: list[CatalogTable]) -> str:
    return "\n\n".join(describe_table(table) for table in tables)
