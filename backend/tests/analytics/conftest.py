"""Fixtures de la Fase 9: reloj fijo, aplicación con ``install_analytics`` y red bloqueada."""

from __future__ import annotations

import socket
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session, sessionmaker

from app.analytics.runtime import AnalyticsRuntime
from app.analytics.wiring import install_analytics
from app.core.clock import FixedClock
from app.core.config import Settings
from app.main import create_app
from tests.analytics.helpers import NOW


@pytest.fixture(autouse=True)
def _sin_red(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ninguna prueba de la Fase 9 puede abrir un socket hacia fuera (F9-05)."""
    real_connect = socket.socket.connect

    def guarded(self: socket.socket, address: Any) -> None:
        host = address[0] if isinstance(address, tuple) else None
        if host is not None and host not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError(f"Las pruebas de la Fase 9 no pueden usar la red ({host})")
        real_connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", guarded)


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(NOW)


@pytest.fixture
def runtime() -> AnalyticsRuntime:
    return AnalyticsRuntime()


@pytest.fixture
def app(
    settings: Settings,
    bootstrap_tokens: list[str],
    clock: FixedClock,
    runtime: AnalyticsRuntime,
) -> FastAPI:
    application = create_app(settings, clock=clock, bootstrap_sink=bootstrap_tokens.append)
    install_analytics(application, runtime)
    return application


@pytest.fixture
def factory(client: Any, app: FastAPI) -> sessionmaker[Session]:
    """Sesiones sobre la BD de la aplicación (``client`` ya la migró al arrancar)."""
    result: sessionmaker[Session] = app.state.session_factory
    return result
