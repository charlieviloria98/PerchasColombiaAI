"""Estado de la conexión de Fuentes autorizadas (caché de 10 min, solo lecturas gratuitas)."""

from __future__ import annotations

import threading
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Final

from app.core.clock import Clock
from app.fuentes import constants as k
from app.fuentes.provider import (
    CONEXION_INACTIVA,
    FALTA_DRIVE,
    NO_VERIFICADO,
    OK,
    SALDO_AGOTADO,
    Discovery,
)

MESSAGES: Final[dict[str, str]] = {
    "SIN_CLAVE_COMPOSIO": "Falta la clave de Composio",
    "FALTA_SCRAPECREATORS": "Falta conectar ScrapeCreators en Composio",
    "CONEXION_INACTIVA": "La conexión de ScrapeCreators no está activa: reconéctela en Composio",
    "VARIAS_CONEXIONES": "Hay varias conexiones de ScrapeCreators: deje una sola",
    "SALDO_AGOTADO": "Se agotó el saldo de ScrapeCreators: la lectura queda en pausa este mes",
    "FALTA_DRIVE": "Falta conectar Google Drive y elegir la carpeta raíz",
    "OK": "Conexión lista",
    "NO_VERIFICADO": "Aún no se ha verificado la conexión",
}

Discoverer = Callable[[], Coroutine[Any, Any, Discovery]]


@dataclass(frozen=True)
class ConnectionState:
    estado: str
    mensaje: str
    account_id: str | None = None


def _state(estado: str, account_id: str | None = None) -> ConnectionState:
    return ConnectionState(estado, MESSAGES[estado], account_id)


class ConnectionStatus:
    """Resuelve el estado y lo guarda 10 min. ``peek`` nunca llama a Composio."""

    def __init__(
        self,
        discover: Discoverer,
        drive_ready: Callable[[], bool],
        clock: Clock,
        run: Callable[[Coroutine[Any, Any, Discovery]], Discovery],
    ) -> None:
        self._discover = discover
        self._drive_ready = drive_ready
        self._clock = clock
        self._run = run
        self._lock = threading.Lock()
        self._cached: ConnectionState | None = None
        self._at: datetime | None = None
        self._override: str | None = None

    def peek(self) -> ConnectionState:
        return self._cached or _state(NO_VERIFICADO)

    def set_override(self, estado: str | None) -> None:
        """Estado forzado por un error de la lectura (saldo agotado, conexión inactiva)."""
        with self._lock:
            self._override = estado
            self._at = None
            if estado is not None:
                self._cached = _state(estado)

    def get(
        self, *, max_age_seconds: int = k.CONNECTION_CACHE_SECONDS, force: bool = False
    ) -> ConnectionState:
        now = self._clock.now()
        with self._lock:
            fresh = (
                self._cached is not None
                and self._at is not None
                and now - self._at < timedelta(seconds=max_age_seconds)
            )
            if fresh and not force and self._cached is not None:
                return self._cached
            if (
                force
                and self._cached is not None
                and self._at is not None
                and now - self._at < timedelta(seconds=k.CONNECTION_MIN_INTERVAL_SECONDS)
            ):
                return self._cached
            state = self._resolve()
            self._cached, self._at = state, now
            return state

    def _resolve(self) -> ConnectionState:
        if self._override in (SALDO_AGOTADO,):
            return _state(self._override)
        try:
            found = self._run(self._discover())
        except Exception:
            return _state(NO_VERIFICADO)
        if found.estado != OK:
            return _state(found.estado)
        if self._override == CONEXION_INACTIVA:
            self._override = None
        if not self._drive_ready():
            return _state(FALTA_DRIVE, found.account_id)
        return _state(OK, found.account_id)
