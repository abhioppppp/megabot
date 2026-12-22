import asyncio
import hashlib
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import structlog
from fastapi import UploadFile
from sqlalchemy import ScalarSelect, delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.scoping import scoped_select
from app.ingestion.file_types import (
    FileRejected,
    require_allowed_extension,
    require_matching_content,
)
from app.ingestion.pipeline import document_directory, original_file_path
from app.ingestion.table_loading import drop_document_tables
from app.models import Chunk, Dataset, Document, Job
from app.models.base import insertion_order, new_uuid
from app.models.job import INGEST_JOB
from app.schemas.documents import (
    ChunkPreviewResponse,
    DatasetTableResponse,
    DocumentDetailsResponse,
    DocumentResponse,
    IngestionLogEntry,
    RouteOverrideChoice,
    SourceChunkResponse,
    UploadResult,
)
from app.services.entity_store import remove_orphan_entities

logger = structlog.get_logger(__name__)

UPLOAD_CHUNK_BYTES = 1024 * 1024
INCOMING_DIRECTORY = ".incoming"
ACTIVE_JOB_STATUSES: tuple[str, ...] = ("queued", "running")
BYTES_PER_MEGABYTE = 1024 * 1024


class DocumentBusy(Exception):
    pass


@dataclass(frozen=True)
class ReceivedFile:
    filename: str
    extension: str
    temp_path: Path
    size_bytes: int
    content_hash: str
    mime_type: str


def latest_job_step() -> ScalarSelect[Any]:
    return (
        select(Job.step)
        .where(Job.document_id == Document.id, Job.kind == INGEST_JOB)
        .order_by(Job.created_at.desc(), insertion_order(Job).desc())
        .limit(1)
        .scalar_subquery()
    )


def to_document_response(document: Document, step: str | None) -> DocumentResponse:
    return DocumentResponse.model_validate(
        {
            "id": document.id,
            "filename": document.filename,
            "mime_type": document.mime_type,
            "size_bytes": document.size_bytes,
            "version": document.version,
            "previous_version_id": document.previous_version_id,
            "status": document.status,
            "step": step,
            "error": document.error,
            "detected_type": document.detected_type,
            "store": document.store,
            "router_confidence": document.router_confidence,
            "route_override": document.route_override,
            "created_at": document.created_at,
        }
    )


async def list_documents(session: AsyncSession, user_id: str) -> list[DocumentResponse]:
    statement = (
        select(Document, latest_job_step())
        .where(Document.user_id == user_id)
        .order_by(Document.created_at.desc(), insertion_order(Document).desc())
    )
    rows = (await session.execute(statement)).all()
    return [to_document_response(document, step) for document, step in rows]


async def read_document(session: AsyncSession, user_id: str, document_id: str) -> DocumentResponse | None:
    statement = select(Document, latest_job_step()).where(
        Document.user_id == user_id, Document.id == document_id
    )
    row = (await session.execute(statement)).first()
    return None if row is None else to_document_response(row[0], row[1])


async def find_document(session: AsyncSession, user_id: str, document_id: str) -> Document | None:
    return await session.scalar(scoped_select(Document, user_id).where(Document.id == document_id))


def describe_megabytes(size_bytes: int) -> str:
    return f"{size_bytes / BYTES_PER_MEGABYTE:.0f} MB"


def safe_filename(upload: UploadFile) -> str:
    name = Path(upload.filename or "").name.strip()
    if not name:
        raise FileRejected("missing_filename", "The file has no name")
    return name


async def copy_to_temp_file(upload: UploadFile, temp_path: Path, max_bytes: int) -> tuple[int, str]:
    digest = hashlib.sha256()
    size = 0
    with temp_path.open("wb") as output:
        while chunk := await upload.read(UPLOAD_CHUNK_BYTES):
            size += len(chunk)
            if size > max_bytes:
                raise FileRejected("too_large", f"The file is larger than the {describe_megabytes(max_bytes)} limit")
            digest.update(chunk)
            output.write(chunk)
    if size == 0:
        raise FileRejected("empty_file", "The file is empty")
    return size, digest.hexdigest()


async def receive_file(upload: UploadFile, settings: Settings, user_id: str) -> ReceivedFile:
    filename = safe_filename(upload)
    extension = require_allowed_extension(filename)
    incoming_dir = settings.uploads_dir / user_id / INCOMING_DIRECTORY
    incoming_dir.mkdir(parents=True, exist_ok=True)
    temp_path = incoming_dir / f"{new_uuid()}.{extension}"
    try:
        size_bytes, content_hash = await copy_to_temp_file(upload, temp_path, settings.max_upload_bytes)
        mime_type = require_matching_content(temp_path, extension)
    except BaseException:
        temp_path.unlink(missing_ok=True)
        raise
    return ReceivedFile(filename, extension, temp_path, size_bytes, content_hash, mime_type)


async def find_duplicate(session: AsyncSession, user_id: str, content_hash: str) -> Document | None:
    statement = (
        scoped_select(Document, user_id)
        .where(Document.content_hash == content_hash)
        .order_by(Document.version.desc())
        .limit(1)
    )
    return await session.scalar(statement)


async def latest_version(session: AsyncSession, user_id: str, filename: str) -> Document | None:
    statement = (
        scoped_select(Document, user_id)
        .where(Document.filename == filename)
        .order_by(Document.version.desc())
        .limit(1)
    )
    return await session.scalar(statement)


async def duplicate_result(session: AsyncSession, user_id: str, received: ReceivedFile, existing: Document) -> UploadResult:
    received.temp_path.unlink(missing_ok=True)
    return UploadResult(
        filename=received.filename,
        outcome="duplicate",
        duplicate=True,
        document=await read_document(session, user_id, existing.id),
    )


def new_document(user_id: str, received: ReceivedFile, previous: Document | None) -> Document:
    return Document(
        id=new_uuid(),
        user_id=user_id,
        filename=received.filename,
        mime_type=received.mime_type,
        size_bytes=received.size_bytes,
        content_hash=received.content_hash,
        version=previous.version + 1 if previous is not None else 1,
        previous_version_id=previous.id if previous is not None else None,
        status="queued",
    )


def remove_directory(path: Path) -> None:
    try:
        shutil.rmtree(path)
    except FileNotFoundError:
        return
    except OSError as error:
        logger.warning("document_directory_not_removed", path=str(path), reason=str(error))


async def store_received_file(
    session: AsyncSession, settings: Settings, user_id: str, received: ReceivedFile
) -> UploadResult:
    existing = await find_duplicate(session, user_id, received.content_hash)
    if existing is not None:
        return await duplicate_result(session, user_id, received, existing)
    document = new_document(user_id, received, await latest_version(session, user_id, received.filename))
    target_dir = document_directory(settings.uploads_dir, user_id, document.id)
    session.add(document)
    session.add(Job(document_id=document.id, status="queued"))
    try:
        await session.flush()
        target_dir.mkdir(parents=True, exist_ok=True)
        received.temp_path.replace(original_file_path(target_dir, received.extension))
        await session.commit()
    except IntegrityError:
        await session.rollback()
        remove_directory(target_dir)
        racing = await find_duplicate(session, user_id, received.content_hash)
        if racing is None:
            raise
        return await duplicate_result(session, user_id, received, racing)
    except BaseException:
        await session.rollback()
        received.temp_path.unlink(missing_ok=True)
        remove_directory(target_dir)
        raise
    return UploadResult(
        filename=received.filename, outcome="created", document=to_document_response(document, None)
    )


async def upload_documents(
    session: AsyncSession, settings: Settings, user_id: str, uploads: list[UploadFile]
) -> list[UploadResult]:
    results: list[UploadResult] = []
    for upload in uploads:
        try:
            received = await receive_file(upload, settings, user_id)
        except FileRejected as rejection:
            results.append(
                UploadResult(filename=upload.filename or "", outcome="rejected", error=rejection.message)
            )
            continue
        results.append(await store_received_file(session, settings, user_id, received))
    return results


async def has_job_with_status(session: AsyncSession, document_id: str, statuses: tuple[str, ...]) -> bool:
    count = await session.scalar(
        select(func.count())
        .select_from(Job)
        .where(Job.document_id == document_id, Job.kind == INGEST_JOB, Job.status.in_(statuses))
    )
    return bool(count)


async def delete_document(session: AsyncSession, settings: Settings, user_id: str, document_id: str) -> bool:
    document = await find_document(session, user_id, document_id)
    if document is None:
        return False
    if await has_job_with_status(session, document_id, ("running",)):
        raise DocumentBusy("The document is being processed. Try again when it finishes")
    await session.execute(delete(Document).where(Document.id == document_id, Document.user_id == user_id))
    await remove_orphan_entities(session, user_id)
    await session.commit()
    await asyncio.to_thread(drop_document_tables, str(settings.datasets_db_path), document_id)
    await asyncio.to_thread(remove_directory, document_directory(settings.uploads_dir, user_id, document_id))
    return True


def apply_route_override(document: Document, choice: RouteOverrideChoice | None) -> None:
    if choice == "auto":
        document.route_override = None
    elif choice is not None:
        document.route_override = choice


async def reindex_document(
    session: AsyncSession, user_id: str, document_id: str, route_override: RouteOverrideChoice | None = None
) -> bool:
    document = await find_document(session, user_id, document_id)
    if document is None:
        return False
    if await has_job_with_status(session, document_id, ACTIVE_JOB_STATUSES):
        raise DocumentBusy("The document already has a job queued or running")
    apply_route_override(document, route_override)
    session.add(Job(document_id=document_id, status="queued"))
    document.status = "queued"
    document.error = None
    await session.commit()
    return True


def heading_path_from(metadata: dict[str, Any] | None) -> list[str]:
    path = (metadata or {}).get("heading_path")
    return [str(item) for item in path] if isinstance(path, list) else []


async def read_source_chunk(
    session: AsyncSession, user_id: str, document_id: str, chunk_id: int
) -> SourceChunkResponse | None:
    row = (
        await session.execute(
            select(Chunk, Document.filename)
            .join(Document, Document.id == Chunk.document_id)
            .where(Chunk.id == chunk_id, Chunk.document_id == document_id, Chunk.user_id == user_id)
        )
    ).first()
    if row is None:
        return None
    chunk, filename = row
    return to_source_chunk(chunk, filename)


def to_source_chunk(chunk: Chunk, filename: str) -> SourceChunkResponse:
    return SourceChunkResponse(
        chunk_id=chunk.id,
        document_id=chunk.document_id,
        filename=filename,
        page=chunk.page,
        heading_path=heading_path_from(chunk.chunk_metadata),
        content=chunk.content,
    )


async def first_chunks(
    session: AsyncSession, user_id: str, document_id: str, limit: int, children_only: bool
) -> list[Chunk]:
    query = select(Chunk).where(Chunk.user_id == user_id, Chunk.document_id == document_id)
    if children_only:
        query = query.where(Chunk.parent_chunk_id.is_not(None))
    return list(await session.scalars(query.order_by(Chunk.id).limit(limit)))


async def preview_chunks(
    session: AsyncSession, user_id: str, document_id: str, limit: int
) -> ChunkPreviewResponse | None:
    filename = await session.scalar(
        select(Document.filename).where(Document.id == document_id, Document.user_id == user_id)
    )
    if filename is None:
        return None
    children, parents = await chunk_counts(session, user_id, document_id)
    chunks = await first_chunks(session, user_id, document_id, limit, children_only=children > 0)
    return ChunkPreviewResponse(
        document_id=document_id,
        total=children if children > 0 else parents,
        chunks=[to_source_chunk(chunk, filename) for chunk in chunks],
    )


async def missing_document_ids(session: AsyncSession, user_id: str, document_ids: list[str]) -> list[str]:
    wanted = list(dict.fromkeys(document_ids))
    if not wanted:
        return []
    found = set(
        await session.scalars(select(Document.id).where(Document.user_id == user_id, Document.id.in_(wanted)))
    )
    return [document_id for document_id in wanted if document_id not in found]


async def latest_job_log(session: AsyncSession, document_id: str) -> list[dict[str, Any]]:
    log = await session.scalar(
        select(Job.log)
        .where(Job.document_id == document_id, Job.kind == INGEST_JOB)
        .order_by(Job.created_at.desc(), insertion_order(Job).desc())
        .limit(1)
    )
    return log or []


async def chunk_counts(session: AsyncSession, user_id: str, document_id: str) -> tuple[int, int]:
    rows = await session.execute(
        select(Chunk.parent_chunk_id.is_(None), func.count())
        .where(Chunk.user_id == user_id, Chunk.document_id == document_id)
        .group_by(Chunk.parent_chunk_id.is_(None))
    )
    counts = {bool(is_parent): count for is_parent, count in rows}
    return counts.get(False, 0), counts.get(True, 0)


async def dataset_tables(session: AsyncSession, user_id: str, document_id: str) -> list[DatasetTableResponse]:
    datasets = await session.scalars(
        scoped_select(Dataset, user_id).where(Dataset.document_id == document_id).order_by(Dataset.table_name)
    )
    return [
        DatasetTableResponse.model_validate(
            {**dataset.schema_json, "table_name": dataset.table_name, "row_count": dataset.row_count}
        )
        for dataset in datasets
    ]


async def read_document_details(
    session: AsyncSession, user_id: str, document_id: str
) -> DocumentDetailsResponse | None:
    row = (
        await session.execute(
            select(Document, latest_job_step()).where(Document.user_id == user_id, Document.id == document_id)
        )
    ).first()
    if row is None:
        return None
    document, step = row
    children, parents = await chunk_counts(session, user_id, document_id)
    job_log = await latest_job_log(session, document_id)
    return DocumentDetailsResponse(
        document=to_document_response(document, step),
        router_reason=document.router_reason,
        ingestion_log=[IngestionLogEntry.model_validate(entry) for entry in document.ingestion_log or []],
        tables=await dataset_tables(session, user_id, document_id),
        chunk_count=children,
        parent_chunk_count=parents,
        requests_spent=sum(int(entry.get("requests", 0)) for entry in job_log),
    )
