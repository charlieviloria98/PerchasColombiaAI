"""Middleware de seguridad local (ASGI puro).

Defensas:
a) Validación de ``Host`` (anti DNS-rebinding): solo 127.0.0.1:<puerto> o localhost:<puerto>.
b) Peticiones que cambian estado: ``Origin`` (o ``Referer``) local + cabecera ``X-CSRF-Token``
   igual al token de sesión (generado al arrancar el proceso).
c) Cabeceras de seguridad en todas las respuestas.

CORS NO se habilita: el panel se sirve desde el mismo origen.
"""

from __future__ import annotations

import hmac
import logging
import secrets
from collections.abc import Iterable
from urllib.parse import urlsplit

from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import error_body

logger = logging.getLogger(__name__)

CSRF_HEADER = "x-csrf-token"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

CONTENT_SECURITY_POLICY = (
    "default-src 'self'; frame-ancestors 'none'; object-src 'none'; "
    "base-uri 'self'; form-action 'self'"
)

SECURITY_HEADERS: dict[str, str] = {
    "Content-Security-Policy": CONTENT_SECURITY_POLICY,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
}


def generate_csrf_token() -> str:
    """Token de sesión CSRF, nuevo en cada arranque del proceso."""
    return secrets.token_urlsafe(32)


def _is_api_path(path: str) -> bool:
    return path == "/api" or path.startswith("/api/")


class SecurityMiddleware:
    """Validación de Host/Origin/CSRF y cabeceras de seguridad."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        allowed_hosts: Iterable[str],
        allowed_origins: Iterable[str],
        csrf_token: str,
    ) -> None:
        self.app = app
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
        origins = self._header_values(scope, "origin")
        if origins:
            return len(origins) == 1 and origins[0].strip().lower() in self.allowed_origins
        referers = self._header_values(scope, "referer")
        if len(referers) != 1:
            return False
        parts = urlsplit(referers[0].strip())
        return parts.scheme.lower() == "http" and parts.netloc.lower() in self.allowed_hosts

    def _csrf_ok(self, scope: Scope) -> bool:
        tokens = self._header_values(scope, CSRF_HEADER)
        if len(tokens) != 1:
            return False
        return hmac.compare_digest(tokens[0].encode("utf-8"), self.csrf_token.encode("utf-8"))

    @staticmethod
    def _wrap_send(scope: Scope, send: Send) -> Send:
        path = str(scope.get("path", ""))

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in SECURITY_HEADERS.items():
                    headers[name] = value
                if _is_api_path(path):
                    headers["Cache-Control"] = "no-store"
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

        if not self._host_ok(scope):
            await self._reject(scope, receive, wrapped, 400, "host_invalido", "Host no permitido.")
            return

        method = str(scope.get("method", "GET")).upper()
        needs_csrf = scope["type"] == "websocket" or method not in SAFE_METHODS
        if needs_csrf:
            if not self._origin_ok(scope):
                await self._reject(
                    scope,
                    receive,
                    wrapped,
                    403,
                    "origen_invalido",
                    "Origen de la petición no permitido.",
                )
                return
            if scope["type"] == "http" and not self._csrf_ok(scope):
                await self._reject(
                    scope,
                    receive,
                    wrapped,
                    403,
                    "csrf_invalido",
                    "Token de seguridad ausente o incorrecto. Recarga la página.",
                )
                return

        started = False

        async def tracking_send(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await wrapped(message)

        try:
            await self.app(scope, receive, tracking_send)
        except Exception:
            # Los 500 inesperados se resuelven aquí para que también lleven cabeceras de
            # seguridad y nunca expongan trazas. Se registran (con redacción) en el log.
            logger.exception("Error no controlado en la petición")
            if started or scope["type"] != "http":
                raise
            await self._reject(
                scope,
                receive,
                wrapped,
                500,
                "error_interno",
                "Ocurrió un error interno. Inténtalo de nuevo.",
            )
