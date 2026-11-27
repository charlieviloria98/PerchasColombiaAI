"""Fixtures de la API de aprobaciones: aplicación con ``install_approvals`` y puertos falsos."""

from __future__ import annotations

import socket
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session, sessionmaker

from app.approvals.ports import AssistedPackage
from app.approvals.runtime import ApprovalRuntime
from app.approvals.wiring import install_approvals
from app.automation.engine import AutomationEngine
from app.core.clock import FixedClock
from app.core.config import Settings
from app.main import create_app
from app.models.campaigns import Campaign, Promotion
from app.models.content import MediaFile
from app.models.enums import MediaType, Platform
from app.models.publishing import Post, PostTarget

# 2027-02-15 06:00 en Bogotá.
START = datetime(2027, 2, 15, 11, 0, tzinfo=UTC)
GOOD_TEXT = "Bordados personalizados con acabados cuidados para tu marca o tu equipo de trabajo."


class FakeMedia:
    """``AdaptedMediaPort`` de prueba: devuelve la ruta que se le asigne."""

    def __init__(self) -> None:
        self.paths: dict[tuple[int, Platform], Path] = {}

    def locate(self, post_id: int, platform: Platform) -> Path | None:
        return self.paths.get((post_id, platform))


class FakePackages:
    """``AssistedPackagePort`` de prueba: anota cada entrega."""

    def __init__(self) -> None:
        self.delivered: list[AssistedPackage] = []
        self.fail = False
        self.retired: list[str] = []

    def retire(self, job_id: str) -> None:
        self.retired.append(job_id)

    def deliver(self, package: AssistedPackage) -> str | None:
        if self.fail:
            raise RuntimeError("Drive no responde")
        self.delivered.append(package)
        return f"drive:{package.folder}"


class FakeVerifier:
    """``ConfirmationVerifier`` de prueba: acepta solo el código ``1234``."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def verify(self, code: str, action: str, *, session_ref: str | None = None) -> bool:
        self.calls.append((code, action))
        return code == "1234"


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
def media() -> FakeMedia:
    return FakeMedia()


@pytest.fixture
def packages() -> FakePackages:
    return FakePackages()


@pytest.fixture
def runtime(media: FakeMedia, packages: FakePackages) -> ApprovalRuntime:
    return ApprovalRuntime(media=media, packages=packages)


@pytest.fixture
def app(
    settings: Settings, bootstrap_tokens: list[str], runtime: ApprovalRuntime, clock: FixedClock
) -> FastAPI:
    application = create_app(settings, clock=clock, bootstrap_sink=bootstrap_tokens.append)
    install_approvals(application, runtime)
    return application


@pytest.fixture
def factory(client: Any, app: FastAPI) -> sessionmaker[Session]:
    """Sesiones sobre la BD de la aplicación (``client`` ya la migró al arrancar)."""
    result: sessionmaker[Session] = app.state.session_factory
    return result


@pytest.fixture
def engine(client: Any, app: FastAPI) -> AutomationEngine:
    result: AutomationEngine = app.state.automation
    return result


def seed_publication(
    factory: sessionmaker[Session],
    engine: AutomationEngine,
    *,
    platform: Platform = Platform.FACEBOOK,
    caption: str = GOOD_TEXT,
    run_in: timedelta = timedelta(hours=3),
    post_id: int | None = None,
    with_promotion: bool = False,
    adapted_sha: str | None = "c" * 64,
    key: str | None = None,
) -> tuple[str, int, int]:
    """Crea archivo + post + destino y lo encola. Devuelve (job_id, post_id, target_id)."""
    with factory() as s:
        if post_id is None:
            media = MediaFile(
                drive_file_id=f"drv-{platform.value}-{len(s.query(MediaFile).all())}",
                name="bordado.jpg",
                media_type=MediaType.IMAGEN,
                md5="d" * 32,
            )
            s.add(media)
            s.flush()
            campaign = Campaign(name="Día de la Madre")
            s.add(campaign)
            s.flush()
            promo_id = None
            if with_promotion:
                promo = Promotion(
                    title="Promo madres",
                    authorized_conditions="Aplican condiciones.",
                    valid_from=START - timedelta(days=5),
                    valid_to=START + timedelta(days=20),
                    active=True,
                )
                s.add(promo)
                s.flush()
                promo_id = promo.id
            post = Post(
                media_id=media.id,
                campaign_id=campaign.id,
                promotion_id=promo_id,
                caption=caption,
                hashtags=["#Bordados", "#PerchasColombia"],
                extra={
                    "origen": "planificador",
                    "titulo": "Bordado para mamá",
                    "decision": {
                        "reglas": [
                            {"regla": "R1", "detalle": "campaña activa del mes", "quedan": 4},
                            {"regla": "R3", "detalle": "no se repite hace 7 días", "quedan": 2},
                        ]
                    },
                    "redes": {
                        p.value: {"estado": "programada", "adaptacion": {"sha256": adapted_sha}}
                        for p in Platform
                    },
                },
            )
            s.add(post)
            s.flush()
            post_id = post.id
        target = PostTarget(post_id=post_id, platform=platform)
        s.add(target)
        s.commit()
        target_id = target.id
    job, _ = engine.queue.enqueue(
        idempotency_key=key or f"api-{post_id}-{platform.value}",
        run_at=START + run_in,
        post_target_id=target_id,
    )
    return job.id, post_id, target_id
