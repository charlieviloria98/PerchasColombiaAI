"""GET /bootstrap?t=<token>: canjea el token de arranque por la cookie de sesión (ADR-016).

El token es de un solo uso y caduca a los 120 s. La respuesta es una redirección 303 a ``/``
con la cookie ``HttpOnly; SameSite=Strict; Path=/`` (sin ``Secure``: es http en loopback).
Cualquier fallo responde igual (401 uniforme) para no dar pistas.

ADR-018 / B-01: la respuesta lleva ``Cache-Control: no-store`` (la añade el middleware) y una
petición que el navegador marca como *cross-site* (``Sec-Fetch-Site`` distinto de ``none`` y
``same-origin``) se rechaza SIN tocar el token: ni lo canjea ni cuenta como intento fallido,
de modo que una web no puede quemarlo con ``<img src=".../bootstrap?t=x">``. El lanzador abre
la URL como navegación directa (``Sec-Fetch-Site: none``).
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response

from app.core.errors import error_body
from app.core.session import SESSION_COOKIE_NAME, BootstrapTokenStore, SessionStore

router = APIRouter(tags=["seguridad"])

_TRUSTED_FETCH_SITES = frozenset({"none", "same-origin"})

INVALID_LINK_MESSAGE = (
    "El enlace de arranque no es válido o ya se usó. Abre Perchas desde el acceso directo "
    "del escritorio."
)


@router.get("/bootstrap", include_in_schema=False)
def redeem_bootstrap_token(request: Request, t: str | None = None) -> Response:
    bootstrap: BootstrapTokenStore = request.app.state.bootstrap
    sessions: SessionStore = request.app.state.sessions
    fetch_site = request.headers.get("sec-fetch-site")
    if fetch_site is not None and fetch_site.strip().lower() not in _TRUSTED_FETCH_SITES:
        return JSONResponse(
            error_body("token_arranque_invalido", INVALID_LINK_MESSAGE), status_code=401
        )
    if not bootstrap.redeem(t):
        return JSONResponse(
            error_body("token_arranque_invalido", INVALID_LINK_MESSAGE), status_code=401
        )
    response = RedirectResponse("/", status_code=303)
    response.set_cookie(
        SESSION_COOKIE_NAME,
        sessions.create(),
        max_age=sessions.max_age_seconds,
        path="/",
        httponly=True,
        samesite="strict",
        secure=False,  # http en loopback
    )
    return response
