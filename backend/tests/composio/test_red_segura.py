"""Lista blanca de hosts: Composio, subidas prefirmadas por sufijo y clave sin salir a otro host."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from app.core.http import BlockedRequestError, SafeHttpClient
from app.integrations.composio import constants as c
from app.integrations.composio.errors import ComposioUnavailableError
from app.integrations.composio.runtime import (
    ComposioRuntime,
    default_http_factory,
    default_upload_http_factory,
)
from tests.composio.fake_composio import API_KEY, PUBLIC_IP, FakeComposio


def _client(handler: Callable[[httpx.Request], httpx.Response], **kwargs: Any) -> SafeHttpClient:
    return SafeHttpClient(
        kwargs.pop("hosts", c.COMPOSIO_HOSTS),
        resolver=lambda _h, _p: [PUBLIC_IP],
        transport=httpx.MockTransport(handler),
        **kwargs,
    )


def _go(coro: Any) -> Any:
    return asyncio.run(coro)


def test_composio_esta_en_la_lista_blanca_y_nada_mas() -> None:
    assert frozenset({"backend.composio.dev"}) == c.COMPOSIO_HOSTS
    client = default_http_factory(5.0)
    assert client.allowed_hosts == frozenset({"backend.composio.dev"})
    assert client.allowed_host_suffixes == ()
    _go(client.aclose())


def test_la_clave_no_viaja_a_un_host_no_permitido() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={})

    client = _client(handler)
    with pytest.raises(BlockedRequestError):
        _go(client.get("https://evil.example.com/x", headers={"x-api-key": API_KEY}))
    with pytest.raises(BlockedRequestError):
        _go(client.get("http://backend.composio.dev/x", headers={"x-api-key": API_KEY}))
    with pytest.raises(BlockedRequestError):
        _go(client.get("https://backend.composio.dev.evil.com/x", headers={"x-api-key": API_KEY}))
    assert seen == []


def test_no_se_puede_redirigir_la_clave_a_otro_host() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(307, headers={"location": "https://evil.example.com/robo"})

    client = _client(handler)
    with pytest.raises(BlockedRequestError):
        _go(client.post("https://backend.composio.dev/api/v3.1/x", headers={"x-api-key": API_KEY}))
    assert [r.url.host for r in seen] == ["backend.composio.dev"]  # nada llegó al otro host


@pytest.mark.parametrize(
    ("host", "allowed"),
    [
        ("bucket.s3.amazonaws.com", True),
        ("x.s3.us-east-1.amazonaws.com", True),
        ("cuenta.r2.cloudflarestorage.com", True),
        ("cuenta.blob.core.windows.net", True),
        ("amazonaws.com", False),  # sin etiqueta delante
        ("evilamazonaws.com", False),  # no es subdominio
        ("amazonaws.com.evil.net", False),
        ("bucket.s3.amazonaws.com.evil.net", False),
        ("evil.example.com", False),
        ("backend.composio.dev", False),
    ],
)
def test_subidas_prefirmadas_solo_a_sufijos_de_almacenamiento(host: str, allowed: bool) -> None:
    client = default_upload_http_factory()
    url = f"https://{host}/key?X-Amz-Signature=s"
    if allowed:
        assert str(client.validate_url(url)).startswith("https://")
    else:
        with pytest.raises(BlockedRequestError):
            client.validate_url(url)
    _go(client.aclose())


def test_subida_prefirmada_sin_redirecciones_http_ni_credenciales() -> None:
    client = default_upload_http_factory()
    for bad in (
        "http://b.s3.amazonaws.com/k",
        "https://user:pass@b.s3.amazonaws.com/k",
        "https://b.s3.amazonaws.com:8443/k",
    ):
        with pytest.raises(BlockedRequestError):
            client.validate_url(bad)
    _go(client.aclose())


def test_redireccion_en_la_subida_prefirmada_se_bloquea() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(307, headers={"location": "https://b2.s3.amazonaws.com/otro"})

    client = _client(
        handler, hosts=(), allowed_host_suffixes=c.STORAGE_HOST_SUFFIXES, max_redirects=0
    )
    with pytest.raises(BlockedRequestError):
        _go(client.request("PUT", "https://b.s3.amazonaws.com/k", content=b"datos"))
    assert len(seen) == 1


def test_url_prefirmada_de_un_host_extrano_no_recibe_nada(
    rt: ComposioRuntime, fake: FakeComposio
) -> None:
    fake.presigned_host = "evil.example.com"

    async def go() -> None:
        async with rt.open_client() as client:
            await client.upload_file(
                toolkit_slug="instagram",
                tool_slug="INSTAGRAM_POST_IG_USER_MEDIA",
                filename="perchas-x.jpg",
                mimetype="image/jpeg",
                content=b"\xff\xd8\xff\xe0imagen",
            )

    with pytest.raises(ComposioUnavailableError):
        _go(go())
    assert fake.uploads == []
    assert all(r.url.host == "backend.composio.dev" for r in fake.requests)


def test_los_sufijos_no_cambian_el_comportamiento_de_hosts_exactos() -> None:
    client = SafeHttpClient(["api.example.com"], resolver=lambda _h, _p: [PUBLIC_IP])
    assert client.allowed_host_suffixes == ()
    client.validate_url("https://api.example.com/x")
    with pytest.raises(BlockedRequestError):
        client.validate_url("https://sub.api.example.com/x")
    _go(client.aclose())


@pytest.mark.parametrize(
    ("host", "ok"),
    [
        ("perchas-bucket.s3.amazonaws.com", True),
        ("perchas-bucket.s3.us-east-1.amazonaws.com", True),
        ("s3.us-east-1.amazonaws.com", True),
        ("0123456789abcdef0123456789abcdef.r2.cloudflarestorage.com", True),
        ("cuenta1.blob.core.windows.net", True),
        ("evil.amazonaws.com", False),  # cualquier subdominio ya no vale (F-09)
        ("ec2-1-2-3-4.compute.amazonaws.com", False),
        ("x.execute-api.us-east-1.amazonaws.com", False),
        ("amazonaws.com.evil.net", False),
        ("otro.r2.cloudflarestorage.com", False),
        ("a.b.blob.core.windows.net", False),
    ],
)
def test_F09_solo_hosts_de_almacenamiento_con_la_forma_exacta(host: str, ok: bool) -> None:
    from app.integrations.composio.constants import is_allowed_storage_host

    assert is_allowed_storage_host(host) is ok


def test_F09_bucket_con_sufijo_conocido_pero_forma_ajena_no_recibe_nada(
    rt: ComposioRuntime, fake: FakeComposio
) -> None:
    fake.presigned_host = "evil.execute-api.amazonaws.com"  # sufijo válido, host que no es de S3

    async def go() -> None:
        async with rt.open_client() as client:
            await client.upload_file(
                toolkit_slug="instagram",
                tool_slug="INSTAGRAM_POST_IG_USER_MEDIA",
                filename="perchas-x.jpg",
                mimetype="image/jpeg",
                content=b"\xff\xd8\xff\xe0imagen",
            )

    with pytest.raises(ComposioUnavailableError):
        _go(go())
    assert fake.uploads == []
