from collections import defaultdict
from typing import Any

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents.planner.catalog import STORE_KINDS
from app.agents.tools.registry import ToolContext, ToolOutput, ToolRegistry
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
    entry: dict[str, Any] = {
        "filename": document.filename,
        "store": STORE_KINDS.get(document.store or "", UNKNOWN_STORE),
        "status": document.status,
    }
    if datasets:
        entry["tables"] = [describe_dataset(dataset) for dataset in datasets]
    return entry


async def list_documents(args: ListDocumentsInput, context: ToolContext) -> ToolOutput:
    documents = await load_user_documents(context.session_factory, context.user_id)
    datasets = await load_user_datasets(context.session_factory, context.user_id)
    entries = [describe_document(document, datasets.get(document.id, [])) for document in documents]
    return {"count": len(entries), "documents": entries}


def register_list_documents(registry: ToolRegistry) -> None:
    registry.register(
        "list_documents",
        LIST_DOCUMENTS_DESCRIPTION,
        ListDocumentsInput,
        list_documents,
        examples=LIST_DOCUMENTS_EXAMPLES,
    )
