"""GET /bootstrap?t=<token>: canjea el token de arranque por la cookie de sesión (ADR-016).

El token es de un solo uso y caduca a los 120 s. La respuesta es una redirección 303 a ``/``
con la cookie ``HttpOnly; SameSite=Strict; Path=/`` (sin ``Secure``: es http en loopback).
Cualquier fallo responde igual (401 uniforme) para no dar pistas.

ADR-018 / B-01: la respuesta lleva ``Cache-Control: no-store`` (la añade el middleware) y una
petición que el navegador marca como *cross-site* (``Sec-Fetch-Site`` distinto de ``none`` y
``same-origin``) se rechaza SIN tocar el token: ni lo canjea ni cuenta como intento fallido,
de modo que una web no puede quemarlo con ``<img src=".../bootstrap?t=x">``. El lanzador abre
la URL como navegación directa (``Sec-Fetch-Site: none``).

Login multicliente: desde que existe el inicio de sesión con Google, este canje es el ACCESO DE
EMERGENCIA local (``Iniciar-Perchas.ps1 -Emergencia``): abre una sesión de administrador sin
Google (quien la usa ya controla la cuenta de Windows, la BD y el keyring) y queda registrado en
la auditoría (``auth.acceso_emergencia``).
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response

from app.core.audit import AuditService
from app.core.errors import error_body
from app.core.session import SESSION_COOKIE_NAME, BootstrapTokenStore, SessionStore

logger = logging.getLogger(__name__)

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
    # M-1: en modo servidor los fallos se cuentan por IP (la de X-Forwarded-For del proxy).
    client = request.client.host if request.client is not None else None
    if not bootstrap.redeem(t, client):
        return JSONResponse(
            error_body("token_arranque_invalido", INVALID_LINK_MESSAGE), status_code=401
        )
    try:
        with request.app.state.session_factory() as db:
            AuditService(db, request.app.state.clock, request.app.state.audit_key).record(
                actor="acceso-local", action="auth.acceso_emergencia", entity_type="sesion"
            )
            db.commit()
    except Exception:
        # El acceso de emergencia no puede fallar por una BD ocupada; queda en el log.
        logger.warning("No se pudo auditar el acceso de emergencia (se permite igualmente)")
    response = RedirectResponse("/", status_code=303)
    response.set_cookie(
        SESSION_COOKIE_NAME,
        sessions.create(),
        max_age=sessions.max_age_seconds,
        path="/",
        httponly=True,
        samesite="strict",
        # http en loopback; en modo servidor siempre Secure (sin depender de X-Forwarded-Proto).
        secure=request.url.scheme == "https"
        or bool(getattr(getattr(request.app.state, "settings", None), "is_server", False)),
    )
    return response
