"""Transporte HTTP del SDK de Anthropic con la política de ``core/http.py`` (T-33, F1-14).

El SDK ``anthropic`` 2.x NO usa ``httpx`` sino ``httpx2`` (y rechaza objetos de ``httpx``), de modo
que no se le puede pasar el ``SafeHttpClient`` (asíncrono, basado en ``httpx``). En su lugar se
replica la MISMA política con un transporte de ``httpx2``:

* solo HTTPS, puerto 443, sin credenciales en la URL y host dentro de la lista blanca
  (``api.anthropic.com``), comprobado en CADA petición (incluidas las redirecciones, que además
  se desactivan);
* sin proxies ni variables de entorno (``trust_env=False``), TLS verificado;
* el host se resuelve y TODAS las IP deben ser públicas; el socket se abre contra la IP ya
  validada (anti-rebinding), reutilizando ``assert_public_addresses`` y ``default_resolver``
  de ``core/http.py``.
"""

from __future__ import annotations

from typing import Any, Final

import httpcore2
import httpx2

from app.core.http import BlockedRequestError, Resolver, assert_public_addresses, default_resolver

ANTHROPIC_HOST: Final[str] = "api.anthropic.com"
ANTHROPIC_BASE_URL: Final[str] = f"https://{ANTHROPIC_HOST}"
ALLOWED_HOSTS: Final[frozenset[str]] = frozenset({ANTHROPIC_HOST})
REQUEST_TIMEOUT: Final[httpx2.Timeout] = httpx2.Timeout(timeout=600.0, connect=10.0)


def validate_request_url(url: httpx2.URL, allowed_hosts: frozenset[str] = ALLOWED_HOSTS) -> None:
    """Misma política que ``SafeHttpClient.validate_url`` (lista blanca exacta)."""
    if url.scheme != "https":
        raise BlockedRequestError("Solo se permiten conexiones HTTPS.")
    if url.userinfo:
        raise BlockedRequestError("La URL no puede incluir credenciales.")
    if url.port not in (None, 443):
        raise BlockedRequestError("Puerto de destino no permitido.")
    if url.host.lower().rstrip(".") not in allowed_hosts:
        raise BlockedRequestError("El destino no está en la lista de servicios permitidos.")


class AllowListTransport(httpx2.BaseTransport):
    """Envuelve otro transporte y rechaza todo destino fuera de la lista blanca."""

    def __init__(
        self,
        inner: httpx2.BaseTransport,
        allowed_hosts: frozenset[str] = ALLOWED_HOSTS,
    ) -> None:
        self._inner = inner
        self._allowed_hosts = frozenset(h.lower() for h in allowed_hosts)

    def handle_request(self, request: httpx2.Request) -> httpx2.Response:
        validate_request_url(request.url, self._allowed_hosts)
        return self._inner.handle_request(request)

    def close(self) -> None:
        self._inner.close()


class PinnedSyncBackend(httpcore2.SyncBackend):
    """Valida que todas las IP sean públicas y conecta contra la IP validada."""

    def __init__(self, resolver: Resolver = default_resolver) -> None:
        super().__init__()
        self._resolver = resolver

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Any = None,
    ) -> Any:
        validated = assert_public_addresses(host, self._resolver(host, port))
        return super().connect_tcp(
            validated[0],
            port,
            timeout=timeout,
            local_address=local_address,
            socket_options=socket_options,
        )


class PinnedSyncTransport(httpx2.HTTPTransport):
    """``httpx2.HTTPTransport`` con ``PinnedSyncBackend`` (SNI y certificado: los del host)."""

    def __init__(self, resolver: Resolver = default_resolver) -> None:
        super().__init__(verify=True, trust_env=False)
        # httpx2 no expone el backend de red: se sustituye el del pool. Una prueba comprueba
        # que esta sustitución sigue vigente tras cada actualización de httpx2/httpcore2.
        self._pool._network_backend = PinnedSyncBackend(resolver)


def build_http_client(
    transport: httpx2.BaseTransport | None = None,
    *,
    resolver: Resolver = default_resolver,
    allowed_hosts: frozenset[str] = ALLOWED_HOSTS,
) -> httpx2.Client:
    """Cliente ``httpx2`` para el SDK: lista blanca + IP públicas + sin redirecciones ni proxies.

    ``transport`` solo se inyecta en pruebas (transporte simulado); siempre queda envuelto en la
    lista blanca.
    """
    inner = transport if transport is not None else PinnedSyncTransport(resolver)
    return httpx2.Client(
        transport=AllowListTransport(inner, allowed_hosts),
        timeout=REQUEST_TIMEOUT,
        follow_redirects=False,
        trust_env=False,
    )
