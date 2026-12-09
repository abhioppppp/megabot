from datetime import datetime
from typing import Any, Literal

from fastapi import UploadFile
from pydantic import BaseModel, Field

DocumentStatus = Literal["uploaded", "queued", "processing", "ready", "failed"]
DetectedType = Literal["structured", "unstructured", "hybrid", "unknown"]
DocumentStore = Literal["sql", "vector", "both", "none"]
UploadOutcome = Literal["created", "duplicate", "rejected"]
RouteOverride = Literal["structured", "unstructured"]
RouteOverrideChoice = Literal["auto", "structured", "unstructured"]
StepStatus = Literal["ok", "failed", "deferred"]


class UploadDocumentsRequest(BaseModel):
    files: list[UploadFile] = Field(min_length=1)


class DocumentResponse(BaseModel):
    id: str
    filename: str
    mime_type: str
    size_bytes: int
    version: int
    previous_version_id: str | None
    status: DocumentStatus
    step: str | None
    error: str | None
    detected_type: DetectedType
    store: DocumentStore
    router_confidence: float | None = None
    route_override: RouteOverride | None = None
    created_at: datetime


class DocumentListResponse(BaseModel):
    documents: list[DocumentResponse]


class UploadResult(BaseModel):
    filename: str
    outcome: UploadOutcome
    duplicate: bool = False
    document: DocumentResponse | None = None
    error: str | None = None


class UploadDocumentsResponse(BaseModel):
    results: list[UploadResult]


class ReindexDocumentRequest(BaseModel):
    route_override: RouteOverrideChoice | None = None


class IngestionLogEntry(BaseModel):
    step: str
    status: StepStatus
    attempt: int | None = None
    duration_ms: int | None = None
    requests: int = 0
    at: str | None = None
    detail: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None


class DatasetColumnResponse(BaseModel):
    name: str
    source_name: str
    type: str
    description: str | None = None


class DatasetTableResponse(BaseModel):
    table_name: str
    source_table: str | None = None
    sheet: str | None = None
    page: int | None = None
    row_count: int
    columns: list[DatasetColumnResponse]
    sample_rows: list[list[Any]] = Field(default_factory=list)


class SourceChunkResponse(BaseModel):
    chunk_id: int
    document_id: str
    filename: str
    page: int | None
    heading_path: list[str]
    content: str


class ChunkPreviewResponse(BaseModel):
    document_id: str
    total: int
    chunks: list[SourceChunkResponse]


class DocumentDetailsResponse(BaseModel):
    document: DocumentResponse
    router_reason: str | None
    ingestion_log: list[IngestionLogEntry]
    tables: list[DatasetTableResponse]
    chunk_count: int
    parent_chunk_count: int
    requests_spent: int
