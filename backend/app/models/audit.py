"""Auditoría inmutable (hash encadenado) y registro de errores."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import DDL, JSON, Boolean, Integer, String, Text, event
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UtcDateTime, utcnow

GENESIS_HASH = "0" * 64


class AuditEvent(Base):
    """Evento de auditoría. Solo se inserta: triggers impiden UPDATE y DELETE."""

    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, nullable=False)
    actor: Mapped[str] = mapped_column(String(100), nullable=False)
    action: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    entity_type: Mapped[str | None] = mapped_column(String(100))
    entity_id: Mapped[str | None] = mapped_column(String(100))
    payload: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    prev_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)


# Triggers de inmutabilidad (también los crea la migración inicial).
IMMUTABLE_TRIGGERS_SQL: tuple[str, ...] = tuple(
    f"""CREATE TRIGGER IF NOT EXISTS trg_{table}_no_{op.lower()}
BEFORE {op} ON {table}
BEGIN
    SELECT RAISE(ABORT, '{table} es inmutable: no se permite {op}');
END"""
    for table in ("audit_events", "job_events")
    for op in ("UPDATE", "DELETE")
)

for _sql in IMMUTABLE_TRIGGERS_SQL:
    event.listen(
        Base.metadata,
        "after_create",
        DDL(_sql).execute_if(dialect="sqlite"),  # type: ignore[no-untyped-call]
    )


class ErrorLog(Base):
    """Errores operativos (ya redactados) para mostrar en el panel."""

    __tablename__ = "error_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(
        UtcDateTime, default=utcnow, nullable=False, index=True
    )
    source: Mapped[str] = mapped_column(String(100), nullable=False)
    code: Mapped[str | None] = mapped_column(String(100))
    message: Mapped[str] = mapped_column(Text, nullable=False)
    context: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    resolved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
