import asyncio
import json
from collections.abc import Callable
from typing import Any

import sqlite_vec
from pydantic import BaseModel, Field
from sqlalchemy import delete, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ingestion.chunking import ChunkRequest, ParentChunk, build_chunks
from app.ingestion.pipeline import (
    Embedder,
    IngestionContext,
    IngestionServices,
    PermanentStepError,
    StepError,
    StructuredGateway,
)
from app.ingestion.pool import ParserCrashed
from app.ingestion.profile import (
    DocumentProfile,
    ProfileRequest,
    TableProfile,
    profile_document,
)
from app.ingestion.router import (
    NothingToIndex,
    RouteDecision,
    RouteOverride,
    RouterVerdict,
    fallback_route,
    route_by_rules,
    route_from_override,
    route_from_verdict,
    router_messages,
)
from app.ingestion.table_loading import (
    DatasetCatalog,
    SourceTable,
    TableLoadRequest,
    drop_document_tables,
    load_tables,
)
from app.llm.errors import (
    AllModelsFailed,
    EmbeddingDimensionError,
    LLMConfigurationError,
    LLMError,
    QuotaExceeded,
    StructuredOutputError,
)
from app.llm.types import ChatMessage, EmbeddingResult, StructuredResult
from app.models import Chunk, Dataset, Document
from app.services.entity_store import remove_orphan_entities

INSERT_VECTOR_SQL = text(
    "INSERT INTO chunk_vectors (chunk_id, user_id, document_id, embedding) "
    "VALUES (:chunk_id, :user_id, :document_id, :embedding)"
)
MAX_COLUMN_DESCRIPTION_CHARACTERS = 200
DESCRIBE_SAMPLE_ROWS = 3

COLUMN_DESCRIPTION_PROMPT = (
    "You document a database table for an analyst who writes SQL against it. "
    "For every column give one short plain sentence saying what the values mean."
)


class ColumnDescription(BaseModel):
    name: str
    description: str = Field(max_length=MAX_COLUMN_DESCRIPTION_CHARACTERS)


class ColumnDescriptions(BaseModel):
    columns: list[ColumnDescription]


def requests_from_result(result: StructuredResult[Any]) -> int:
    return sum(call.attempts for call in result.calls)


def requests_from_error(error: LLMError) -> int:
    if isinstance(error, AllModelsFailed):
        return len(error.failures)
    if isinstance(error, StructuredOutputError):
        return 2
    return 0


def require_services(context: IngestionContext) -> IngestionServices:
    if context.services is None:
        raise PermanentStepError("The ingestion worker was started without database and LLM services")
    return context.services


def require_profile(context: IngestionContext) -> DocumentProfile:
    if context.profile is None:
        raise StepError("The document has not been profiled")
    return context.profile


def require_route(context: IngestionContext) -> RouteDecision:
    if context.route is None:
        raise StepError("The document has not been routed")
    return context.route


def affected_rows(result: object) -> int:
    return int(getattr(result, "rowcount", 0) or 0)


async def run_in_pool[RequestType, ResultType](
    context: IngestionContext, function: Callable[[RequestType], ResultType], request: RequestType
) -> ResultType:
    try:
        return await context.pool.run(function, request)
    except ParserCrashed as error:
        raise StepError(str(error)) from error


async def profile_document_step(context: IngestionContext) -> IngestionContext:
    summary = await run_in_pool(
        context, profile_document, ProfileRequest(str(context.document_dir), context.extension)
    )
    profile = DocumentProfile.model_validate(summary)
    context.profile = profile
    context.step_detail = {
        "text_characters": profile.prose_characters,
        "ocr_characters": profile.ocr_characters,
        "tables": len(profile.tables),
        "clean_tables": len(profile.clean_tables),
    }
    return context


async def ask_router(
    context: IngestionContext, gateway: StructuredGateway | None, profile: DocumentProfile, rules: RouteDecision
) -> RouteDecision:
    if gateway is None:
        return fallback_route(rules, "no LLM is configured")
    try:
        result = await gateway.generate_structured(RouterVerdict, router_messages(profile, rules), "router")
    except LLMError as error:
        context.requests_spent += requests_from_error(error)
        return fallback_route(rules, str(error))
    context.requests_spent += requests_from_result(result)
    return route_from_verdict(result.value)


async def decide_route(context: IngestionContext, profile: DocumentProfile) -> RouteDecision:
    if context.route_override in ("structured", "unstructured"):
        override: RouteOverride = "structured" if context.route_override == "structured" else "unstructured"
        return route_from_override(override, profile)
    rules = route_by_rules(profile)
    if rules.confidence >= context.settings.router_confidence_threshold:
        return rules
    return await ask_router(context, require_services(context).gateway, profile, rules)


async def route_document(context: IngestionContext) -> IngestionContext:
    profile = require_profile(context)
    try:
        decision = await decide_route(context, profile)
    except NothingToIndex as error:
        raise PermanentStepError(str(error)) from error
    context.route = decision
    context.detected_type = decision.detected_type
    context.store = decision.store
    context.step_detail = {
        "detected_type": decision.detected_type,
        "store": decision.store,
        "confidence": decision.confidence,
        "decided_by": decision.source,
        "reason": decision.reason,
    }
    return context


async def delete_index_rows(session: AsyncSession, context: IngestionContext) -> tuple[int, int]:
    chunk_result = await session.execute(
        delete(Chunk).where(Chunk.document_id == context.document_id, Chunk.user_id == context.user_id)
    )
    dataset_result = await session.execute(
        delete(Dataset).where(Dataset.document_id == context.document_id, Dataset.user_id == context.user_id)
    )
    return affected_rows(chunk_result), affected_rows(dataset_result)


async def forget_document_entities(session: AsyncSession, context: IngestionContext) -> int:
    await session.execute(
        update(Document)
        .where(Document.id == context.document_id, Document.user_id == context.user_id)
        .values(entities_version=None)
    )
    return await remove_orphan_entities(session, context.user_id)


async def clear_document_index(context: IngestionContext) -> IngestionContext:
    services = require_services(context)
    async with services.session_factory() as session:
        chunks, datasets = await delete_index_rows(session, context)
        entities_removed = await forget_document_entities(session, context)
        await session.commit()
    dropped = await asyncio.to_thread(
        drop_document_tables, str(context.settings.datasets_db_path), context.document_id
    )
    context.step_detail = {"chunks_deleted": chunks, "datasets_deleted": datasets, "tables_dropped": len(dropped)}
    if entities_removed:
        context.step_detail["orphan_entities_removed"] = entities_removed
    return context


def tables_for_sql(profile: DocumentProfile, route: RouteDecision) -> list[TableProfile]:
    if route.detected_type == "structured":
        return profile.clean_tables or profile.tables
    if route.detected_type == "hybrid":
        return profile.clean_tables
    return []


def tables_for_text(profile: DocumentProfile, route: RouteDecision) -> list[TableProfile]:
    if route.detected_type == "unstructured":
        return profile.tables
    if route.detected_type == "hybrid":
        return profile.messy_tables
    return []


def describe_messages(catalog: DatasetCatalog) -> list[ChatMessage]:
    table = {
        "columns": [{"name": column.name, "original_name": column.source_name, "type": column.type} for column in catalog.columns],
        "first_rows": catalog.sample_rows[:DESCRIBE_SAMPLE_ROWS],
        "sheet": catalog.sheet,
    }
    return [
        {"role": "system", "content": COLUMN_DESCRIPTION_PROMPT},
        {"role": "user", "content": f"Table: {json.dumps(table, ensure_ascii=False, default=str)}"},
    ]


async def describe_columns(context: IngestionContext, gateway: StructuredGateway, catalog: DatasetCatalog) -> str | None:
    try:
        result = await gateway.generate_structured(ColumnDescriptions, describe_messages(catalog), "router")
    except LLMError as error:
        context.requests_spent += requests_from_error(error)
        return f"{catalog.table_name}: column descriptions skipped ({error})"
    context.requests_spent += requests_from_result(result)
    descriptions = {item.name: item.description for item in result.value.columns}
    for column in catalog.columns:
        column.description = descriptions.get(column.name) or descriptions.get(column.source_name)
    return None


def table_load_request(context: IngestionContext, tables: list[TableProfile]) -> TableLoadRequest:
    return TableLoadRequest(
        datasets_db_path=str(context.settings.datasets_db_path),
        document_dir=str(context.document_dir),
        document_id=context.document_id,
        tables=tuple(SourceTable(table.name, table.path, table.sheet, table.page) for table in tables),
        sample_rows=context.settings.dataset_sample_rows,
    )


async def save_catalogs(services: IngestionServices, context: IngestionContext, catalogs: list[DatasetCatalog]) -> None:
    async with services.session_factory() as session:
        session.add_all(
            Dataset(
                document_id=context.document_id,
                user_id=context.user_id,
                table_name=catalog.table_name,
                schema_json=catalog.model_dump(mode="json"),
                row_count=catalog.row_count,
            )
            for catalog in catalogs
        )
        await session.commit()


async def store_tables(context: IngestionContext) -> IngestionContext:
    route = require_route(context)
    tables = tables_for_sql(require_profile(context), route)
    if route.store == "sql" and not tables:
        raise PermanentStepError("The document was routed to SQL but has no tables to load")
    if not tables:
        context.step_detail = {"skipped": "no tables go to SQL for this document"}
        return context
    services = require_services(context)
    loaded = await run_in_pool(context, load_tables, table_load_request(context, tables))
    catalogs = [DatasetCatalog.model_validate(item) for item in loaded]
    notes: list[str] = []
    if context.settings.describe_columns and services.gateway is not None:
        for catalog in catalogs:
            note = await describe_columns(context, services.gateway, catalog)
            if note:
                notes.append(note)
    await save_catalogs(services, context, catalogs)
    context.step_detail = {
        "tables": [{"name": catalog.table_name, "rows": catalog.row_count} for catalog in catalogs],
        **({"notes": notes} if notes else {}),
    }
    return context


def chunk_request(context: IngestionContext, include_text: bool, tables: list[TableProfile]) -> ChunkRequest:
    return ChunkRequest(
        document_dir=str(context.document_dir),
        include_text=include_text,
        tables_as_text=tuple(table.name for table in tables),
        parent_chars=context.settings.parent_chunk_chars,
        child_chars=context.settings.child_chunk_chars,
        child_overlap=context.settings.child_chunk_overlap,
    )


async def embed_children(embeddings: Embedder, parents: list[ParentChunk]) -> EmbeddingResult:
    texts = [child.embed_text for parent in parents for child in parent.children]
    try:
        return await embeddings.embed_texts(texts)
    except QuotaExceeded:
        raise
    except (LLMConfigurationError, EmbeddingDimensionError) as error:
        raise PermanentStepError(str(error)) from error
    except AllModelsFailed as error:
        if error.input_rejected:
            raise PermanentStepError(input_rejected_message(error)) from error
        raise StepError(f"Embedding failed: {error}") from error
    except LLMError as error:
        raise StepError(f"Embedding failed: {error}") from error


def input_rejected_message(error: AllModelsFailed) -> str:
    reasons = "; ".join(f"{failure.model}: {failure.reason}" for failure in error.failures)
    return (
        f"The embedding model refused this document's text ({reasons}). "
        "Retrying will not help; reindex after switching EMBEDDING_MODEL, or upload a version without that content"
    )


def parent_metadata(parent: ParentChunk) -> dict[str, object]:
    return {"kind": "parent", "pages": parent.pages, "heading_path": parent.heading_path, "sources": parent.sources}


def child_metadata(parent: ParentChunk, model: str) -> dict[str, object]:
    return {**parent_metadata(parent), "kind": "child", "embedding_model": model}


async def insert_chunks(
    session: AsyncSession, context: IngestionContext, parents: list[ParentChunk], vectors: list[list[float]], model: str
) -> int:
    vector_rows: list[dict[str, object]] = []
    remaining = iter(vectors)
    ordinal = 0
    for parent in parents:
        parent_row = Chunk(
            document_id=context.document_id,
            user_id=context.user_id,
            ordinal=ordinal,
            content=parent.content,
            content_hash=parent.content_hash,
            page=parent.page,
            chunk_metadata=parent_metadata(parent),
        )
        session.add(parent_row)
        await session.flush()
        children = [
            Chunk(
                document_id=context.document_id,
                user_id=context.user_id,
                parent_chunk_id=parent_row.id,
                ordinal=ordinal + index,
                content=child.content,
                content_hash=child.content_hash,
                page=parent.page,
                chunk_metadata=child_metadata(parent, model),
            )
            for index, child in enumerate(parent.children, start=1)
        ]
        session.add_all(children)
        await session.flush()
        ordinal += len(children) + 1
        vector_rows.extend(
            {
                "chunk_id": child.id,
                "user_id": context.user_id,
                "document_id": context.document_id,
                "embedding": sqlite_vec.serialize_float32(next(remaining)),
            }
            for child in children
        )
    if vector_rows:
        await session.execute(INSERT_VECTOR_SQL, vector_rows)
    return len(vector_rows)


async def store_chunks(context: IngestionContext) -> IngestionContext:
    route = require_route(context)
    profile = require_profile(context)
    include_text = route.detected_type in ("unstructured", "hybrid")
    tables = tables_for_text(profile, route)
    if not include_text and not tables:
        context.step_detail = {"skipped": "no text goes to the vector store for this document"}
        return context
    services = require_services(context)
    built = await run_in_pool(context, build_chunks, chunk_request(context, include_text, tables))
    parents = [ParentChunk.model_validate(item) for item in built]
    if not parents:
        if route.store == "vector":
            raise PermanentStepError("The document was routed to the vector store but has no text to index")
        context.step_detail = {"skipped": "no text to index"}
        return context
    if services.embeddings is None:
        raise PermanentStepError("Embeddings are not configured")
    embedded = await embed_children(services.embeddings, parents)
    context.requests_spent += embedded.requests
    async with services.session_factory() as session:
        children = await insert_chunks(session, context, parents, embedded.vectors, embedded.model)
        await session.commit()
    context.step_detail = {
        "parents": len(parents),
        "children": children,
        "tables_as_text": [table.name for table in tables],
        "embedding_requests": embedded.requests,
        "embedding_cache_hits": embedded.cache_hits,
    }
    return context
