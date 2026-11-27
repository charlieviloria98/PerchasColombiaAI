"""Guarda de las acciones críticas: exige el código (F7-04) cuando el servicio está instalado.

El código llega en el cuerpo (``{"codigo": "123456"}``) o en la cabecera ``X-Confirm-Code`` (forma
del modelo de amenazas). Sin el servicio instalado (``create_app`` sin integración) no cambia
nada, para no alterar el comportamiento de quien no lo usa.
"""

from __future__ import annotations

from fastapi import Request

from app.confirmation.service import ConfirmationService
from app.core.session import SessionStore

CONFIRM_HEADER = "x-confirm-code"


def service_of(request: Request) -> ConfirmationService | None:
    service = getattr(request.app.state, "confirmation", None)
    return service if isinstance(service, ConfirmationService) else None


def require_code(request: Request, action: str, body_code: str | None = None) -> None:
    """428 si falta el código o no es válido para ``action`` (un solo uso, caduca)."""
    service = service_of(request)
    if service is None:
        return
    session_id: str | None = getattr(request.state, "session_id", None)
    ref = SessionStore.public_id(session_id) if session_id else None
    service.require(body_code or request.headers.get(CONFIRM_HEADER), action, session_ref=ref)
