from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import (
    Base,
    UTCDateTime,
    created_at_column,
    enum_check,
    utc_now,
    uuid_primary_key,
)

JOB_STATUSES: tuple[str, ...] = ("queued", "running", "done", "failed")
INGEST_JOB = "ingest"
ENTITIES_JOB = "entities"
JOB_KINDS: tuple[str, ...] = (INGEST_JOB, ENTITIES_JOB)


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        enum_check("status", JOB_STATUSES),
        enum_check("kind", JOB_KINDS),
        Index(None, "status", "created_at"),
    )

    id: Mapped[str] = uuid_primary_key()
    document_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default=INGEST_JOB, server_default=INGEST_JOB)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="queued")
    step: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    locked_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    available_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    log: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now
    )
