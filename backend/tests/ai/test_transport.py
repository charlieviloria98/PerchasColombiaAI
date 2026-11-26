"""Política de salida del cliente de IA: lista blanca api.anthropic.com + IP públicas (T-33)."""

from __future__ import annotations

from unittest.mock import patch

import httpcore2
import httpx2
import pytest

from app.ai.transport import (
    AllowListTransport,
    PinnedSyncBackend,
    PinnedSyncTransport,
    build_http_client,
)
from app.core.http import BlockedRequestError

PUBLIC = "160.79.104.10"


def _client(calls: list[str]) -> httpx2.Client:
    def handler(request: httpx2.Request) -> httpx2.Response:
        calls.append(str(request.url))
        return httpx2.Response(200, json={"ok": True})

    return build_http_client(httpx2.MockTransport(handler))


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.com/v1/messages",
        "http://api.anthropic.com/v1/messages",
        "https://api.anthropic.com:8443/v1/messages",
        "https://user:pw@api.anthropic.com/v1/messages",
        "https://api.anthropic.com.evil.com/v1/messages",
        "https://127.0.0.1:8765/api/settings",
        "https://169.254.169.254/latest/meta-data",
    ],
)
def test_F5_transporte_rechaza_destinos_fuera_de_la_lista_blanca(url: str) -> None:
    calls: list[str] = []
    with pytest.raises(BlockedRequestError):
        _client(calls).get(url)
    assert calls == []  # nunca llegó al transporte interno


def test_F5_transporte_permite_api_anthropic_com() -> None:
    calls: list[str] = []
    assert _client(calls).post("https://api.anthropic.com/v1/messages").status_code == 200
    assert calls == ["https://api.anthropic.com/v1/messages"]


def test_F5_transporte_no_sigue_redirecciones() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(302, headers={"location": "https://evil.com/robar"})

    client = build_http_client(httpx2.MockTransport(handler))
    response = client.post("https://api.anthropic.com/v1/messages")
    assert response.status_code == 302  # se devuelve tal cual; nadie lo sigue


def test_F5_transporte_envuelve_siempre_la_lista_blanca() -> None:
    client = build_http_client(httpx2.MockTransport(lambda r: httpx2.Response(200)))
    assert isinstance(client._transport, AllowListTransport)


@pytest.mark.parametrize("ip", ["10.0.0.1", "192.168.1.1", "127.0.0.1", "169.254.169.254", "::1"])
def test_F5_backend_bloquea_ip_no_publicas(ip: str) -> None:
    backend = PinnedSyncBackend(lambda host, port: [ip])
    with pytest.raises(BlockedRequestError):
        backend.connect_tcp("api.anthropic.com", 443)


def test_F5_backend_bloquea_si_alguna_ip_es_privada_y_conecta_a_la_validada() -> None:
    with pytest.raises(BlockedRequestError):
        PinnedSyncBackend(lambda h, p: [PUBLIC, "10.0.0.1"]).connect_tcp("api.anthropic.com", 443)
    seen: list[str] = []

    def fake_connect(self: object, host: str, port: int, **kwargs: object) -> str:
        seen.append(host)
        return "stream"

    with patch.object(httpcore2.SyncBackend, "connect_tcp", fake_connect):
        backend = PinnedSyncBackend(lambda h, p: [PUBLIC])
        assert backend.connect_tcp("api.anthropic.com", 443) == "stream"
    assert seen == [PUBLIC]


def test_F5_transporte_real_usa_el_backend_fijado_sin_proxies() -> None:
    """Detecta si una actualización de httpx2/httpcore2 deja de usar nuestro backend."""
    transport = PinnedSyncTransport(lambda h, p: [PUBLIC])
    try:
        assert isinstance(transport._pool._network_backend, PinnedSyncBackend)
    finally:
        transport.close()
