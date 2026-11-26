"""Reloj inyectable para poder probar todo lo que depende del tiempo."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Protocol
from zoneinfo import ZoneInfo

from app.core.config import TIMEZONE


class Clock(Protocol):
    """Puerto de tiempo. ``now()`` devuelve siempre un datetime consciente en UTC."""

    def now(self) -> datetime: ...


class SystemClock:
    """Reloj real del sistema."""

    def now(self) -> datetime:
        return datetime.now(UTC)


class FixedClock:
    """Reloj controlable para pruebas."""

    def __init__(self, current: datetime) -> None:
        self._current = self._normalize(current)

    @staticmethod
    def _normalize(current: datetime) -> datetime:
        if current.tzinfo is None:
            raise ValueError("FixedClock exige un datetime con zona horaria")
        return current.astimezone(UTC)

    def now(self) -> datetime:
        return self._current

    def set(self, current: datetime) -> None:
        self._current = self._normalize(current)

    def advance(self, delta: timedelta) -> None:
        self._current += delta


def to_local(moment: datetime, tz_name: str = TIMEZONE) -> datetime:
    """Convierte a la zona de presentación (America/Bogota). Solo para mostrar/programar."""
    return moment.astimezone(ZoneInfo(tz_name))
