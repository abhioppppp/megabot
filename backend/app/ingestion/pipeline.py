from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.ingestion.parsed import ParseSummary
from app.ingestion.pool import ParserPool
from app.ingestion.profile import DocumentProfile
from app.ingestion.router import RouteDecision
from app.llm.types import ChatMessage, EmbeddingResult, StructuredResult, Tier

ORIGINAL_FILE_STEM = "original"


def document_directory(uploads_dir: Path, user_id: str, document_id: str) -> Path:
    return uploads_dir / user_id / document_id


def original_file_path(document_dir: Path, extension: str) -> Path:
    return document_dir / f"{ORIGINAL_FILE_STEM}.{extension}"


class StructuredGateway(Protocol):
    async def generate_structured[SchemaType: BaseModel](
        self, schema: type[SchemaType], messages: Sequence[ChatMessage], tier: Tier
    ) -> StructuredResult[SchemaType]: ...


class Embedder(Protocol):
    @property
    def model(self) -> str: ...

    async def embed_texts(self, texts: Sequence[str]) -> EmbeddingResult: ...


@dataclass(frozen=True)
class IngestionServices:
    session_factory: async_sessionmaker[AsyncSession]
    gateway: StructuredGateway | None = None
    embeddings: Embedder | None = None


@dataclass
class IngestionContext:
    job_id: str
    document_id: str
    user_id: str
    filename: str
    extension: str
    size_bytes: int
    content_hash: str
    document_dir: Path
    settings: Settings
    pool: ParserPool
    services: IngestionServices | None = None
    route_override: str | None = None
    parsed: ParseSummary | None = None
    profile: DocumentProfile | None = None
    route: RouteDecision | None = None
    detected_type: str = "unknown"
    store: str = "none"
    requests_spent: int = 0
    step_detail: dict[str, Any] = field(default_factory=dict)
    extras: dict[str, Any] = field(default_factory=dict)

    @property
    def original_path(self) -> Path:
        return original_file_path(self.document_dir, self.extension)


StepFunction = Callable[[IngestionContext], Awaitable[IngestionContext]]


@dataclass(frozen=True)
class PipelineStep:
    name: str
    run: StepFunction


Pipeline = Sequence[PipelineStep]


class StepError(Exception):
    pass


class PermanentStepError(StepError):
    pass
