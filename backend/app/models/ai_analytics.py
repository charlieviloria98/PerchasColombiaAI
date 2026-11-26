"""IA, métricas, competencia, notificaciones, respaldos, presupuesto y calendario."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UtcDateTime, enum_column, utcnow
from app.models.enums import (
    AIGenerationStatus,
    BackupStatus,
    CalendarKind,
    CompetitorSource,
    NotificationLevel,
    Platform,
)


class AIGeneration(TimestampMixin, Base):
    """Registro de cada generación de texto: prompt, datos comerciales usados, modelo y costo."""

    __tablename__ = "ai_generations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    post_id: Mapped[int | None] = mapped_column(
        ForeignKey("posts.id", ondelete="SET NULL"), index=True
    )
    purpose: Mapped[str] = mapped_column(String(60), nullable=False)
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    commercial_data: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    response: Mapped[str | None] = mapped_column(Text)
    status: Mapped[AIGenerationStatus] = mapped_column(
        enum_column(AIGenerationStatus, "ai_generation_status"), nullable=False
    )
    validation_errors: Mapped[list[str] | None] = mapped_column(JSON)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cost_micro_usd: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class AIUsageDaily(TimestampMixin, Base):
    """Uso diario de IA por modelo (para el tope de gasto)."""

    __tablename__ = "ai_usage_daily"
    __table_args__ = (UniqueConstraint("day", "model"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    day: Mapped[date] = mapped_column(Date, nullable=False)
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    requests: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cost_micro_usd: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class Metric(TimestampMixin, Base):
    """Métrica por destino. ``available=False`` significa "no disponible" (nunca se inventa)."""

    __tablename__ = "metrics"
    __table_args__ = (UniqueConstraint("post_target_id", "name", "captured_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    post_target_id: Mapped[int] = mapped_column(
        ForeignKey("post_targets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    platform: Mapped[Platform] = mapped_column(enum_column(Platform, "platform"), nullable=False)
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    value: Mapped[float | None] = mapped_column(Float)
    available: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    captured_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, nullable=False)


class Competitor(TimestampMixin, Base):
    __tablename__ = "competitors"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    platform: Mapped[Platform | None] = mapped_column(enum_column(Platform, "platform"))
    profile_url: Mapped[str | None] = mapped_column(String(500))
    source: Mapped[CompetitorSource] = mapped_column(
        enum_column(CompetitorSource, "competitor_source"),
        default=CompetitorSource.MANUAL,
        nullable=False,
    )
    notes: Mapped[str | None] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Notification(TimestampMixin, Base):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    level: Mapped[NotificationLevel] = mapped_column(
        enum_column(NotificationLevel, "notification_level"),
        default=NotificationLevel.INFO,
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    entity_type: Mapped[str | None] = mapped_column(String(100))
    entity_id: Mapped[str | None] = mapped_column(String(100))
    read_at: Mapped[datetime | None] = mapped_column(UtcDateTime)


class Backup(TimestampMixin, Base):
    """Respaldo (sin secretos) con hash SHA-256 de integridad."""

    __tablename__ = "backups"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    path: Mapped[str] = mapped_column(String(500), nullable=False)
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    sha256: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[BackupStatus] = mapped_column(
        enum_column(BackupStatus, "backup_status"), default=BackupStatus.EN_CURSO, nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    error: Mapped[str | None] = mapped_column(Text)


class AdBudgetWeek(TimestampMixin, Base):
    """Presupuesto semanal de publicidad (pesos colombianos enteros) y gasto registrado."""

    __tablename__ = "ad_budget_weeks"
    __table_args__ = (CheckConstraint("budget_cop >= 0 AND spent_cop >= 0", name="amounts_nonneg"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    week_start: Mapped[date] = mapped_column(Date, unique=True, nullable=False)
    budget_cop: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    spent_cop: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)


class CommercialCalendar(TimestampMixin, Base):
    """Fechas comerciales y festivos de Colombia / Barranquilla."""

    __tablename__ = "commercial_calendar"
    __table_args__ = (UniqueConstraint("day", "name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    day: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    kind: Mapped[CalendarKind] = mapped_column(
        enum_column(CalendarKind, "calendar_kind"), nullable=False
    )
    region: Mapped[str] = mapped_column(String(60), default="CO", nullable=False)
    relevance: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    source: Mapped[str | None] = mapped_column(String(200))
    # Fase 6: regla de cálculo, marca verificada/por confirmar y datos para propuestas.
    event_key: Mapped[str | None] = mapped_column(String(60))
    rule: Mapped[str | None] = mapped_column(String(300))
    verified: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=true(), nullable=False
    )
    suggested_categories: Mapped[list[str] | None] = mapped_column(JSON)
    lead_days: Mapped[int | None] = mapped_column(Integer)
