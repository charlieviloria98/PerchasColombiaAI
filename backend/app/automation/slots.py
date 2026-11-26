"""Franjas de publicación (setting ``horarios``) en la zona America/Bogota.

Las franjas se calculan con ``zoneinfo``; la BD y los trabajos siempre en UTC. Todas las
funciones son puras respecto al reloj inyectado.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.core.config import TIMEZONE


@dataclass(frozen=True)
class ScheduleConfig:
    horas: tuple[str, ...]
    zona_horaria: str = TIMEZONE

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.zona_horaria)

    def times(self) -> list[time]:
        parsed = [time(int(h[:2]), int(h[3:5])) for h in self.horas]
        return sorted(parsed)


class SlotCalendar:
    """Calcula franjas concretas (instantes UTC) a partir de las horas locales."""

    def __init__(self, config: ScheduleConfig) -> None:
        self._config = config

    @property
    def config(self) -> ScheduleConfig:
        return self._config

    def local_day(self, moment: datetime) -> date:
        return moment.astimezone(self._config.tz).date()

    def day_bounds(self, moment: datetime) -> tuple[datetime, datetime]:
        """Inicio y fin (UTC) del día local que contiene ``moment``."""
        tz = self._config.tz
        day = moment.astimezone(tz).date()
        start = datetime.combine(day, time(0, 0), tzinfo=tz)
        end = datetime.combine(day + timedelta(days=1), time(0, 0), tzinfo=tz)
        return start.astimezone(UTC), end.astimezone(UTC)

    def slots_on(self, day: date) -> list[datetime]:
        tz = self._config.tz
        return [datetime.combine(day, t, tzinfo=tz).astimezone(UTC) for t in self._config.times()]

    def iter_slots(self, start: datetime) -> Iterator[datetime]:
        """Franjas con instante ``>= start`` en orden cronológico (sin fin)."""
        day = self.local_day(start)
        while True:
            for slot in self.slots_on(day):
                if slot >= start:
                    yield slot
            day += timedelta(days=1)

    def next_slot_at_or_after(self, moment: datetime) -> datetime:
        return next(self.iter_slots(moment))

    def next_slot_after(self, moment: datetime) -> datetime:
        """Primera franja estrictamente posterior a ``moment``."""
        for slot in self.iter_slots(moment):
            if slot > moment:
                return slot
        raise RuntimeError("inalcanzable")  # pragma: no cover

    @staticmethod
    def slot_key(slot: datetime) -> str:
        return slot.astimezone(UTC).strftime("%Y-%m-%dT%H:%MZ")
