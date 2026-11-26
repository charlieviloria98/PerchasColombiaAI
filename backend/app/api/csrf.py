"""GET /api/csrf: entrega el token CSRF de la sesión del proceso."""

from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel

router = APIRouter(prefix="/api", tags=["seguridad"])


class CsrfResponse(BaseModel):
    csrf_token: str
    header: str = "X-CSRF-Token"


@router.get("/csrf", response_model=CsrfResponse)
def get_csrf_token(request: Request) -> CsrfResponse:
    return CsrfResponse(csrf_token=request.app.state.csrf_token)
