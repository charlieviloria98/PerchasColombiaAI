"""Utilidades comunes de las pruebas del motor (reloj fijo, simulador, red desactivada)."""

from __future__ import annotations

import socket
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.automation.engine import AutomationEngine
from app.automation.queue import JobSnapshot, make_idempotency_key
from app.core.clock import FixedClock
from app.integrations.simulator import SimulatorPublisher
from app.models.campaigns import Campaign, Promotion
from app.models.config_models import Setting
from app.models.enums import CampaignStatus, Platform
from app.models.publishing import Post, PostTarget

# 2026-03-10 09:00 en Bogotá (UTC-5): entre la franja de la mañana (08:30) y la tarde (17:30).
START = datetime(2026, 3, 10, 14, 0, tzinfo=UTC)
FB = Platform.FACEBOOK
IG = Platform.INSTAGRAM


@pytest.fixture(autouse=True)
def _sin_red(monkeypatch: pytest.MonkeyPatch) -> None:
    """F2-05: ninguna prueba del motor puede abrir un socket."""

    real_connect = socket.socket.connect

    def guarded(self: socket.socket, address: Any) -> None:
        host = address[0] if isinstance(address, tuple) else None
        if host is not None and host not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError(f"Las pruebas del motor no pueden usar la red ({host})")
        real_connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", guarded)


@pytest.fixture(autouse=True)
def _sin_aprobacion(session_factory: sessionmaker[Session]) -> None:
    """Las pruebas de la MECÁNICA del motor (cola, reintentos, límites...) trabajan con el ajuste
    ``aprobacion_por_publicacion`` desactivado, para no repetir el trámite de aprobar en cada una.
    La aprobación (ADR-021) tiene sus propias pruebas en ``test_aprobacion_*.py``, que anulan
    este fixture y usan el valor predeterminado (activo)."""
    set_setting(session_factory, "aprobacion_por_publicacion", False)


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(START)


@pytest.fixture
def sim(clock: FixedClock) -> SimulatorPublisher:
    return SimulatorPublisher(clock)


@pytest.fixture
def engine(
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
    tmp_path: Path,
) -> Iterator[AutomationEngine]:
    eng = AutomationEngine(
        factory=session_factory,
        clock=clock,
        data_dir=tmp_path,
        simulator=sim,
        jitter=lambda: 1.0,  # sin azar: espera completa
    )
    yield eng
    eng.shutdown()


def make_target(
    factory: sessionmaker[Session],
    platform: Platform = FB,
    *,
    caption: str = "Perchas de madera",
    post_id: int | None = None,
    promotion_valid_to: datetime | None = None,
    campaign_status: CampaignStatus | None = None,
) -> int:
    """Crea un destino de publicación (y su post, promoción y campaña si se piden)."""
    with factory() as s:
        campaign_id = promotion_id = None
        if campaign_status is not None:
            campaign = Campaign(name="Campaña", status=campaign_status)
            s.add(campaign)
            s.flush()
            campaign_id = campaign.id
        if promotion_valid_to is not None:
            promo = Promotion(
                title="Promo",
                authorized_conditions="x",
                valid_from=promotion_valid_to - timedelta(days=30),
                valid_to=promotion_valid_to,
                active=True,
            )
            s.add(promo)
            s.flush()
            promotion_id = promo.id
        if post_id is None:
            post = Post(caption=caption, campaign_id=campaign_id, promotion_id=promotion_id)
            s.add(post)
            s.flush()
            post_id = post.id
        target = PostTarget(post_id=post_id, platform=platform)
        s.add(target)
        s.commit()
        return target.id


def enqueue(
    engine: AutomationEngine,
    factory: sessionmaker[Session],
    platform: Platform = FB,
    *,
    run_at: datetime = START,
    max_attempts: int = 3,
    **target_kwargs: Any,
) -> tuple[JobSnapshot, int]:
    target_id = make_target(factory, platform, **target_kwargs)
    with factory() as s:
        post_id = s.get(PostTarget, target_id).post_id  # type: ignore[union-attr]
    key = make_idempotency_key(post_id, platform, f"{run_at:%Y%m%d%H%M}-{target_id}")
    job, _ = engine.queue.enqueue(
        idempotency_key=key, run_at=run_at, post_target_id=target_id, max_attempts=max_attempts
    )
    return job, target_id


def set_setting(factory: sessionmaker[Session], key: str, value: Any) -> None:
    with factory() as s:
        row = s.get(Setting, key)
        if row is None:
            s.add(Setting(key=key, value=value))
        else:
            row.value = value
        s.commit()


def remote_published(factory: sessionmaker[Session], target_id: int) -> PostTarget:
    with factory() as s:
        target = s.get(PostTarget, target_id)
        assert target is not None
        s.expunge(target)
        return target
