"""GET /api/health: estado del servicio."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app import __version__
from app.core.clock import Clock, to_local
from app.storage.db import get_session

router = APIRouter(prefix="/api", tags=["salud"])


class DatabaseStatus(BaseModel):
    status: Literal["ok", "error"]
    journal_mode: str | None = None


class MinimalHealthResponse(BaseModel):
    """Respuesta sin sesión: solo indica que el proceso responde (no revela versión ni estado)."""

    status: Literal["ok"] = "ok"


class HealthResponse(BaseModel):
    status: Literal["ok", "degradado"]
    version: str
    server_time: str
    timezone: str
    database: DatabaseStatus


def get_clock(request: Request) -> Clock:
    clock: Clock = request.app.state.clock
    return clock


def _check_database(session: Session) -> DatabaseStatus:
    try:
        session.execute(text("SELECT 1"))
        mode = session.execute(text("PRAGMA journal_mode")).scalar()
        return DatabaseStatus(status="ok", journal_mode=str(mode))
    except Exception:
        return DatabaseStatus(status="error")


@router.get("/health", response_model=HealthResponse | MinimalHealthResponse)
def health(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> HealthResponse | MinimalHealthResponse:
    # F1-04: sin sesión válida solo se confirma que el servicio responde.
    if getattr(request.state, "session_id", None) is None:
        return MinimalHealthResponse()
    tz_name: str = request.app.state.settings.timezone
    db = _check_database(session)
    return HealthResponse(
        status="ok" if db.status == "ok" else "degradado",
        version=__version__,
        server_time=to_local(clock.now(), tz_name).isoformat(),
        timezone=tz_name,
        database=db,
    )
