"""Planificación y publicación: franjas, posts, destinos por plataforma, cola de jobs."""

from __future__ import annotations

import uuid
from datetime import datetime, time
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Time,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UtcDateTime, enum_column, utcnow
from app.models.enums import JobType, Platform, PublishStatus


class ScheduleSlot(TimestampMixin, Base):
    """Franja de publicación diaria (hora local de la zona indicada)."""

    __tablename__ = "schedule_slots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    time_of_day: Mapped[time] = mapped_column(Time, nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), default="America/Bogota", nullable=False)
    weekdays: Mapped[list[int]] = mapped_column(
        JSON, nullable=False, default=lambda: [0, 1, 2, 3, 4, 5, 6]
    )
    platform: Mapped[Platform | None] = mapped_column(enum_column(Platform, "platform"))
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Post(TimestampMixin, Base):
    """Contenido original: un medio + textos. Se publica en uno o más destinos."""

    __tablename__ = "posts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    media_id: Mapped[int | None] = mapped_column(ForeignKey("media_files.id"), index=True)
    campaign_id: Mapped[int | None] = mapped_column(ForeignKey("campaigns.id"), index=True)
    promotion_id: Mapped[int | None] = mapped_column(ForeignKey("promotions.id"))
    category_id: Mapped[int | None] = mapped_column(ForeignKey("content_categories.id"))
    caption: Mapped[str | None] = mapped_column(Text)
    hashtags: Mapped[list[str] | None] = mapped_column(JSON)
    extra: Mapped[dict[str, Any] | None] = mapped_column(JSON)

    targets: Mapped[list[PostTarget]] = relationship(
        back_populates="post", cascade="all, delete-orphan"
    )


class PostTarget(TimestampMixin, Base):
    """Post x plataforma: estado, id externo y error."""

    __tablename__ = "post_targets"
    __table_args__ = (UniqueConstraint("post_id", "platform"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    post_id: Mapped[int] = mapped_column(ForeignKey("posts.id", ondelete="CASCADE"), nullable=False)
    platform: Mapped[Platform] = mapped_column(enum_column(Platform, "platform"), nullable=False)
    account_id: Mapped[int | None] = mapped_column(ForeignKey("platform_accounts.id"))
    slot_id: Mapped[int | None] = mapped_column(ForeignKey("schedule_slots.id"))
    status: Mapped[PublishStatus] = mapped_column(
        enum_column(PublishStatus, "post_target_status"),
        default=PublishStatus.PENDIENTE,
        nullable=False,
        index=True,
    )
    scheduled_for: Mapped[datetime | None] = mapped_column(UtcDateTime, index=True)
    published_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    external_id: Mapped[str | None] = mapped_column(String(200))
    error_code: Mapped[str | None] = mapped_column(String(100))
    error_message: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    post: Mapped[Post] = relationship(back_populates="targets")


def _new_uuid() -> str:
    return str(uuid.uuid4())


class Job(TimestampMixin, Base):
    """Cola persistente de trabajos."""

    __tablename__ = "jobs"
    __table_args__ = (
        Index("ix_jobs_status_run_at", "status", "run_at"),
        CheckConstraint("attempts >= 0", name="attempts_nonneg"),
        # A-01: como máximo UN trabajo de publicación activo por destino.
        Index(
            "uq_jobs_publicar_activo_por_destino",
            "post_target_id",
            unique=True,
            sqlite_where=text(
                "job_type = 'PUBLICAR' AND post_target_id IS NOT NULL AND status IN "
                "('PENDIENTE', 'PENDIENTE_APROBACION', 'PROGRAMADO', 'PROCESANDO', 'REPROGRAMADO')"
            ),
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    job_type: Mapped[JobType] = mapped_column(enum_column(JobType, "job_type"), nullable=False)
    status: Mapped[PublishStatus] = mapped_column(
        enum_column(PublishStatus, "job_status"), default=PublishStatus.PENDIENTE, nullable=False
    )
    idempotency_key: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    run_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(UtcDateTime)
    locked_by: Mapped[str | None] = mapped_column(String(100))
    post_target_id: Mapped[int | None] = mapped_column(
        ForeignKey("post_targets.id", ondelete="SET NULL"), index=True
    )
    payload: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    last_error: Mapped[str | None] = mapped_column(Text)

    events: Mapped[list[JobEvent]] = relationship(
        back_populates="job", cascade="all, delete-orphan"
    )


class JobEvent(Base):
    """Evento inmutable de un job, encadenado por hash (SHA-256)."""

    __tablename__ = "job_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[str] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, nullable=False)
    event_type: Mapped[str] = mapped_column(String(60), nullable=False)
    from_status: Mapped[PublishStatus | None] = mapped_column(
        enum_column(PublishStatus, "job_event_from_status")
    )
    to_status: Mapped[PublishStatus | None] = mapped_column(
        enum_column(PublishStatus, "job_event_to_status")
    )
    detail: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    prev_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)

    job: Mapped[Job] = relationship(back_populates="events")
