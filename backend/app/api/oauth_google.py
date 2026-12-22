"""``/api/oauth/google/*``: conexión de Google (OAuth de escritorio con PKCE S256, F3-01/02/04/05).

Registrar este router en ``create_app`` (ver ``docs/integracion-google.md``). El callback devuelve
HTML mínimo con ``Cache-Control: no-store`` y ``Referrer-Policy: no-referrer`` y NO incluye el
código de autorización. Ninguna respuesta contiene tokens ni secretos.
"""

from __future__ import annotations

import contextlib
import html
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse

from app.confirmation.guard import require_code
from app.core.authz import ADMIN_ONLY_MESSAGE
from app.core.errors import AppError, ForbiddenError
from app.core.session import Identity, SessionStore
from app.integrations.google.oauth_service import GoogleOAuthService
from app.integrations.google.runtime import GoogleRuntime, get_google_runtime
from app.schemas.oauth_google import (
    CalendarStatusOut,
    CalendarToggleIn,
    GoogleCredentialsIn,
    GoogleCredentialsOut,
    GoogleDisconnectIn,
    GoogleDisconnectOut,
    GoogleStartOut,
    GoogleStatusOut,
)
from app.services.calendar_sync import CalendarSyncService

router = APIRouter(prefix="/api/oauth/google", tags=["google"])
#: REDXORIA: el ID y el secreto de la app OAuth son de TODA la plataforma (también sirven al inicio
#: de sesión). El Panel de negocios los guarda por aquí: ``/api/admin/`` siempre lo atiende la
#: instancia de la plataforma, aunque el superadministrador esté viendo el panel de un negocio.
admin_router = APIRouter(prefix="/api/admin/google", tags=["administracion"])

RuntimeDep = Annotated[GoogleRuntime, Depends(get_google_runtime)]
_PAGE_HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


def _session_ref(request: Request) -> str | None:
    session_id: str | None = getattr(request.state, "session_id", None)
    return SessionStore.public_id(session_id) if session_id else None


def _page(title: str, message: str, status: int, *, refresh_to: str | None = None) -> HTMLResponse:
    refresh = (
        f'<meta http-equiv="refresh" content="0;url={html.escape(refresh_to)}">'
        if refresh_to
        else ""
    )
    body = (
        '<!doctype html><html lang="es"><head><meta charset="utf-8">'
        f"{refresh}<title>{html.escape(title)}</title></head><body>"
        f"<h1>{html.escape(title)}</h1><p>{html.escape(message)}</p></body></html>"
    )
    return HTMLResponse(body, status_code=status, headers=_PAGE_HEADERS)


CREDENTIALS_LOCKED_MESSAGE = (
    "El inicio de sesión con Google ya está configurado: solo el administrador de REDXORIA, "
    "entrando con su cuenta de Google, puede cambiar o borrar el ID y el secreto."
)


def require_platform_credentials_admin(request: Request, runtime: GoogleRuntime) -> None:
    """Solo el superadministrador guarda o borra el ID y el secreto de Google (403 si no).

    Acceso de emergencia (``user_id`` ``None``, sin Google): puede guardarlos SOLO mientras aún
    no hay credenciales, porque sin ellas nadie puede entrar con Google (primer arranque). Una
    vez guardadas, cambiarlas o borrarlas exige al superadministrador con su cuenta de Google.
    Sin almacén de sesiones (apps de prueba sin inicio de sesión) no hay identidad que comprobar.
    """
    identity: Identity | None = getattr(request.state, "identity", None)
    if identity is None:
        if getattr(request.app.state, "sessions", None) is None:
            return
        raise ForbiddenError(ADMIN_ONLY_MESSAGE)
    if not identity.is_admin:
        raise ForbiddenError(ADMIN_ONLY_MESSAGE)
    if identity.user_id is None:
        if runtime.auth.has_credentials():
            raise ForbiddenError(CREDENTIALS_LOCKED_MESSAGE)
        return
    accounts = getattr(request.app.state, "accounts", None)
    if accounts is not None and not accounts.identity_is_superadmin(identity):
        raise ForbiddenError(ADMIN_ONLY_MESSAGE)


@router.post("/credentials", response_model=GoogleCredentialsOut)
@admin_router.post("/credentials", response_model=GoogleCredentialsOut)
def save_credentials(
    body: GoogleCredentialsIn, request: Request, runtime: RuntimeDep
) -> GoogleCredentialsOut:
    """Guarda el ID y el secreto del cliente en el SecretStore. Nunca se devuelven."""
    require_platform_credentials_admin(request, runtime)  # antes de gastar el código
    require_code(request, "guardar_credenciales", body.codigo)  # F-10 / F7-04
    GoogleOAuthService(runtime).save_credentials(
        body.client_id,
        body.client_secret.get_secret_value(),
        actor="panel",
        session_ref=_session_ref(request),
    )
    return GoogleCredentialsOut(configurada=True)


@router.get("/start", response_model=GoogleStartOut)
def start(
    request: Request,
    runtime: RuntimeDep,
    calendar: Annotated[bool, Query(description="Conectar también Google Calendar")] = False,
) -> GoogleStartOut:
    result = GoogleOAuthService(runtime).start(session_ref=_session_ref(request), calendar=calendar)
    return GoogleStartOut(url=result.url, expira_en_segundos=result.expires_in_seconds)


@router.get("/callback", response_class=HTMLResponse)
async def callback(
    request: Request,
    runtime: RuntimeDep,
    state: Annotated[str | None, Query(max_length=512)] = None,
    code: Annotated[str | None, Query(max_length=2048)] = None,
    error: Annotated[str | None, Query(max_length=200)] = None,
) -> HTMLResponse:
    service = GoogleOAuthService(runtime)
    session_ref = _session_ref(request)
    if error or not code or not state:
        with contextlib.suppress(AppError):  # se quema el state si venía uno válido
            runtime.oauth_states.consume(state, session_ref)
        return _page(
            "Conexión cancelada",
            "Google no completó la conexión. Vuelva al panel e inténtelo de nuevo.",
            400,
        )
    if session_ref is None:
        # La cookie de sesión es SameSite=Strict y no viaja en la redirección desde Google:
        # se guarda el código y se continúa con una navegación del mismo origen (/complete).
        if not service.park_code(state, code):
            return _page(
                "Conexión no válida",
                "El enlace no es válido, ya se usó o caducó. Inicie de nuevo desde el panel.",
                400,
            )
        return _page(
            "Continuando...",
            "Un momento, terminando la conexión con Google.",
            200,
            refresh_to=f"/api/oauth/google/complete?state={quote(state, safe='')}",
        )
    return await _finish(service, state=state, code=code, session_ref=session_ref)


@router.get("/complete", response_class=HTMLResponse, include_in_schema=False)
async def complete(
    request: Request,
    runtime: RuntimeDep,
    state: Annotated[str | None, Query(max_length=512)] = None,
) -> HTMLResponse:
    return await _finish(
        GoogleOAuthService(runtime), state=state, code=None, session_ref=_session_ref(request)
    )


async def _finish(
    service: GoogleOAuthService, *, state: str | None, code: str | None, session_ref: str | None
) -> HTMLResponse:
    try:
        status = await service.complete(state=state, code=code, session_ref=session_ref)
    except AppError as exc:
        return _page("No se pudo conectar", exc.message, 400 if exc.status_code < 500 else 502)
    if status["estado"] == "parcial":
        return _page(
            "Google conectado con permisos parciales",
            "Algunas funciones no estarán disponibles. Puede cerrar esta pestaña y revisar "
            "el estado en el panel.",
            200,
        )
    return _page(
        "Google quedó conectado", "Puede cerrar esta pestaña y volver al panel de Perchas.", 200
    )


@router.get("/status", response_model=GoogleStatusOut)
@admin_router.get("/status", response_model=GoogleStatusOut)
def status(runtime: RuntimeDep) -> GoogleStatusOut:
    return GoogleStatusOut.model_validate(GoogleOAuthService(runtime).status())


@router.post("/disconnect", response_model=GoogleDisconnectOut)
async def disconnect(
    request: Request, runtime: RuntimeDep, body: GoogleDisconnectIn | None = None
) -> GoogleDisconnectOut:
    """Revoca el token en Google y borra el keyring aunque la revocación remota falle (F3-04)."""
    if body and body.borrar_credenciales:
        require_platform_credentials_admin(request, runtime)
    require_code(request, "desconectar_cuenta", body.codigo if body else None)  # F7-04
    result = await GoogleOAuthService(runtime).disconnect(
        actor="panel",
        session_ref=_session_ref(request),
        delete_credentials=bool(body and body.borrar_credenciales),
    )
    note = (
        None
        if result.revoked_at_google
        else "El acceso se borró en este equipo, pero no se pudo confirmar la revocación en "
        "Google. Revise myaccount.google.com/permissions."
    )
    return GoogleDisconnectOut(
        desconectada=True, revocada_en_google=result.revoked_at_google, aviso=note
    )


@router.post("/calendar", response_model=CalendarStatusOut)
def toggle_calendar(
    body: CalendarToggleIn, request: Request, runtime: RuntimeDep
) -> CalendarStatusOut:
    """Activa o desactiva la sincronización opcional con Google Calendar (ADR-013)."""
    enabled = CalendarSyncService(runtime).set_enabled(
        body.activo, actor="panel", session_ref=_session_ref(request)
    )
    return CalendarStatusOut(activo=enabled)


@router.get("/calendar", response_model=CalendarStatusOut)
def calendar_status(runtime: RuntimeDep) -> CalendarStatusOut:
    return CalendarStatusOut(activo=CalendarSyncService(runtime).is_enabled())
