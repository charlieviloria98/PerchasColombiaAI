"""Fixtures de la integración: ``create_app`` con TODOS los módulos conectados y sin red."""

from __future__ import annotations

import socket
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi import FastAPI

from app.core.clock import FixedClock
from app.core.config import Settings
from app.core.http import SafeHttpClient
from app.core.secrets import InMemorySecretStore
from app.integrations.composio import constants as c
from app.integrations.google.constants import GOOGLE_API_HOSTS, THUMBNAIL_HOSTS
from app.main import create_app
from app.wiring.install import WiringOptions
from tests.composio.fake_composio import PUBLIC_IP as COMPOSIO_IP
from tests.composio.fake_composio import FakeComposio
from tests.composio.fake_drive import FakeDrive
from tests.google.fake_google import PUBLIC_IP as GOOGLE_IP

# 2027-02-15 06:00 en Bogotá (antes de la franja de las 08:30).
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
def composio() -> FakeComposio:
    return FakeComposio()


@pytest.fixture
def codes() -> list[tuple[str, str]]:
    """Códigos de confirmación entregados al «lanzador»: ``(accion, codigo)``."""
    return []


@pytest.fixture
def options(
    drive: FakeDrive, composio: FakeComposio, codes: list[tuple[str, str]]
) -> WiringOptions:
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
