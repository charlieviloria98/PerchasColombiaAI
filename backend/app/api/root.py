"""Página raíz provisional (el panel React llega en la Fase 7). Exige sesión (middleware)."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router = APIRouter(tags=["panel"])

_PLACEHOLDER = (
    '<!doctype html><html lang="es"><head><meta charset="utf-8">'
    "<title>Perchas Colombia AI</title></head><body>"
    "<h1>Perchas Colombia AI</h1><p>Sesión iniciada. El panel estará disponible "
    "en la Fase 7.</p></body></html>"
)


@router.get("/", include_in_schema=False, response_class=HTMLResponse)
def root() -> HTMLResponse:
    return HTMLResponse(_PLACEHOLDER)
