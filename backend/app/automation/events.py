"""Eventos de trabajo encadenados por hash (``job_events``, T-45).

``hash_i = HMAC-SHA256(k_audit, hash_{i-1} || json_canonico(evento_i))`` (o SHA-256 simple si no
hay clave). La tabla es de solo inserción (triggers); ``verify_job_events_chain`` detecta
manipulaciones hechas saltándose los triggers. Todas las funciones esperan una sesión que YA
tiene el candado de escritura (``write_session``).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import ChainVerification, compute_hash
from app.core.clock import Clock
from app.core.logging import redact_value
from app.models.audit import GENESIS_HASH
from app.models.enums import PublishStatus
from app.models.publishing import JobEvent


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="microseconds")


def _body(event: JobEvent) -> dict[str, Any]:
    return {
        "job_id": event.job_id,
        "created_at": _iso(event.created_at),
        "event_type": event.event_type,
        "from_status": event.from_status.value if event.from_status else None,
        "to_status": event.to_status.value if event.to_status else None,
        "detail": event.detail,
    }


def append_job_event(
    session: Session,
    *,
    job_id: str,
    event_type: str,
    clock: Clock,
    hmac_key: bytes | None,
    from_status: PublishStatus | None = None,
    to_status: PublishStatus | None = None,
    detail: dict[str, Any] | None = None,
) -> JobEvent:
    """Añade un evento al final de la cadena (el detalle se redacta: sin secretos)."""
    last_hash = session.scalars(select(JobEvent.hash).order_by(JobEvent.id.desc()).limit(1)).first()
    clean_detail = redact_value(detail) if detail is not None else None
    event = JobEvent(
        job_id=job_id,
        created_at=clock.now(),
        event_type=event_type,
        from_status=from_status,
        to_status=to_status,
        detail=clean_detail,
        prev_hash=last_hash or GENESIS_HASH,
        hash="",
    )
    event.hash = compute_hash(event.prev_hash, _body(event), hmac_key)
    session.add(event)
    session.flush()
    return event


def verify_job_events_chain(session: Session, hmac_key: bytes | None = None) -> ChainVerification:
    """Recorre ``job_events`` completo; señala el ID exacto donde se rompe la cadena."""
    expected_prev = GENESIS_HASH
    checked = 0
    for event in session.scalars(select(JobEvent).order_by(JobEvent.id)):
        if event.prev_hash != expected_prev:
            return ChainVerification(
                False, checked, event.id, "Eslabón faltante o cadena rota (prev_hash no coincide)"
            )
        if compute_hash(event.prev_hash, _body(event), hmac_key) != event.hash:
            return ChainVerification(False, checked, event.id, "Contenido alterado (hash inválido)")
        expected_prev = event.hash
        checked += 1
    return ChainVerification(True, checked)
