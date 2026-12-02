"""Fixtures de Fuentes autorizadas: ``create_app`` con todo conectado y SIN red real."""

from __future__ import annotations

import socket
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.clock import FixedClock
from app.core.config import Settings
from app.core.http import SafeHttpClient
from app.core.secrets import InMemorySecretStore
from app.fuentes.runtime import FuentesRuntime
from app.integrations.composio import constants as c
from app.integrations.google.constants import GOOGLE_API_HOSTS, THUMBNAIL_HOSTS
from app.main import create_app
from app.wiring.install import WiringOptions
from tests.composio.fake_composio import API_KEY
from tests.composio.fake_composio import PUBLIC_IP as COMPOSIO_IP
from tests.composio.fake_drive import FakeDrive
from tests.fuentes.fakes import FakeCdn, FakeScrape
from tests.google.fake_google import PUBLIC_IP as GOOGLE_IP
from tests.google.helpers import ROOT, connect

# 2027-02-15 06:00 en Bogotá.
START = datetime(2027, 2, 15, 11, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _sin_red(monkeypatch: pytest.MonkeyPatch) -> None:
    real_connect = socket.socket.connect

    def guarded(self: socket.socket, address: Any) -> None:
        host = address[0] if isinstance(address, tuple) else None
        if host is not None and host not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError(f"Estas pruebas no pueden usar la red ({host})")
        real_connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", guarded)


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(START)


@pytest.fixture
def drive() -> FakeDrive:
    return FakeDrive()


@pytest.fixture
def composio() -> FakeScrape:
    return FakeScrape()


@pytest.fixture
def cdn() -> FakeCdn:
    return FakeCdn()


@pytest.fixture
def codes() -> list[tuple[str, str]]:
    return []


@pytest.fixture
def options(drive: FakeDrive, composio: FakeScrape, codes: list[tuple[str, str]]) -> WiringOptions:
    async def no_sleep(seconds: float) -> None:
        return None

    return WiringOptions(
        google_http=lambda: SafeHttpClient(
            GOOGLE_API_HOSTS, resolver=lambda _h, _p: [GOOGLE_IP], transport=drive.transport()
        ),
        google_thumb_http=lambda: SafeHttpClient(
            THUMBNAIL_HOSTS, resolver=lambda _h, _p: [GOOGLE_IP], transport=drive.transport()
        ),
        composio_http=lambda timeout: SafeHttpClient(
            c.COMPOSIO_HOSTS,
            resolver=lambda _h, _p: [COMPOSIO_IP],
            transport=composio.transport(),
            timeout=timeout,
        ),
        composio_upload_http=lambda: SafeHttpClient(
            (),
            allowed_host_suffixes=c.STORAGE_HOST_SUFFIXES,
            resolver=lambda _h, _p: [COMPOSIO_IP],
            transport=composio.transport(),
            max_redirects=0,
        ),
        sleep=no_sleep,
        code_sink=lambda action, code, ttl: codes.append((action, code)),
        start_jobs=False,
    )


@pytest.fixture
def app(
    settings: Settings, bootstrap_tokens: list[str], clock: FixedClock, options: WiringOptions
) -> FastAPI:
    return create_app(
        settings,
        clock=clock,
        bootstrap_sink=bootstrap_tokens.append,
        secret_store=InMemorySecretStore(),
        integrations=options,
    )


@pytest.fixture
def fuentes(app: FastAPI) -> FuentesRuntime:
    runtime: FuentesRuntime = app.state.fuentes_runtime
    return runtime


@pytest.fixture
def ready(
    app: FastAPI, client: TestClient, fuentes: FuentesRuntime, drive: FakeDrive, cdn: FakeCdn
) -> FuentesRuntime:
    """Drive conectado con raíz, clave de Composio y el CDN falso en lugar de la red."""
    drive.files[ROOT] = {
        "id": ROOT,
        "name": "Perchas",
        "mimeType": "application/vnd.google-apps.folder",
        "parents": ["root"],
    }
    connect(app.state.google_runtime, root=True)
    app.state.composio_runtime.secrets.set(c.SECRET_API_KEY, API_KEY)
    fuentes.http_factory = cdn.client
    fuentes.bind(app)
    return fuentes


@pytest.fixture
def register(
    client: TestClient,
    csrf_headers: dict[str, str],
    codes: list[tuple[str, str]],
    clock: FixedClock,
) -> Callable[..., Any]:
    """Da de alta una fuente por la API pidiendo antes el código F7-04 (como el panel)."""

    def _register(cuenta: str = "@ana.gomez", **overrides: Any) -> Any:
        body: dict[str, Any] = {
            "red": "instagram",
            "cuenta": cuenta,
            "permiso_otorgado_por": "Ana Gómez",
            "permiso_confirmado": True,
            "declaracion_version": "v1",
            "categoria": "bordados",
            "importar_desde_dias": 30,
        }
        body.update(overrides)
        if "codigo" not in body:
            clock.advance(timedelta(seconds=6))  # separación mínima entre peticiones de código
            assert (
                client.post(
                    "/api/confirmation/request",
                    json={"accion": "registrar_fuente"},
                    headers=csrf_headers,
                ).status_code
                == 200
            )
            body["codigo"] = codes[-1][1]
        return client.post("/api/fuentes", json=body, headers=csrf_headers)

    return _register
