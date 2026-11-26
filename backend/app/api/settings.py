"""GET /api/settings y PUT /api/settings/{clave}: configuración editable (sin secretos)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.api.health import get_clock
from app.core.clock import Clock
from app.core.session import SessionStore
from app.schemas.settings import SettingResponse, SettingsResponse, SettingUpdate
from app.services.settings_service import SettingsService
from app.storage.db import get_session

router = APIRouter(prefix="/api/settings", tags=["configuracion"])


def get_settings_service(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> SettingsService:
    audit_key: bytes | None = getattr(request.app.state, "audit_key", None)
    return SettingsService(session, clock, audit_key)


ServiceDep = Annotated[SettingsService, Depends(get_settings_service)]


@router.get("", response_model=SettingsResponse)
def read_settings(service: ServiceDep) -> SettingsResponse:
    return SettingsResponse(settings=service.get_all())


@router.put("/{clave}", response_model=SettingResponse)
def update_setting(
    clave: str, body: SettingUpdate, request: Request, service: ServiceDep
) -> SettingResponse:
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
