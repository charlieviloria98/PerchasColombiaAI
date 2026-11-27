"""Único cliente HTTP saliente de la aplicación (F1-14, T-33: SSRF).

Reglas (ningún otro módulo puede crear clientes HTTP; lo verifica una prueba):
- Solo HTTPS, TLS verificado, sin proxies del entorno (``trust_env=False``).
- Lista blanca EXACTA de hosts; sin credenciales en la URL; puerto 443.
- El host se resuelve y TODAS las IP deben ser públicas: se bloquean loopback, redes privadas,
  link-local (incluida 169.254.169.254), reservadas y multicast. La comprobación se repite al
  conectar (el socket se abre contra la IP ya validada: protege contra DNS rebinding).
- Las redirecciones se siguen a mano (máx. 3) y cada salto se revalida; si cambia el host se
  quitan las cabeceras de autenticación.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from collections.abc import Callable, Iterable, Mapping
from typing import Any, Final
from urllib.parse import urljoin

import httpcore
import httpx

from app.core.errors import ExternalServiceError

Resolver = Callable[[str, int], list[str]]

MAX_REDIRECTS: Final[int] = 3
DEFAULT_TIMEOUT: Final[float] = 20.0
DEFAULT_MAX_RESPONSE_BYTES: Final[int] = 100_000_000  # tope de la respuesta (B-05)
REDIRECT_STATUSES: Final[frozenset[int]] = frozenset({301, 302, 303, 307, 308})
AUTH_HEADERS: Final[frozenset[str]] = frozenset({"authorization", "x-api-key", "cookie"})


class BlockedRequestError(ExternalServiceError):
    """Petición saliente bloqueada por la política de red."""

    code = "destino_bloqueado"
    message = "La conexión a ese destino no está permitida."


def default_resolver(host: str, port: int) -> list[str]:
    """Resuelve ``host`` a la lista de direcciones IP (bloqueante)."""
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(str(info[4][0]) for info in infos))


def is_public_ip(value: str) -> bool:
    """True solo para direcciones IP globales (enrutables en Internet)."""
    try:
        address = ipaddress.ip_address(value.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(address, ipaddress.IPv6Address):
        embedded = _embedded_ipv4(address)
        if embedded is not None:
            return is_public_ip(str(embedded))
        if any(address in net for net in _BLOCKED_V6_NETWORKS):
            return False
    return address.is_global and not address.is_multicast


_NAT64 = ipaddress.ip_network("64:ff9b::/96")
_NAT64_LOCAL = ipaddress.ip_network("64:ff9b:1::/48")
_IPV4_COMPATIBLE = ipaddress.ip_network("::/96")
_SITE_LOCAL = ipaddress.ip_network("fec0::/10")
_6TO4 = ipaddress.ip_network("2002::/16")
_TEREDO = ipaddress.ip_network("2001::/32")


_BLOCKED_V6_NETWORKS = (_SITE_LOCAL, _NAT64_LOCAL, _TEREDO)  # sin IPv4 incrustable


def _embedded_ipv4(address: ipaddress.IPv6Address) -> ipaddress.IPv4Address | None:
    """IPv4 incrustada en formas de transición (mapeada, NAT64, 6to4, compatible)."""
    if address.ipv4_mapped is not None:
        return address.ipv4_mapped
    packed = address.packed
    if address in _NAT64 or address in _IPV4_COMPATIBLE:
        return ipaddress.IPv4Address(packed[-4:])
    if address in _6TO4:
        return ipaddress.IPv4Address(packed[2:6])
    return None


def assert_public_addresses(host: str, ips: Iterable[str]) -> list[str]:
    """Devuelve las IP si TODAS son públicas; si no, ``BlockedRequestError``."""
    addresses = list(ips)
    if not addresses or not all(is_public_ip(ip) for ip in addresses):
        raise BlockedRequestError("El destino resuelve a una dirección no pública.")
    return addresses


class PinnedBackend(httpcore.AnyIOBackend):
    """Backend de red que valida la IP y conecta contra la IP validada."""

    def __init__(self, resolver: Resolver = default_resolver) -> None:
        super().__init__()
        self._resolver = resolver

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Any = None,
    ) -> Any:
        ips = await asyncio.to_thread(self._resolver, host, port)
        validated = assert_public_addresses(host, ips)
        return await super().connect_tcp(
            validated[0],
            port,
            timeout=timeout,
            local_address=local_address,
            socket_options=socket_options,
        )


class PinnedTransport(httpx.AsyncHTTPTransport):
    """Transporte httpx cuyo pool usa ``PinnedBackend`` (SNI y certificado: los del host)."""

    def __init__(self, resolver: Resolver = default_resolver) -> None:
        super().__init__(verify=True, trust_env=False)
        # httpx no expone el backend de red: se sustituye el del pool. Una prueba comprueba
        # que esta sustitución sigue vigente tras cada actualización de httpx/httpcore.
        self._pool._network_backend = PinnedBackend(resolver)


async def _read_capped(response: httpx.Response, limit: int) -> None:
    """Lee el cuerpo con un tope de tamaño; si se supera, ``BlockedRequestError``."""
    declared = response.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        raise BlockedRequestError("La respuesta supera el tamaño máximo permitido.")
    chunks: list[bytes] = []
    total = 0
    async for chunk in response.aiter_bytes():
        total += len(chunk)
        if total > limit:
            raise BlockedRequestError("La respuesta supera el tamaño máximo permitido.")
        chunks.append(chunk)
    response._content = b"".join(chunks)  # cuerpo ya leído y acotado


class SafeHttpClient:
    """Cliente HTTPS con lista blanca de hosts y protección contra SSRF."""

    def __init__(
        self,
        allowed_hosts: Iterable[str],
        *,
        resolver: Resolver = default_resolver,
        timeout: float = DEFAULT_TIMEOUT,
        max_redirects: int = MAX_REDIRECTS,
        transport: httpx.AsyncBaseTransport | None = None,
        max_response_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
        allowed_host_suffixes: Iterable[str] = (),
    ) -> None:
        self._max_response_bytes = max_response_bytes
        self.allowed_hosts = frozenset(h.strip().lower() for h in allowed_hosts)
        # Sufijos de dominio de proveedores conocidos (p. ej. almacenamiento con URL
        # prefirmada, cuyo host exacto cambia en cada respuesta). Cada sufijo empieza por
        # ``.`` y exige al menos una etiqueta delante: ``x.s3.amazonaws.com`` sí;
        # ``amazonaws.com.evil.net`` y ``evilamazonaws.com`` no.
        self.allowed_host_suffixes = tuple(
            sorted({s.strip().lower() for s in allowed_host_suffixes if s.strip().startswith(".")})
        )
        self._resolver = resolver
        self._max_redirects = max_redirects
        self._client = httpx.AsyncClient(
            transport=transport or PinnedTransport(resolver),
            timeout=timeout,
            follow_redirects=False,
            trust_env=False,
        )

    # -- política ----------------------------------------------------------
    def validate_url(self, url: str | httpx.URL) -> httpx.URL:
        """Rechaza todo lo que no sea HTTPS, host de la lista blanca y puerto 443."""
        parsed = httpx.URL(url)
        if parsed.scheme != "https":
            raise BlockedRequestError("Solo se permiten conexiones HTTPS.")
        if parsed.userinfo:
            raise BlockedRequestError("La URL no puede incluir credenciales.")
        if parsed.port not in (None, 443):
            raise BlockedRequestError("Puerto de destino no permitido.")
        host = parsed.host.lower().rstrip(".")
        if host not in self.allowed_hosts and not self._matches_suffix(host):
            raise BlockedRequestError("El destino no está en la lista de servicios permitidos.")
        return parsed

    def _matches_suffix(self, host: str) -> bool:
        return any(
            host.endswith(suffix) and len(host) > len(suffix)
            for suffix in self.allowed_host_suffixes
        )

    async def _check_resolution(self, url: httpx.URL) -> None:
        host = url.host
        ips = await asyncio.to_thread(self._resolver, host, 443)
        assert_public_addresses(host, ips)

    # -- API ---------------------------------------------------------------
    async def request(
        self,
        method: str,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        params: Mapping[str, Any] | None = None,
        json: Any = None,
        content: bytes | None = None,
        max_bytes: int | None = None,
    ) -> httpx.Response:
        limit = self._max_response_bytes if max_bytes is None else max_bytes
        current = self.validate_url(url)
        current_method = method.upper()
        current_headers = dict(headers or {})
        current_json, current_content, current_params = json, content, params
        for _ in range(self._max_redirects + 1):
            await self._check_resolution(current)
            request = self._client.build_request(
                current_method,
                current,
                headers=current_headers,
                params=current_params,
                json=current_json,
                content=current_content,
            )
            response = await self._client.send(request, stream=True)
            try:
                await _read_capped(response, limit)
            finally:
                await response.aclose()
            location = response.headers.get("location")
            if response.status_code not in REDIRECT_STATUSES or not location:
                return response
            target = self.validate_url(urljoin(str(response.url), location))
            if target.host.lower() != current.host.lower():
                current_headers = {
                    k: v for k, v in current_headers.items() if k.lower() not in AUTH_HEADERS
                }
            if response.status_code == 303 or (
                response.status_code in (301, 302) and current_method == "POST"
            ):
                current_method = "GET"
                current_json = current_content = None
            current, current_params = target, None
        raise BlockedRequestError("Demasiadas redirecciones.")

    async def get(self, url: str, **kwargs: Any) -> httpx.Response:
        return await self.request("GET", url, **kwargs)

    async def post(self, url: str, **kwargs: Any) -> httpx.Response:
        return await self.request("POST", url, **kwargs)

    async def aclose(self) -> None:
        await self._client.aclose()
