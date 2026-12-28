from collections import Counter, defaultdict
from typing import Any

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents.planner.catalog import STORE_KINDS
from app.agents.tools.registry import ToolContext, ToolOutput, ToolRegistry, json_size
from app.ingestion.table_loading import DatasetCatalog
from app.models import Dataset, Document

UNKNOWN_STORE = "not decided yet"

LIST_DOCUMENTS_DESCRIPTION = (
    "Lists the files the user has uploaded with their type (prose, table or hybrid), processing status, and for "
    "tables the table name, column names and row count. "
    "Use it when the user asks what files, documents, uploads or tables they have, or what a table contains. "
    "Do not use it to answer questions about what the documents say or to compute anything from the tables."
)
LIST_DOCUMENTS_EXAMPLES = (
    "what files do I have",
    "which tables did I upload and what columns do they have",
    "is my latest upload ready yet",
)


class ListDocumentsInput(BaseModel):
    model_config = ConfigDict(extra="ignore")


async def load_user_documents(
    session_factory: async_sessionmaker[AsyncSession], user_id: str
) -> list[Document]:
    statement = select(Document).where(Document.user_id == user_id).order_by(Document.created_at.desc())
    async with session_factory() as session:
        return list((await session.scalars(statement)).all())


async def load_user_datasets(
    session_factory: async_sessionmaker[AsyncSession], user_id: str
) -> dict[str, list[Dataset]]:
    statement = select(Dataset).where(Dataset.user_id == user_id).order_by(Dataset.table_name)
    async with session_factory() as session:
        datasets = (await session.scalars(statement)).all()
    grouped: dict[str, list[Dataset]] = defaultdict(list)
    for dataset in datasets:
        grouped[dataset.document_id].append(dataset)
    return grouped


def describe_dataset(dataset: Dataset) -> dict[str, Any]:
    catalog = DatasetCatalog.model_validate(dataset.schema_json)
    return {
        "table_name": dataset.table_name.lower(),
        "columns": [column.name for column in catalog.columns],
        "row_count": dataset.row_count,
    }


def describe_document(document: Document, datasets: list[Dataset]) -> dict[str, Any]:
    entry = describe_file(document)
    if datasets:
        entry["tables"] = [describe_dataset(dataset) for dataset in datasets]
    return entry


def describe_file(document: Document) -> dict[str, Any]:
    return {
        "filename": document.filename,
        "store": STORE_KINDS.get(document.store or "", UNKNOWN_STORE),
        "status": document.status,
    }


def describe_briefly(document: Document, datasets: list[Dataset]) -> dict[str, Any]:
    entry = describe_file(document)
    if datasets:
        entry["table_count"] = len(datasets)
    return entry


def listing(entries: list[dict[str, Any]], documents: list[Document]) -> ToolOutput:
    output: ToolOutput = {
        "count": len(documents),
        "status_counts": dict(Counter(document.status for document in documents)),
        "documents": entries,
    }
    hidden = len(documents) - len(entries)
    return {**output, "files_not_shown": hidden} if hidden else output


def largest_fitting_listing(
    entries: list[dict[str, Any]], documents: list[Document], max_characters: int
) -> list[dict[str, Any]]:
    shown = list(entries)
    while shown and json_size(listing(shown, documents)) > max_characters:
        shown.pop()
    return shown


def fit_listing(documents: list[Document], datasets: dict[str, list[Dataset]], max_characters: int) -> ToolOutput:
    brief = [describe_briefly(document, datasets.get(document.id, [])) for document in documents]
    entries = largest_fitting_listing(brief, documents, max_characters)
    detailed = [describe_document(document, datasets.get(document.id, [])) for document in documents[: len(entries)]]
    for index in sorted(range(len(entries)), key=lambda position: json_size(detailed[position])):
        candidate = [*entries[:index], detailed[index], *entries[index + 1 :]]
        if json_size(listing(candidate, documents)) > max_characters:
            break
        entries = candidate
    return listing(entries, documents)


async def list_documents(args: ListDocumentsInput, context: ToolContext) -> ToolOutput:
    documents = await load_user_documents(context.session_factory, context.user_id)
    datasets = await load_user_datasets(context.session_factory, context.user_id)
    return fit_listing(documents, datasets, context.settings.tool_output_max_characters)


def register_list_documents(registry: ToolRegistry) -> None:
    registry.register(
        "list_documents",
        LIST_DOCUMENTS_DESCRIPTION,
        ListDocumentsInput,
        list_documents,
        examples=LIST_DOCUMENTS_EXAMPLES,
    )
