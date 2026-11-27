"""Fixtures de Composio: servidor falso sobre ``SafeHttpClient``, runtime y publicadores."""

from __future__ import annotations

import socket
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.core.clock import FixedClock
from app.core.http import SafeHttpClient
from app.core.secrets import InMemorySecretStore
from app.integrations.base import PublishRequest
from app.integrations.composio import constants as c
from app.integrations.composio.accounts import SelectedAccount
from app.integrations.composio.ports import PublishMedia
from app.integrations.composio.publisher import ComposioPublisher
from app.integrations.composio.runtime import ComposioRuntime
from app.models.enums import Platform
from tests.composio.fake_composio import (
    API_KEY,
    FB_ACCOUNT,
    IG_ACCOUNT,
    IG_USER,
    PAGE_ID,
    PUBLIC_IP,
    FakeComposio,
)

NOW = datetime(2026, 11, 26, 15, 0, tzinfo=UTC)
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 60
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 60


@pytest.fixture(autouse=True)
def _sin_red(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ninguna prueba abre un socket hacia fuera (todo pasa por el servidor falso)."""
    real_connect = socket.socket.connect

    def guarded(self: socket.socket, address: Any) -> None:
        host = address[0] if isinstance(address, tuple) else None
        if host is not None and host not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError(f"Las pruebas de Composio no pueden usar la red ({host})")
        real_connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", guarded)


@dataclass
class StubMedia:
    """``PublishMediaPort`` de prueba: entrega un archivo adaptado real (directorio temporal)."""

    directory: Path
    kind: str = "image"
    reel: bool = False
    calls: list[int] = field(default_factory=list)

    def resolve(self, request: PublishRequest) -> PublishMedia:
        self.calls.append(request.post_target_id)
        if self.kind == "video":
            path = self.directory / "adaptado.mp4"
            path.write_bytes(MP4)
            return PublishMedia(path, "video/mp4", "video", reel=self.reel)
        path = self.directory / "adaptado.jpg"
        path.write_bytes(JPEG)
        return PublishMedia(path, "image/jpeg", "image")


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(NOW)


@pytest.fixture
def fake(clock: FixedClock) -> FakeComposio:
    return FakeComposio(now=clock.now)


@pytest.fixture
def sleeps() -> list[float]:
    return []


@pytest.fixture
def paused() -> list[tuple[Platform, str]]:
    return []


@pytest.fixture
def media(tmp_path: Path) -> StubMedia:
    return StubMedia(tmp_path)


def make_runtime(
    fake: FakeComposio,
    clock: FixedClock,
    session_factory: sessionmaker[Session],
    *,
    sleeps: list[float],
    paused: list[tuple[Platform, str]],
    media: StubMedia | None,
    real_mode: bool = True,
    key: str | None = API_KEY,
) -> ComposioRuntime:
    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    def api(timeout: float) -> SafeHttpClient:
        return SafeHttpClient(
            c.COMPOSIO_HOSTS,
            resolver=lambda _h, _p: [PUBLIC_IP],
            transport=fake.transport(),
            timeout=timeout,
        )

    def upload() -> SafeHttpClient:
        return SafeHttpClient(
            (),
            allowed_host_suffixes=c.STORAGE_HOST_SUFFIXES,
            resolver=lambda _h, _p: [PUBLIC_IP],
            transport=fake.transport(),
            max_redirects=0,
        )

    secrets = InMemorySecretStore()
    if key is not None:
        secrets.set(c.SECRET_API_KEY, key)
    return ComposioRuntime(
        session_factory=session_factory,
        clock=clock,
        secrets=secrets,
        http_factory=api,
        upload_http_factory=upload,
        sleep=fake_sleep,
        real_mode=lambda _p: real_mode,
        pause_platform=lambda platform, reason: paused.append((platform, reason)),
        media=media,
    )


@pytest.fixture
def rt(
    fake: FakeComposio,
    clock: FixedClock,
    session_factory: sessionmaker[Session],
    sleeps: list[float],
    paused: list[tuple[Platform, str]],
    media: StubMedia,
) -> ComposioRuntime:
    runtime = make_runtime(fake, clock, session_factory, sleeps=sleeps, paused=paused, media=media)
    runtime.settings.select(SelectedAccount(Platform.FACEBOOK, FB_ACCOUNT, PAGE_ID, "Perchas"))
    runtime.settings.select(SelectedAccount(Platform.INSTAGRAM, IG_ACCOUNT, IG_USER, "perchas"))
    return runtime


@pytest.fixture
def fb(rt: ComposioRuntime) -> ComposioPublisher:
    return ComposioPublisher(rt, Platform.FACEBOOK)


@pytest.fixture
def ig(rt: ComposioRuntime) -> ComposioPublisher:
    return ComposioPublisher(rt, Platform.INSTAGRAM)


@pytest.fixture
def app(
    settings: Any,
    bootstrap_tokens: list[str],
    fake: FakeComposio,
    clock: FixedClock,
    sleeps: list[float],
) -> Any:
    """App real con ``install_composio`` y el router registrado (como se hará en ``create_app``)."""
    from app.api import composio as composio_api
    from app.integrations.composio.runtime import install_composio
    from app.main import create_app

    application = create_app(settings, clock=clock, bootstrap_sink=bootstrap_tokens.append)

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    install_composio(
        application,
        secret_store=InMemorySecretStore(),
        http_factory=lambda timeout: SafeHttpClient(
            c.COMPOSIO_HOSTS,
            resolver=lambda _h, _p: [PUBLIC_IP],
            transport=fake.transport(),
            timeout=timeout,
        ),
        sleep=fake_sleep,
    )
    application.include_router(composio_api.router)
    return application


def request_for(
    platform: Platform = Platform.FACEBOOK,
    key: str = "job-clave-0001",
    caption: str = "Gorra bordada nueva",
    container_id: str | None = None,
) -> PublishRequest:
    return PublishRequest(
        idempotency_key=key,
        platform=platform,
        post_id=1,
        post_target_id=1,
        caption=caption,
        hashtags=("gorras", "#bordados"),
        media_id=1,
        container_id=container_id,
    )
