"""Middleware de seguridad local (ASGI puro).

Defensas:
a) Validación de ``Host`` (anti DNS-rebinding): solo 127.0.0.1:<puerto> o localhost:<puerto>.
   Rechazo con 421 (Misdirected Request).
b) Sesión: toda ruta salvo ``/bootstrap``, ``/api/health`` y las del inicio de sesión con Google
   (``/login``, su hoja de estilos, sus fuentes ``/auth/fonts/*`` y
   ``/api/auth/google/start|callback``) exige la cookie de sesión. Sin cookie válida: 401; una
   navegación HTML sin sesión se redirige a ``/login``.
b2) Autorización por rol y por cliente activo (``app.core.authz``): 403/409 con mensaje claro.
c) Peticiones que cambian estado: ``Origin`` local exacto (sin ``Referer`` alternativo),
   ``Sec-Fetch-Site: same-origin`` si viene, ``Content-Type: application/json`` (si hay cuerpo;
   excepto la lista blanca multipart) y ``X-CSRF-Token`` ligado a la sesión.
d) Límite de tamaño de cuerpo (413) y tiempo máximo de recepción del cuerpo (408).
e) Cabeceras de seguridad en todas las respuestas y log de acceso SIN query string.
   Las rutas que Vercel reenvía al motor llevan ``x-vercel-enable-rewrite-caching: 0``.
f) M-2 (solo modo servidor, si se pasa ``origin_secret``): toda petición debe traer la cabecera
   ``x-origin-secret`` que añade Vercel; si falta o no coincide, 403 sin detalles. Solo
   ``/api/health`` (chequeo de salud de la plataforma) queda exenta. La cabecera se retira antes
   de llegar a la aplicación.

Si no se pasa ``sessions`` el middleware funciona como antes (token CSRF fijo, sin cookie).

CORS NO se habilita: el panel se sirve desde el mismo origen.
"""

from __future__ import annotations

import asyncio
import hmac
import logging
import secrets
from collections.abc import Collection, Iterable, Mapping
from typing import Final

from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import JSONResponse, RedirectResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.authz import OPERATIONAL_CLIENT_IDS, authorize
from app.core.errors import error_body
from app.core.session import SESSION_COOKIE_NAME, SessionStore

logger = logging.getLogger(__name__)
access_logger = logging.getLogger("app.access")

DEFAULT_MAX_BODY_BYTES: Final[int] = 1_000_000  # 1 MB
DEFAULT_BODY_TIMEOUT: Final[float] = 15.0  # segundos para recibir el cuerpo completo
BOOTSTRAP_PATH: Final[str] = "/bootstrap"
HEALTH_PATH: Final[str] = "/api/health"
#: Retorno de Google (P-11). La cookie SameSite=Strict no viaja en esa redirección entre sitios.
OAUTH_CALLBACK_PATH: Final[str] = "/api/oauth/google/callback"
#: Continuación del callback CON sesión: exige navegación del mismo origen (Sec-Fetch-Site).
OAUTH_COMPLETE_PATH: Final[str] = "/api/oauth/google/complete"
#: Inicio de sesión con Google (login multicliente): página, estilos, inicio y retorno.
LOGIN_PAGE_PATH: Final[str] = "/login"
LOGIN_CSS_PATH: Final[str] = "/auth/login.css"
LOGIN_START_PATH: Final[str] = "/api/auth/google/start"
LOGIN_CALLBACK_PATH: Final[str] = "/api/auth/google/callback"
_LOGIN_PUBLIC_PATHS: Final[frozenset[str]] = frozenset(
    {LOGIN_PAGE_PATH, LOGIN_CSS_PATH, LOGIN_START_PATH, LOGIN_CALLBACK_PATH}
)
#: Fuentes de la pantalla de login (sin sesión). El handler solo sirve nombres de su lista blanca.
LOGIN_FONTS_PREFIX: Final[str] = "/auth/fonts/"
#: Vercel (rewrites externos hacia Railway) no debe cachear nada de lo que responde el motor.
VERCEL_REWRITE_CACHE_HEADER: Final[str] = "x-vercel-enable-rewrite-caching"
SESSION_REQUIRED_MESSAGE: Final[str] = (
    "Sesión no válida o caducada. Inicie sesión de nuevo: abra Perchas desde el acceso directo "
    "del escritorio o vaya a /login."
)
BODY_TOO_LARGE_MESSAGE: Final[str] = "El cuerpo de la petición supera el tamaño permitido."
BODY_TIMEOUT_MESSAGE: Final[str] = "La petición tardó demasiado en llegar completa."


class BodyTooLargeError(StarletteHTTPException):
    """El cuerpo de la petición supera el límite (HTTP 413)."""

    def __init__(self) -> None:
        super().__init__(status_code=413)


class BodyTimeoutError(StarletteHTTPException):
    """El cuerpo no llegó completo a tiempo (HTTP 408)."""

    def __init__(self) -> None:
        super().__init__(status_code=408)


CSRF_HEADER = "x-csrf-token"
#: M-2: cabecera con el secreto compartido que Vercel añade a cada petición reenviada.
ORIGIN_SECRET_HEADER: Final[str] = "x-origin-secret"  # noqa: S105 (cabecera HTTP, no valor)
SAFE_METHODS = frozenset({"GET", "HEAD"})
# OPTIONS (preflight) nunca se atiende: no hay CORS. Se responde 405 sin llegar a la app (B-04).
REJECTED_METHODS = frozenset({"OPTIONS", "TRACE"})

# CSP exacta de T-06 (B-03). media-src 'self': vista previa de videos en «Por aprobar».
CONTENT_SECURITY_POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; "
    "media-src 'self'; connect-src 'self'; font-src 'self'; frame-ancestors 'none'; "
    "base-uri 'none'; "
    "form-action 'self'; object-src 'none'"
)

#: Solo se envía cuando la petición llegó por HTTPS (modo servidor, ADR-028).
HSTS_VALUE = "max-age=31536000"

SECURITY_HEADERS: dict[str, str] = {
    "Content-Security-Policy": CONTENT_SECURITY_POLICY,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}


def generate_csrf_token() -> str:
    """Token de sesión CSRF, nuevo en cada arranque del proceso."""
    return secrets.token_urlsafe(32)


def _is_api_path(path: str) -> bool:
    return path == "/api" or path.startswith("/api/")


def _no_store_path(path: str) -> bool:
    return _is_api_path(path) or path == BOOTSTRAP_PATH


def _no_rewrite_cache_path(path: str) -> bool:
    """Rutas que Vercel reenvía al motor: ``/api/*``, ``/auth/*``, ``/login`` y ``/bootstrap``."""
    return (
        _no_store_path(path)
        or path == LOGIN_PAGE_PATH
        or path == "/auth"
        or path.startswith("/auth/")
    )


def _is_login_font_path(path: str) -> bool:
    """``/auth/fonts/<nombre>`` con un solo segmento (sin subcarpetas ni ``..``)."""
    if not path.startswith(LOGIN_FONTS_PREFIX):
        return False
    name = path[len(LOGIN_FONTS_PREFIX) :]
    return bool(name) and "/" not in name and "\\" not in name and ".." not in name


def _operational_ids(scope: Scope) -> Collection[int]:
    """Clientes que sirve la aplicación de este scope (`app.state.operational_client_ids`).

    Etapa 2: la instancia de un cliente solo sirve a ese cliente; la de la plataforma, a Perchas.
    """
    app = scope.get("app")
    state = getattr(app, "state", None)
    provider = getattr(state, "operational_client_ids", None)
    if callable(provider):
        ids: Collection[int] = provider()
        return ids
    return OPERATIONAL_CLIENT_IDS


def _parse_cookies(header_values: list[str]) -> dict[str, str]:
    cookies: dict[str, str] = {}
    for header in header_values:
        for part in header.split(";"):
            name, sep, value = part.strip().partition("=")
            if sep and name and name not in cookies:
                cookies[name] = value.strip().strip('"')
    return cookies


class SecurityMiddleware:
    """Validación de Host/Origin/CSRF y cabeceras de seguridad."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        allowed_hosts: Iterable[str],
        allowed_origins: Iterable[str],
        csrf_token: str,
        sessions: SessionStore | None = None,
        max_body_bytes: int = DEFAULT_MAX_BODY_BYTES,
        body_timeout: float = DEFAULT_BODY_TIMEOUT,
        multipart_allowlist: Iterable[str] = (),
        path_body_limits: Mapping[str, int] | None = None,
        origin_secret: str | None = None,
    ) -> None:
        self.app = app
        #: M-2: ``None`` (equipo local o contenedor sin Vercel) desactiva la comprobación.
        self._origin_secret = origin_secret.encode("utf-8") if origin_secret else None
        self.sessions = sessions
        self.max_body_bytes = max_body_bytes
        self.body_timeout = body_timeout
        self.multipart_allowlist = frozenset(multipart_allowlist)
        self.path_body_limits = dict(path_body_limits or {})
        self.allowed_hosts = frozenset(h.lower() for h in allowed_hosts)
        self.allowed_origins = frozenset(o.lower() for o in allowed_origins)
        self.csrf_token = csrf_token

    # -- utilidades -----------------------------------------------------
    @staticmethod
    def _header_values(scope: Scope, name: str) -> list[str]:
        key = name.encode("latin-1")
        return [v.decode("latin-1") for k, v in scope.get("headers", []) if k == key]

    def _host_ok(self, scope: Scope) -> bool:
        hosts = self._header_values(scope, "host")
        return len(hosts) == 1 and hosts[0].strip().lower() in self.allowed_hosts

    def _origin_ok(self, scope: Scope) -> bool:
        # T-02: sin ``Origin`` se rechaza; el ``Referer`` no es un sustituto válido (B-04).
        origins = self._header_values(scope, "origin")
        return len(origins) == 1 and origins[0].strip().lower() in self.allowed_origins

    def _origin_secret_ok(self, scope: Scope, path: str, method: str) -> bool:
        """M-2: la petición trae exactamente un ``x-origin-secret`` igual al configurado."""
        if self._origin_secret is None:
            return True
        if scope["type"] == "http" and path == HEALTH_PATH and method in ("GET", "HEAD"):
            return True  # chequeo de salud de Railway (Host healthcheck.railway.app)
        values = self._header_values(scope, ORIGIN_SECRET_HEADER)
        if len(values) != 1:
            return False
        return hmac.compare_digest(values[0].strip().encode("latin-1"), self._origin_secret)

    @staticmethod
    def _strip_origin_secret(scope: Scope) -> None:
        """Retira la cabecera del secreto: la aplicación (y sus registros) nunca la ven."""
        key = ORIGIN_SECRET_HEADER.encode("latin-1")
        headers = scope.get("headers")
        if headers and any(k == key for k, _ in headers):
            scope["headers"] = [(k, v) for k, v in headers if k != key]

    def _csrf_ok(self, scope: Scope, session_id: str | None = None) -> bool:
        tokens = self._header_values(scope, CSRF_HEADER)
        if len(tokens) != 1:
            return False
        if self.sessions is not None and session_id is not None:
            return self.sessions.csrf_matches(session_id, tokens[0])
        return hmac.compare_digest(tokens[0].encode("utf-8"), self.csrf_token.encode("utf-8"))

    def _session_id(self, scope: Scope) -> str | None:
        """Id de sesión válido de la cookie, o None."""
        if self.sessions is None:
            return None
        cookie = _parse_cookies(self._header_values(scope, "cookie")).get(SESSION_COOKIE_NAME)
        return cookie if self.sessions.validate(cookie) else None

    @staticmethod
    def _is_exempt(scope: Scope, path: str, method: str) -> bool:
        """Rutas sin sesión: canje del token de arranque, salud mínima y retorno de Google.

        El callback de Google (P-11, auditoría Fases 3-6) se exime con coincidencia EXACTA: solo
        ``GET`` y la ruta literal (sin prefijo, sin barra final, sin cambio de mayúsculas). La
        exención solo omite la comprobación de sesión: Host, límites y cabeceras siguen
        aplicándose. El handler sin sesión solo aparca el código ligado al ``state``; el canje
        ocurre en ``/complete``, que NO está exento.
        """
        if scope["type"] != "http":
            return False
        if path == BOOTSTRAP_PATH:
            return method == "GET"
        if path == OAUTH_CALLBACK_PATH:
            return method == "GET"
        if path in _LOGIN_PUBLIC_PATHS or _is_login_font_path(path):
            return method in ("GET", "HEAD")
        return path == HEALTH_PATH and method in ("GET", "HEAD")

    @staticmethod
    def _wants_html(scope: Scope, path: str, method: str) -> bool:
        """Navegación del navegador a una pantalla del panel (no API ni recurso con extensión)."""
        if scope["type"] != "http" or method not in ("GET", "HEAD"):
            return False
        if path == "/api" or path.startswith("/api/") or "." in path.rsplit("/", 1)[-1]:
            return False
        accept = ",".join(SecurityMiddleware._header_values(scope, "accept")).lower()
        return "text/html" in accept

    @staticmethod
    async def _redirect_to_login(scope: Scope, receive: Receive, send: Send) -> None:
        response = RedirectResponse(LOGIN_PAGE_PATH, status_code=303)
        await response(scope, receive, send)

    @staticmethod
    def _navigation_site_ok(scope: Scope) -> bool:
        """``/complete``: solo navegación del mismo origen o escrita a mano (``none``)."""
        values = SecurityMiddleware._header_values(scope, "sec-fetch-site")
        return not values or (
            len(values) == 1 and values[0].strip().lower() in ("same-origin", "none")
        )

    @staticmethod
    def _sec_fetch_site_ok(scope: Scope) -> bool:
        values = SecurityMiddleware._header_values(scope, "sec-fetch-site")
        return not values or (len(values) == 1 and values[0].strip().lower() == "same-origin")

    def _content_type_ok(self, scope: Scope, path: str) -> bool:
        """JSON obligatorio si la petición trae cuerpo (salvo la lista blanca multipart)."""
        has_body = any(
            value.strip() not in ("", "0") for value in self._header_values(scope, "content-length")
        ) or bool(self._header_values(scope, "transfer-encoding"))
        if not has_body:
            return True
        values = self._header_values(scope, "content-type")
        if len(values) != 1:
            return False
        media_type = values[0].split(";", 1)[0].strip().lower()
        if media_type == "application/json":
            return True
        return media_type == "multipart/form-data" and path in self.multipart_allowlist

    def _limit_for(self, path: str) -> int:
        return self.path_body_limits.get(path, self.max_body_bytes)

    def _declared_length_too_large(self, scope: Scope, limit: int) -> bool:
        for value in self._header_values(scope, "content-length"):
            try:
                if int(value.strip()) > limit:
                    return True
            except ValueError:
                return True  # Content-Length inválido
        return False

    def _limited_receive(self, receive: Receive, limit: int | None = None) -> Receive:
        """Cuenta los bytes del cuerpo y limita el plazo TOTAL para recibirlo completo (B-02)."""
        max_bytes = self.max_body_bytes if limit is None else limit
        total = 0
        done = False
        deadline: float | None = None

        async def limited() -> Message:
            nonlocal total, done, deadline
            if done:
                return await receive()
            loop = asyncio.get_running_loop()
            if deadline is None:
                deadline = loop.time() + self.body_timeout
            try:
                message = await asyncio.wait_for(receive(), timeout=max(deadline - loop.time(), 0))
            except TimeoutError as exc:
                raise BodyTimeoutError from exc
            if message["type"] == "http.request":
                total += len(message.get("body", b""))
                if total > max_bytes:
                    raise BodyTooLargeError
                if not message.get("more_body", False):
                    done = True
            return message

        return limited

    @staticmethod
    def _wrap_send(scope: Scope, send: Send) -> Send:
        path = str(scope.get("path", ""))

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in SECURITY_HEADERS.items():
                    headers[name] = value
                if _no_store_path(path):
                    headers["Cache-Control"] = "no-store"
                if _no_rewrite_cache_path(path):
                    headers[VERCEL_REWRITE_CACHE_HEADER] = "0"
                if scope.get("scheme") == "https":
                    # Etapa 3 (servidor tras proxy HTTPS): el navegador no vuelve a usar http.
                    headers["Strict-Transport-Security"] = HSTS_VALUE
            await send(message)

        return send_with_headers

    @staticmethod
    async def _reject(
        scope: Scope, receive: Receive, send: Send, status: int, code: str, message: str
    ) -> None:
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        response = JSONResponse(error_body(code, message), status_code=status)
        await response(scope, receive, send)

    # -- ASGI -----------------------------------------------------------
    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        wrapped = self._wrap_send(scope, send) if scope["type"] == "http" else send

        # 1. Host (anti DNS-rebinding): antes que nada, también en estáticos y callbacks.
        if not self._host_ok(scope):
            await self._reject(scope, receive, wrapped, 421, "host_invalido", "Host no permitido.")
            return

        method = str(scope.get("method", "GET")).upper()
        path = str(scope.get("path", ""))

        # 1b. M-2: solo Vercel (que conoce el secreto) puede hablar con el motor.
        if not self._origin_secret_ok(scope, path, method):
            await self._reject(scope, receive, wrapped, 403, "prohibido", "Acceso no permitido.")
            return
        self._strip_origin_secret(scope)

        if method in REJECTED_METHODS:
            await self._reject(
                scope, receive, wrapped, 405, "metodo_no_permitido", "Método no permitido."
            )
            return

        # 2. Sesión (cookie canjeada del token de arranque).
        session_id = self._session_id(scope)
        if (
            self.sessions is not None
            and session_id is None
            and not self._is_exempt(scope, path, method)
        ):
            if self._wants_html(scope, path, method):
                await self._redirect_to_login(scope, receive, wrapped)
                return
            await self._reject(
                scope, receive, wrapped, 401, "sesion_requerida", SESSION_REQUIRED_MESSAGE
            )
            return
        if session_id is not None:
            scope.setdefault("state", {})["session_id"] = session_id

        # 2a. Autorización: rol (solo administrador) y cliente activo (Etapa 1 multicliente).
        if self.sessions is not None and session_id is not None:
            who = self.sessions.identity_of(session_id)
            if who is None:
                await self._reject(
                    scope, receive, wrapped, 401, "sesion_requerida", SESSION_REQUIRED_MESSAGE
                )
                return
            identity, active_client = who
            state = scope.setdefault("state", {})
            state["identity"] = identity
            state["active_client_id"] = active_client
            denial = authorize(identity, active_client, path, method, _operational_ids(scope))
            if denial is not None:
                await self._reject(
                    scope, receive, wrapped, denial.status, denial.code, denial.message
                )
                return

        # 2b. /complete canjea un código con la sesión: otras páginas de 127.0.0.1:<otro puerto>
        # son del mismo sitio y sí envían la cookie Strict, así que se exige same-origin o none.
        if (
            scope["type"] == "http"
            and path == OAUTH_COMPLETE_PATH
            and not self._navigation_site_ok(scope)
        ):
            await self._reject(
                scope,
                receive,
                wrapped,
                403,
                "origen_invalido",
                "Origen de la petición no permitido.",
            )
            return

        # 3. Peticiones que cambian estado: Origin, Sec-Fetch-Site, CSRF y Content-Type.
        needs_csrf = scope["type"] == "websocket" or method not in SAFE_METHODS
        if needs_csrf:
            if not self._origin_ok(scope) or not self._sec_fetch_site_ok(scope):
                await self._reject(
                    scope,
                    receive,
                    wrapped,
                    403,
                    "origen_invalido",
                    "Origen de la petición no permitido.",
                )
                return
            if scope["type"] == "http" and not self._csrf_ok(scope, session_id):
                await self._reject(
                    scope,
                    receive,
                    wrapped,
                    403,
                    "csrf_invalido",
                    "Token de seguridad ausente o incorrecto. Recarga la página.",
                )
                return
            if scope["type"] == "http" and not self._content_type_ok(scope, path):
                await self._reject(
                    scope,
                    receive,
                    wrapped,
                    415,
                    "tipo_contenido_invalido",
                    "El tipo de contenido debe ser application/json.",
                )
                return

        # 4. Tamaño y tiempo de recepción del cuerpo.
        if scope["type"] == "http":
            limit = self._limit_for(path)
            if self._declared_length_too_large(scope, limit):
                await self._reject(
                    scope, receive, wrapped, 413, "cuerpo_demasiado_grande", BODY_TOO_LARGE_MESSAGE
                )
                return
            receive = self._limited_receive(receive, limit)

        started = False
        status_code = 0

        async def tracking_send(message: Message) -> None:
            nonlocal started, status_code
            if message["type"] == "http.response.start":
                started = True
                status_code = int(message["status"])
            await wrapped(message)

        try:
            await self.app(scope, receive, tracking_send)
        except (BodyTooLargeError, BodyTimeoutError) as exc:
            if started:
                raise
            too_large = isinstance(exc, BodyTooLargeError)
            status_code = exc.status_code
            await self._reject(
                scope,
                receive,
                wrapped,
                exc.status_code,
                "cuerpo_demasiado_grande" if too_large else "tiempo_agotado",
                BODY_TOO_LARGE_MESSAGE if too_large else BODY_TIMEOUT_MESSAGE,
            )
        except Exception:
            # Los 500 inesperados se resuelven aquí para que también lleven cabeceras de
            # seguridad y nunca expongan trazas. Se registran (con redacción) en el log.
            logger.exception("Error no controlado en la petición")
            if started or scope["type"] != "http":
                raise
            status_code = 500
            await self._reject(
                scope,
                receive,
                wrapped,
                500,
                "error_interno",
                "Ocurrió un error interno. Inténtalo de nuevo.",
            )
        finally:
            if scope["type"] == "http":
                # Log de acceso propio: método, ruta y estado, SIN query string (T-11).
                access_logger.info(
                    "acceso",
                    extra={"http_method": method, "http_path": path, "http_status": status_code},
                )
