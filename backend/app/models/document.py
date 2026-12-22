from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_at_column, enum_check, uuid_primary_key

DETECTED_TYPES: tuple[str, ...] = ("structured", "unstructured", "hybrid", "unknown")
DOCUMENT_STORES: tuple[str, ...] = ("sql", "vector", "both", "none")
DOCUMENT_STATUSES: tuple[str, ...] = ("uploaded", "queued", "processing", "ready", "failed")
ROUTE_OVERRIDES: tuple[str, ...] = ("structured", "unstructured")


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("user_id", "content_hash", "version"),
        enum_check("detected_type", DETECTED_TYPES),
        enum_check("store", DOCUMENT_STORES),
        enum_check("status", DOCUMENT_STATUSES),
        enum_check("route_override", ROUTE_OVERRIDES),
    )

    id: Mapped[str] = uuid_primary_key()
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    filename: Mapped[str] = mapped_column(String, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(255), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    previous_version_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )
    detected_type: Mapped[str] = mapped_column(String(20), nullable=False, default="unknown")
    store: Mapped[str] = mapped_column(String(10), nullable=False, default="none")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="uploaded")
    router_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    router_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    route_override: Mapped[str | None] = mapped_column(String(20), nullable=True)
    ingestion_log: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)
    entities_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = created_at_column()
