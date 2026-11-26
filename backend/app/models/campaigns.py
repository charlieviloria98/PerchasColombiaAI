"""Campañas, productos, promociones y reglas de prioridad."""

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
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UtcDateTime, enum_column
from app.models.enums import CampaignStatus


class Campaign(TimestampMixin, Base):
    __tablename__ = "campaigns"
    __table_args__ = (
        CheckConstraint(
            "ends_on IS NULL OR starts_on IS NULL OR ends_on >= starts_on", name="dates"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[CampaignStatus] = mapped_column(
        enum_column(CampaignStatus, "campaign_status"),
        default=CampaignStatus.BORRADOR,
        nullable=False,
    )
    starts_on: Mapped[date | None] = mapped_column(Date)
    ends_on: Mapped[date | None] = mapped_column(Date)
    drive_folder_id: Mapped[str | None] = mapped_column(String(200))
    priority: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # Fase 6: redes, frecuencia máxima semanal, condiciones autorizadas y carpeta de Drive.
    platforms: Mapped[list[str] | None] = mapped_column(JSON)
    max_per_week: Mapped[int | None] = mapped_column(Integer)
    authorized_conditions: Mapped[str | None] = mapped_column(Text)
    drive_folder_path: Mapped[str | None] = mapped_column(String(300))

    products: Mapped[list[CampaignProduct]] = relationship(
        back_populates="campaign", cascade="all, delete-orphan"
    )


class CampaignProduct(TimestampMixin, Base):
    __tablename__ = "campaign_products"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    campaign_id: Mapped[int] = mapped_column(
        ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    media_id: Mapped[int | None] = mapped_column(ForeignKey("media_files.id"))
    category_id: Mapped[int | None] = mapped_column(ForeignKey("content_categories.id"))
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    campaign: Mapped[Campaign] = relationship(back_populates="products")


class Promotion(TimestampMixin, Base):
    """Promoción con condiciones autorizadas y vigencia; nunca se publica vencida."""

    __tablename__ = "promotions"
    __table_args__ = (CheckConstraint("valid_to >= valid_from", name="validity"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    campaign_id: Mapped[int | None] = mapped_column(
        ForeignKey("campaigns.id", ondelete="SET NULL"), index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    authorized_conditions: Mapped[str] = mapped_column(Text, nullable=False)
    valid_from: Mapped[datetime] = mapped_column(UtcDateTime, nullable=False)
    valid_to: Mapped[datetime] = mapped_column(UtcDateTime, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class PriorityRule(TimestampMixin, Base):
    """Regla de prioridad: protegida o ajustable por la IA dentro de límites."""

    __tablename__ = "priority_rules"
    __table_args__ = (
        CheckConstraint("min_weight <= weight AND weight <= max_weight", name="weight_bounds"),
        CheckConstraint("NOT (protected AND ai_adjustable)", name="protected_not_adjustable"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(150), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    category_id: Mapped[int | None] = mapped_column(ForeignKey("content_categories.id"))
    protected: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ai_adjustable: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    weight: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    min_weight: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    max_weight: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    params: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
