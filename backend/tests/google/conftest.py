"""Fixtures de Google: servidor falso sobre ``SafeHttpClient``, runtime y app con los routers."""

from __future__ import annotations

import socket
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session, sessionmaker

from app.core.clock import FixedClock
from app.core.config import Settings
from app.core.http import SafeHttpClient
from app.core.secrets import InMemorySecretStore
from app.integrations.google.constants import GOOGLE_API_HOSTS, THUMBNAIL_HOSTS
from app.integrations.google.runtime import GoogleRuntime, install_google
from app.main import create_app
from app.media.limits import MediaLimits
from tests.google.fake_google import PUBLIC_IP, FakeGoogle
from tests.google.helpers import F_BORD, F_EST, JPEG, NOW, PNG, ROOT


@pytest.fixture(autouse=True)
def _sin_red(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ninguna prueba de Google abre un socket hacia fuera (todo pasa por el servidor falso)."""
    real_connect = socket.socket.connect

    def guarded(self: socket.socket, address: Any) -> None:
        host = address[0] if isinstance(address, tuple) else None
        if host is not None and host not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError(f"Las pruebas de Google no pueden usar la red ({host})")
        real_connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", guarded)


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(NOW)


@pytest.fixture
def fake() -> FakeGoogle:
    """Drive de ejemplo: raíz con ``01_Bordados`` (2 fotos y una subcarpeta) y ``02_Estampados``."""
    g = FakeGoogle()
    g.files[ROOT] = {
        "id": ROOT,
        "name": "Perchas",
        "mimeType": "application/vnd.google-apps.folder",
        "parents": ["root"],
    }
    g.add_folder(F_BORD, "01_Bordados", ROOT)
    g.add_folder(F_EST, "02_Estampados", ROOT)
    g.add_folder("FSUB00001", "Gorras", F_BORD)
    g.add_file("IMG000001", "gorra.jpg", F_BORD, JPEG + b"1")
    g.add_file("IMG000002", "logo.png", "FSUB00001", PNG + b"2", "image/png")
    g.add_file("IMG000003", "estampado.jpg", F_EST, JPEG + b"3")
    g.add_file("DOC000001", "notas.pdf", F_EST, b"%PDF-1.4", "application/pdf")
    return g


@pytest.fixture
def sleeps() -> list[float]:
    return []


@pytest.fixture
def runtime(
    fake: FakeGoogle,
    clock: FixedClock,
    session_factory: sessionmaker[Session],
    tmp_path: Path,
    sleeps: list[float],
) -> GoogleRuntime:
    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    def api() -> SafeHttpClient:
        return SafeHttpClient(
            GOOGLE_API_HOSTS, resolver=lambda _h, _p: [PUBLIC_IP], transport=fake.transport()
        )

    def thumbs() -> SafeHttpClient:
        return SafeHttpClient(
            THUMBNAIL_HOSTS,
            resolver=lambda _h, _p: [PUBLIC_IP],
            transport=fake.transport(),
            max_response_bytes=4 * 1024 * 1024,
        )

    return GoogleRuntime(
        session_factory=session_factory,
        clock=clock,
        secrets=InMemorySecretStore(),
        data_dir=tmp_path / "datos-google",
        http_factory=api,
        thumb_http_factory=thumbs,
        limits=MediaLimits(),
        sleep=fake_sleep,
    )


@pytest.fixture
def app(
    settings: Settings,
    bootstrap_tokens: list[str],
    fake: FakeGoogle,
    clock: FixedClock,
    sleeps: list[float],
) -> FastAPI:
    """App real con los tres routers de Google registrados (como se hará en ``create_app``)."""
    from app.api import drive, master_document, oauth_google

    application = create_app(settings, clock=clock, bootstrap_sink=bootstrap_tokens.append)

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    install_google(
        application,
        secret_store=InMemorySecretStore(),
        http_factory=lambda: SafeHttpClient(
            GOOGLE_API_HOSTS, resolver=lambda _h, _p: [PUBLIC_IP], transport=fake.transport()
        ),
        thumb_http_factory=lambda: SafeHttpClient(
            THUMBNAIL_HOSTS, resolver=lambda _h, _p: [PUBLIC_IP], transport=fake.transport()
        ),
        sleep=fake_sleep,
    )
    for module in (oauth_google, drive, master_document):
        application.include_router(module.router)
    return application


@pytest.fixture
def grt(app: FastAPI) -> Iterator[GoogleRuntime]:
    runtime: GoogleRuntime = app.state.google_runtime
    yield runtime
