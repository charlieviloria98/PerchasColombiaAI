"""Inicio y cierre de sesión con Google, identidad de la sesión y cliente activo.

- ``GET /login``: pantalla de inicio de sesión (sin sesión). Con sesión válida, va al panel.
- ``GET /auth/login.css``: su hoja de estilos; ``GET /auth/fonts/{archivo}``: sus fuentes.
- ``GET /api/auth/google/start``: crea el flujo (``state`` + ``nonce`` + PKCE, ligado al navegador
  con la cookie ``perchas_login``) y redirige a Google.
- ``GET /api/auth/google/callback``: Google vuelve aquí; se canjea el código, se valida la
  identidad y se abre la sesión. La cookie de sesión es ``SameSite=Strict`` y no viajaría en la
  redirección que viene de Google, así que se continúa con una página del mismo origen que
  recarga ``/`` (igual que la conexión de Drive).
- ``GET /api/auth/me``, ``POST /api/auth/logout`` y ``POST /api/auth/cliente-activo``.
"""

from __future__ import annotations

import logging
import secrets
from collections.abc import Callable
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Path, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from pydantic import BaseModel, Field

from app.auth.accounts import AccountsService
from app.auth.google_login import (
    CALLBACK_PATH,
    FLOW_COOKIE_NAME,
    FLOW_COOKIE_PATH,
    FLOW_TTL,
    LoginFlowStore,
    LoginRejectedError,
    build_login_url,
    exchange_code_for_claims,
)
from app.auth.login_page import login_css, login_font, render_login_page
from app.core.audit import AuditService
from app.core.errors import ForbiddenError, NotFoundError
from app.core.http import SafeHttpClient
from app.core.secrets import SecretStore
from app.core.session import SESSION_COOKIE_NAME, Identity, SessionStore
from app.integrations.google.constants import (
    GOOGLE_API_HOSTS,
    SECRET_CLIENT_ID,
    SECRET_CLIENT_SECRET,
)
from app.models.accounts import ESTADO_ACTIVO, ESTADO_SUSPENDIDO

logger = logging.getLogger(__name__)

router = APIRouter(tags=["sesion"])

_NO_STORE = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}


def default_login_http() -> SafeHttpClient:
    return SafeHttpClient(GOOGLE_API_HOSTS)


# ------------------------------------------------------------------------------ utilidades
def _accounts(request: Request) -> AccountsService:
    service: AccountsService = request.app.state.accounts
    return service


def _sessions(request: Request) -> SessionStore:
    sessions: SessionStore = request.app.state.sessions
    return sessions


def _secure(request: Request) -> bool:
    settings = getattr(request.app.state, "settings", None)
    # En modo servidor siempre Secure, sin depender de la cabecera X-Forwarded-Proto.
    return request.url.scheme == "https" or bool(getattr(settings, "is_server", False))


def _to_login(error: str | None = None) -> RedirectResponse:
    target = "/login" if error is None else f"/login?error={quote(error, safe='')}"
    return RedirectResponse(target, status_code=303, headers=_NO_STORE)


def _credentials(request: Request) -> tuple[str, str] | None:
    store: SecretStore | None = request.app.state.secret_store
    if store is None:
        return None
    client_id = store.get(SECRET_CLIENT_ID)
    client_secret = store.get(SECRET_CLIENT_SECRET)
    if not client_id or not client_secret:
        return None
    return client_id, client_secret


def _redirect_uri(request: Request) -> str:
    settings = getattr(request.app.state, "settings", None)
    if settings is not None and settings.is_server:
        # Etapa 3: siempre la URL pública registrada en Google (también detrás de Vercel).
        return f"{settings.public_base_url}{CALLBACK_PATH}"
    # El Host ya pasó la lista blanca del middleware (anti DNS-rebinding).
    return f"{request.url.scheme}://{request.headers['host']}{CALLBACK_PATH}"


def _current(request: Request) -> tuple[Identity, int | None]:
    identity: Identity | None = getattr(request.state, "identity", None)
    if identity is None:
        raise ForbiddenError()
    return identity, getattr(request.state, "active_client_id", None)


def _actor(identity: Identity) -> str:
    return f"usuario:{identity.user_id}" if identity.user_id is not None else "acceso-local"


# ------------------------------------------------------------------------------ pantalla
@router.get("/login", include_in_schema=False)
def login_page(
    request: Request, error: Annotated[str | None, Query(max_length=40)] = None
) -> Response:
    cookie = request.cookies.get(SESSION_COOKIE_NAME)
    if error is None and _sessions(request).identity_of(cookie) is not None:
        return RedirectResponse("/", status_code=303, headers=_NO_STORE)
    return HTMLResponse(render_login_page(error), headers=_NO_STORE)


@router.get("/auth/login.css", include_in_schema=False)
def login_stylesheet() -> Response:
    return Response(login_css(), media_type="text/css", headers={"Cache-Control": "no-cache"})


@router.get("/auth/fonts/{archivo}", include_in_schema=False)
def login_font_file(archivo: Annotated[str, Path(max_length=64)]) -> Response:
    """Fuentes de la pantalla de login. Solo nombres EXACTOS de la lista blanca (sin rutas)."""
    data = login_font(archivo)
    if data is None:
        raise NotFoundError("No existe ese archivo.")
    return Response(
        data,
        media_type="font/woff2",
        headers={"Cache-Control": "public, max-age=31536000, immutable"},
    )


# ------------------------------------------------------------------------------ Google
@router.get("/api/auth/google/start", include_in_schema=False)
def google_start(request: Request) -> Response:
    # Solo desde la propia pantalla de login o tecleando la dirección: otra página web no puede
    # lanzar flujos en masa (expulsaría el flujo legítimo) ni pisar la cookie del flujo.
    fetch_site = request.headers.get("sec-fetch-site")
    if fetch_site is not None and fetch_site not in {"same-origin", "none"}:
        return _to_login("enlace_invalido")
    creds = _credentials(request)
    if creds is None:
        return _to_login("no_configurado")
    flows: LoginFlowStore = request.app.state.login_flows
    binding = secrets.token_urlsafe(32)
    redirect_uri = _redirect_uri(request)
    state, challenge, nonce = flows.create(binding, redirect_uri)
    url = build_login_url(
        client_id=creds[0], redirect_uri=redirect_uri, state=state, challenge=challenge, nonce=nonce
    )
    response = RedirectResponse(url, status_code=303, headers=_NO_STORE)
    response.set_cookie(
        FLOW_COOKIE_NAME,
        binding,
        max_age=int(FLOW_TTL.total_seconds()),
        path=FLOW_COOKIE_PATH,
        httponly=True,
        samesite="lax",  # debe viajar en la navegación de vuelta desde Google
        secure=_secure(request),
    )
    return response


def _clear_flow_cookie(response: Response, request: Request) -> None:
    response.delete_cookie(
        FLOW_COOKIE_NAME,
        path=FLOW_COOKIE_PATH,
        httponly=True,
        samesite="lax",
        secure=_secure(request),
    )


@router.get("/api/auth/google/callback", include_in_schema=False)
async def google_callback(
    request: Request,
    state: Annotated[str | None, Query(max_length=512)] = None,
    code: Annotated[str | None, Query(max_length=2048)] = None,
    error: Annotated[str | None, Query(max_length=200)] = None,
) -> Response:
    flows: LoginFlowStore = request.app.state.login_flows
    binding = request.cookies.get(FLOW_COOKIE_NAME)
    try:
        flow = flows.consume(state, binding)  # se quema también si Google devolvió un error
        if error or not code:
            raise LoginRejectedError("cancelado")
        creds = _credentials(request)
        if creds is None:
            raise LoginRejectedError("no_configurado")
        http_factory: Callable[[], SafeHttpClient] = request.app.state.login_http_factory
        http = http_factory()
        try:
            claims = await exchange_code_for_claims(
                http,
                client_id=creds[0],
                client_secret=creds[1],
                code=code,
                flow=flow,
                clock=request.app.state.clock,
            )
        finally:
            await http.aclose()
        accounts = _accounts(request)
        identity = accounts.resolve_login(claims)
    except LoginRejectedError as exc:
        response: Response = _to_login(exc.code)
        _clear_flow_cookie(response, request)
        return response
    except Exception:
        logger.exception("Fallo inesperado en el inicio de sesión con Google")
        response = _to_login("google_rechazo")
        _clear_flow_cookie(response, request)
        return response

    sessions = _sessions(request)
    active = accounts.default_client_for_admin() if identity.is_admin else identity.cliente_id
    session_id = sessions.create(identity, active_client_id=active)
    body = (
        '<!doctype html><html lang="es"><head><meta charset="utf-8">'
        '<meta http-equiv="refresh" content="0;url=/">'
        "<title>Entrando… · REDXORIA</title></head><body><p>Entrando a REDXORIA…</p></body></html>"
    )
    response = HTMLResponse(body, headers=_NO_STORE)
    response.set_cookie(
        SESSION_COOKIE_NAME,
        session_id,
        max_age=sessions.max_age_seconds,
        path="/",
        httponly=True,
        samesite="strict",
        secure=_secure(request),
    )
    _clear_flow_cookie(response, request)
    return response


# ------------------------------------------------------------------------------ sesión
class UsuarioSesion(BaseModel):
    correo: str
    nombre: str | None
    rol: str


class ClienteSesion(BaseModel):
    id: int
    nombre: str
    estado: str
    operativo: bool
    #: Motivo de la suspensión del cliente de ESTA sesión (pantalla «Cuenta suspendida»).
    motivo: str | None = None


class SesionOut(BaseModel):
    usuario: UsuarioSesion
    emergencia: bool
    cliente_activo: ClienteSesion | None


def _session_out(request: Request, identity: Identity, active: int | None) -> SesionOut:
    accounts = _accounts(request)
    client_out: ClienteSesion | None = None
    if active is not None:
        client = accounts.client(active)
        if client is not None:
            client_out = ClienteSesion(
                id=client.id,
                nombre=client.nombre,
                estado=client.estado,
                operativo=accounts.is_operational(client.id),
                motivo=(client.motivo_suspension if client.estado == ESTADO_SUSPENDIDO else None),
            )
    return SesionOut(
        usuario=UsuarioSesion(correo=identity.correo, nombre=identity.nombre, rol=identity.rol),
        emergencia=identity.user_id is None,
        cliente_activo=client_out,
    )


@router.get("/api/auth/me", response_model=SesionOut)
def me(request: Request) -> SesionOut:
    identity, active = _current(request)
    return _session_out(request, identity, active)


class LogoutOut(BaseModel):
    ok: bool = True
    destino: str = "/login?error=sesion_cerrada"


@router.post("/api/auth/logout", response_model=LogoutOut)
def logout(request: Request, response: Response) -> LogoutOut:
    identity, _ = _current(request)
    session_id: str | None = getattr(request.state, "session_id", None)
    _sessions(request).revoke(session_id)
    with request.app.state.session_factory() as db:
        AuditService(db, request.app.state.clock, request.app.state.audit_key).record(
            actor=_actor(identity),
            action="auth.logout",
            entity_type="usuario",
            entity_id=str(identity.user_id or "-"),
        )
        db.commit()
    response.delete_cookie(
        SESSION_COOKIE_NAME, path="/", httponly=True, samesite="strict", secure=_secure(request)
    )
    return LogoutOut()


class ClienteActivoIn(BaseModel):
    cliente_id: int | None = Field(default=None, ge=1)


@router.post("/api/auth/cliente-activo", response_model=SesionOut)
def set_active_client(body: ClienteActivoIn, request: Request) -> SesionOut:
    """El ADMINISTRADOR elige qué cliente ver («Entrar al panel de…»). ``None``: ninguno."""
    identity, _ = _current(request)
    if not identity.is_admin or not _accounts(request).identity_is_superadmin(identity):
        raise ForbiddenError("Solo el administrador puede cambiar de cliente.")
    if body.cliente_id is not None:
        client = _accounts(request).client(body.cliente_id)
        if client is None:
            raise NotFoundError("No existe ese cliente.")
        if client.estado != ESTADO_ACTIVO:
            raise ForbiddenError("Ese cliente está suspendido. Actívelo primero.")
    session_id: str = request.state.session_id
    _sessions(request).set_active_client(session_id, body.cliente_id)
    with request.app.state.session_factory() as db:
        AuditService(db, request.app.state.clock, request.app.state.audit_key).record(
            actor=_actor(identity),
            action="auth.ver_cliente",
            entity_type="cliente",
            entity_id=str(body.cliente_id or "-"),
        )
        db.commit()
    return _session_out(request, identity, body.cliente_id)
