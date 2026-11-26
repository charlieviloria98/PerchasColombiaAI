"""Configuración, referencias a secretos y cuentas de plataformas."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UtcDateTime, enum_column
from app.models.enums import AccountStatus, Platform


class Setting(TimestampMixin, Base):
    """Ajustes editables desde el panel (sin secretos)."""

    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[Any] = mapped_column(JSON, nullable=True)
    description: Mapped[str | None] = mapped_column(String(300))


class SecretRef(TimestampMixin, Base):
    """Referencia a un secreto: solo el NOMBRE de la credencial en Windows, nunca el valor."""

    __tablename__ = "secret_refs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(150), unique=True, nullable=False)
    purpose: Mapped[str | None] = mapped_column(String(300))
    last_rotated_at: Mapped[datetime | None] = mapped_column(UtcDateTime)


class PlatformAccount(TimestampMixin, Base):
    """Cuenta conectada (o simulada) de una plataforma."""

    __tablename__ = "platform_accounts"
    __table_args__ = (UniqueConstraint("platform", "external_account_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    platform: Mapped[Platform] = mapped_column(enum_column(Platform, "platform"), nullable=False)
    display_name: Mapped[str] = mapped_column(String(150), nullable=False)
    external_account_id: Mapped[str | None] = mapped_column(String(150))
    secret_ref_id: Mapped[int | None] = mapped_column(ForeignKey("secret_refs.id"))
    status: Mapped[AccountStatus] = mapped_column(
        enum_column(AccountStatus, "account_status"),
        default=AccountStatus.DESCONECTADA,
        nullable=False,
    )
    is_simulator: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    paused: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    extra: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    notes: Mapped[str | None] = mapped_column(Text)

    secret_ref: Mapped[SecretRef | None] = relationship()
