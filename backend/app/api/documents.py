from typing import Annotated

from fastapi import APIRouter, File, HTTPException, Query, Response, status

from app.api.dependencies import (
    CurrentUser,
    IngestionSignalDependency,
    SessionDependency,
    SettingsDependency,
    UploadRateLimit,
)
from app.schemas.documents import (
    ChunkPreviewResponse,
    DocumentDetailsResponse,
    DocumentListResponse,
    DocumentResponse,
    ReindexDocumentRequest,
    SourceChunkResponse,
    UploadDocumentsRequest,
    UploadDocumentsResponse,
)
from app.services.answer_cache import invalidate_user_answers
from app.services.documents import (
    DocumentBusy,
    delete_document,
    list_documents,
    preview_chunks,
    read_document,
    read_document_details,
    read_source_chunk,
    reindex_document,
    upload_documents,
)

router = APIRouter(prefix="/documents", tags=["documents"])

DEFAULT_PREVIEW_CHUNKS = 5
MAX_PREVIEW_CHUNKS = 20


def document_not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")


def document_busy(error: DocumentBusy) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error))


async def forget_cached_answers(session: SessionDependency, user_id: str) -> None:
    await invalidate_user_answers(session, user_id)
    await session.commit()


@router.post("", response_model=UploadDocumentsResponse, dependencies=[UploadRateLimit])
async def upload(
    request: Annotated[UploadDocumentsRequest, File()],
    user: CurrentUser,
    session: SessionDependency,
    settings: SettingsDependency,
    signal: IngestionSignalDependency,
) -> UploadDocumentsResponse:
    if len(request.files) > settings.max_files_per_upload:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Upload at most {settings.max_files_per_upload} files at a time",
        )
    results = await upload_documents(session, settings, user.id, request.files)
    if any(result.outcome == "created" for result in results):
        await forget_cached_answers(session, user.id)
        signal.notify()
    return UploadDocumentsResponse(results=results)


@router.get("", response_model=DocumentListResponse)
async def read_documents(user: CurrentUser, session: SessionDependency) -> DocumentListResponse:
    return DocumentListResponse(documents=await list_documents(session, user.id))


@router.get("/{document_id}", response_model=DocumentResponse)
async def read_one_document(document_id: str, user: CurrentUser, session: SessionDependency) -> DocumentResponse:
    document = await read_document(session, user.id, document_id)
    if document is None:
        raise document_not_found()
    return document


@router.get("/{document_id}/details", response_model=DocumentDetailsResponse)
async def read_details(document_id: str, user: CurrentUser, session: SessionDependency) -> DocumentDetailsResponse:
    details = await read_document_details(session, user.id, document_id)
    if details is None:
        raise document_not_found()
    return details


@router.get("/{document_id}/chunks", response_model=ChunkPreviewResponse)
async def read_chunk_preview(
    document_id: str,
    user: CurrentUser,
    session: SessionDependency,
    limit: Annotated[int, Query(ge=1, le=MAX_PREVIEW_CHUNKS)] = DEFAULT_PREVIEW_CHUNKS,
) -> ChunkPreviewResponse:
    preview = await preview_chunks(session, user.id, document_id, limit)
    if preview is None:
        raise document_not_found()
    return preview


@router.get("/{document_id}/chunks/{chunk_id}", response_model=SourceChunkResponse)
async def read_chunk(
    document_id: str, chunk_id: int, user: CurrentUser, session: SessionDependency
) -> SourceChunkResponse:
    chunk = await read_source_chunk(session, user.id, document_id, chunk_id)
    if chunk is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="This source is no longer available")
    return chunk


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_document(
    document_id: str, user: CurrentUser, session: SessionDependency, settings: SettingsDependency
) -> Response:
    try:
        deleted = await delete_document(session, settings, user.id, document_id)
    except DocumentBusy as error:
        raise document_busy(error) from error
    if not deleted:
        raise document_not_found()
    await forget_cached_answers(session, user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{document_id}/reindex",
    response_model=DocumentResponse,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[UploadRateLimit],
)
async def reindex(
    document_id: str,
    request: ReindexDocumentRequest,
    user: CurrentUser,
    session: SessionDependency,
    signal: IngestionSignalDependency,
) -> DocumentResponse:
    try:
        found = await reindex_document(session, user.id, document_id, request.route_override)
    except DocumentBusy as error:
        raise document_busy(error) from error
    if not found:
        raise document_not_found()
    await forget_cached_answers(session, user.id)
    signal.notify()
    document = await read_document(session, user.id, document_id)
    if document is None:
        raise document_not_found()
    return document
