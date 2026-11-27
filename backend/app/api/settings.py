"""GET /api/settings y PUT /api/settings/{clave}: configuración editable (sin secretos)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app import __version__
from app.api.health import get_clock
from app.confirmation.guard import require_code
from app.core.clock import Clock
from app.core.config import TIMEZONE
from app.core.session import SessionStore
from app.schemas.settings import SettingResponse, SettingsResponse, SettingUpdate
from app.services.settings_service import SettingsService
from app.storage.db import get_session

router = APIRouter(prefix="/api/settings", tags=["configuracion"])

#: Claves cuyo cambio exige el código de confirmación (F7-04).
CODE_BY_KEY = {"limites": "cambiar_limites", "horarios": "cambiar_horarios"}


def get_settings_service(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> SettingsService:
    audit_key: bytes | None = getattr(request.app.state, "audit_key", None)
    return SettingsService(session, clock, audit_key)


ServiceDep = Annotated[SettingsService, Depends(get_settings_service)]


def _last_backup(request: Request) -> str | None:
    """Fecha del último respaldo completado (``None`` si no hay respaldos o falta la analítica)."""
    if getattr(request.app.state, "analytics", None) is None:
        return None
    from app.analytics.runtime import build_backup_service

    session_id: str | None = getattr(request.state, "session_id", None)
    ref = SessionStore.public_id(session_id) if session_id else None
    return build_backup_service(request, ref).last_backup_at()


@router.get("", response_model=SettingsResponse)
def read_settings(request: Request, service: ServiceDep) -> SettingsResponse:
    values = service.get_all()
    return SettingsResponse(
        settings=values,
        modo_real=request.app.state.automation.config.real_mode(None),  # alguna red (ADR-024)
        zona_horaria=TIMEZONE,
        version=__version__,
        ultimo_respaldo=_last_backup(request),  # P-26
    )


@router.put("/{clave}", response_model=SettingResponse)
def update_setting(
    clave: str, body: SettingUpdate, request: Request, service: ServiceDep
) -> SettingResponse:
    if clave in CODE_BY_KEY:
        require_code(request, CODE_BY_KEY[clave], body.codigo)  # F7-04
    session_id: str | None = getattr(request.state, "session_id", None)
    session_ref = SessionStore.public_id(session_id) if session_id else None
    value = service.set(
        clave,
        body.valor,
        actor="panel",
        session_ref=session_ref,
        client_ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    return SettingResponse(clave=clave, valor=value)
