"""Fixtures del motor de IA: reloj fijo, red desactivada y router de IA antes del genérico."""

from __future__ import annotations

import socket
from typing import Any

import pytest
from fastapi import FastAPI

from app.api.ai_settings import router as ai_router
from app.core.clock import FixedClock
from tests.ai.helpers import NOW


@pytest.fixture(autouse=True)
def _sin_red(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ninguna prueba de IA puede abrir un socket hacia fuera (NUNCA llamadas reales)."""
    real_connect = socket.socket.connect

    def guarded(self: socket.socket, address: Any) -> None:
        host = address[0] if isinstance(address, tuple) else None
        if host is not None and host not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError(f"Las pruebas de IA no pueden usar la red ({host})")
        real_connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", guarded)


@pytest.fixture(autouse=True)
def _sin_esperas(monkeypatch: pytest.MonkeyPatch) -> None:
    """El SDK duerme entre reintentos (backoff): en pruebas no se espera."""
    monkeypatch.setattr("time.sleep", lambda _seconds: None)


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(NOW)


@pytest.fixture
def app(app: FastAPI) -> FastAPI:
    """La app de pruebas con el router de IA registrado ANTES que el genérico de settings."""
    before = list(app.router.routes)
    app.include_router(ai_router)
    added = [r for r in app.router.routes if r not in before]
    app.router.routes[:] = added + before
    return app
