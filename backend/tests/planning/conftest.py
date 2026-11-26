"""Fixtures de las pruebas de la Fase 6: reloj fijo, simulador, IA simulada y adaptador falso."""

from __future__ import annotations

import socket
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session, sessionmaker

from app.ai.factory import build_copy_service_factory
from app.ai.simulated import SimulatedTextProvider
from app.automation.engine import AutomationEngine
from app.core.clock import FixedClock
from app.core.config import Settings
from app.integrations.simulator import SimulatorPublisher
from app.main import create_app
from app.planning.planner import DeterministicContentPlanner
from app.planning.runtime import PlanningRuntime
from app.planning.wiring import install_planning
from app.schemas.settings import IaConfig
from tests.planning.helpers import FakeAdapter, FakeSource

# 2027-02-15 06:00 en Bogotá (UTC-5): antes de la franja de la mañana (08:30).
START = datetime(2027, 2, 15, 11, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _sin_red(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ninguna prueba del planificador puede abrir un socket hacia fuera."""
    real_connect = socket.socket.connect

    def guarded(self: socket.socket, address: Any) -> None:
        host = address[0] if isinstance(address, tuple) else None
        if host is not None and host not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError(f"Las pruebas del planificador no pueden usar la red ({host})")
        real_connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", guarded)


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(START)


@pytest.fixture
def adapter() -> FakeAdapter:
    return FakeAdapter()


@pytest.fixture
def source() -> FakeSource:
    return FakeSource()


@pytest.fixture
def engine(
    session_factory: sessionmaker[Session], clock: FixedClock, tmp_path: Path
) -> Iterator[AutomationEngine]:
    eng = AutomationEngine(
        factory=session_factory,
        clock=clock,
        data_dir=tmp_path,
        simulator=SimulatorPublisher(clock),
        jitter=lambda: 1.0,
    )
    yield eng
    eng.shutdown()


@pytest.fixture
def make_planner(
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    adapter: FakeAdapter,
    source: FakeSource,
    engine: AutomationEngine,
) -> Callable[..., DeterministicContentPlanner]:
    def build(**overrides: Any) -> DeterministicContentPlanner:
        copy_factory = build_copy_service_factory(
            SimulatedTextProvider(), clock, IaConfig, lambda reason: None
        )
        params: dict[str, Any] = {
            "factory": session_factory,
            "clock": clock,
            "adapter": adapter,
            "copy_factory": copy_factory,
            "media_source": source,
            "enqueuer": engine.queue,
            "max_per_day": lambda: engine.config.limits().max_contenidos_dia,
        }
        params.update(overrides)
        return DeterministicContentPlanner(**params)

    return build


@pytest.fixture
def planner(
    make_planner: Callable[..., DeterministicContentPlanner],
) -> DeterministicContentPlanner:
    return make_planner()


@pytest.fixture
def runtime(adapter: FakeAdapter, source: FakeSource) -> PlanningRuntime:
    return PlanningRuntime(media_source=source, adapter=adapter)


@pytest.fixture
def app(
    settings: Settings, bootstrap_tokens: list[str], runtime: PlanningRuntime, clock: FixedClock
) -> FastAPI:
    """Aplicación con la Fase 6 instalada (``install_planning``) y el reloj fijo."""
    application = create_app(settings, clock=clock, bootstrap_sink=bootstrap_tokens.append)
    install_planning(application, runtime)
    return application


@pytest.fixture
def api_factory(client: Any, app: FastAPI) -> sessionmaker[Session]:
    """Sesiones sobre la BD de la aplicación (``client`` ya la migró al arrancar)."""
    factory: sessionmaker[Session] = app.state.session_factory
    return factory
