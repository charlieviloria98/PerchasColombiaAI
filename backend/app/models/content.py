"""Inventario de contenido: categorías, archivos multimedia y documento maestro."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UtcDateTime, enum_column
from app.models.enums import MediaStatus, MediaType


class ContentCategory(TimestampMixin, Base):
    __tablename__ = "content_categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    drive_folder_id: Mapped[str | None] = mapped_column(String(200))
    priority: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class MediaFile(TimestampMixin, Base):
    """Archivo del inventario (origen: Google Drive). Los originales nunca se modifican."""

    __tablename__ = "media_files"
    __table_args__ = (CheckConstraint("size_bytes IS NULL OR size_bytes >= 0", name="size_pos"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    drive_file_id: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    md5: Mapped[str | None] = mapped_column(String(32), index=True)
    media_type: Mapped[MediaType] = mapped_column(
        enum_column(MediaType, "media_type"), nullable=False
    )
    mime_type: Mapped[str | None] = mapped_column(String(100))
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    duration_seconds: Mapped[float | None] = mapped_column(Float)
    category_id: Mapped[int | None] = mapped_column(ForeignKey("content_categories.id"))
    status: Mapped[MediaStatus] = mapped_column(
        enum_column(MediaStatus, "media_status"), default=MediaStatus.ACTIVO, nullable=False
    )
    last_used_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    use_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    drive_modified_at: Mapped[datetime | None] = mapped_column(UtcDateTime)

    category: Mapped[ContentCategory | None] = relationship()


class MasterDocVersion(TimestampMixin, Base):
    """Versión leída del documento maestro (hash, contenido validado, válida sí/no)."""

    __tablename__ = "master_doc_versions"
    __table_args__ = (UniqueConstraint("doc_id", "content_hash"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    doc_id: Mapped[str] = mapped_column(String(200), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    is_valid: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    validation_errors: Mapped[list[str] | None] = mapped_column(JSON)
    parsed: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    fetched_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
