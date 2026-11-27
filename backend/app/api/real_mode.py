"""``/api/real-mode``: estado del modo real por red y vuelta a simulador (ADR-024).

La API NO puede activar el modo real: solo existe la dirección segura (desactivar). La activación
es un comando local (``python -m app.tools.real_mode activate``) con confirmación escrita.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.health import get_clock
from app.core.clock import Clock
from app.core.errors import NotFoundError
from app.core.real_mode import NETWORKS, RealModeService
from app.core.session import SessionStore
from app.storage.db import get_session

router = APIRouter(prefix="/api/real-mode", tags=["modo-real"])


class NetworkState(BaseModel):
    activo: bool
    activado_en: str | None = None


class RealModeResponse(BaseModel):
    redes: dict[str, NetworkState]


def _service(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> RealModeService:
    return RealModeService(session, clock, getattr(request.app.state, "audit_key", None))


ServiceDep = Annotated[RealModeService, Depends(_service)]


def _response(state: dict[str, dict[str, Any]]) -> RealModeResponse:
    return RealModeResponse(redes={n: NetworkState(**state[n]) for n in NETWORKS})


@router.get("", response_model=RealModeResponse)
def read_real_mode(service: ServiceDep) -> RealModeResponse:
    return _response(service.status())


@router.post("/{red}/deactivate", response_model=RealModeResponse)
def deactivate_real_mode(red: str, request: Request, service: ServiceDep) -> RealModeResponse:
    if red not in NETWORKS:
        raise NotFoundError("Esa red no existe.")
    session_id: str | None = getattr(request.state, "session_id", None)
    session_ref = SessionStore.public_id(session_id) if session_id else None
    service.deactivate(red, actor="panel", extra={"session": session_ref})
    return _response(service.status())
