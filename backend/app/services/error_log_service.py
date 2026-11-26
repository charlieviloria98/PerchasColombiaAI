"""Registro de errores comprensibles (``error_log``): qué pasó y qué hacer, sin secretos.

El mensaje y el contexto pasan por el filtro de redacción antes de guardarse (T-11). Los textos
tratan de usted al propietario.
"""

from __future__ import annotations

from typing import Any, Literal

from sqlalchemy.orm import Session

from app.core.clock import Clock
from app.core.logging import redact_text, redact_value
from app.models.audit import ErrorLog

Gravedad = Literal["baja", "media", "alta"]
GRAVEDADES: tuple[str, ...] = ("baja", "media", "alta")
MAX_TECHNICAL_DETAIL = 300


def record_error(
    session: Session,
    clock: Clock,
    *,
    source: str,
    code: str,
    que_paso: str,
    que_hacer: str,
    gravedad: Gravedad = "media",
    job_id: str | None = None,
    reintentable: bool = False,
    detalle_tecnico: str | None = None,
) -> ErrorLog:
    """Guarda un error operativo (el llamador hace commit)."""
    context: dict[str, Any] = {
        "que_paso": redact_text(que_paso),
        "que_hacer": redact_text(que_hacer),
        "gravedad": gravedad,
        "job_id": job_id,
        "reintentable": reintentable,
    }
    if detalle_tecnico:
        context["detalle_tecnico"] = redact_text(detalle_tecnico)[:MAX_TECHNICAL_DETAIL]
    error = ErrorLog(
        created_at=clock.now(),
        source=source[:100],
        code=code[:100],
        message=redact_text(que_paso),
        context=redact_value(context),
        resolved=False,
    )
    session.add(error)
    session.flush()
    return error
