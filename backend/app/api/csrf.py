"""GET /api/csrf: entrega el token CSRF ligado a la sesión (cookie) de la petición."""

from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel

from app.core.session import SessionStore

router = APIRouter(prefix="/api", tags=["seguridad"])


class CsrfResponse(BaseModel):
    csrf_token: str
    header: str = "X-CSRF-Token"


@router.get("/csrf", response_model=CsrfResponse)
def get_csrf_token(request: Request) -> CsrfResponse:
    sessions: SessionStore = request.app.state.sessions
    return CsrfResponse(csrf_token=sessions.csrf_token_for(request.state.session_id))
