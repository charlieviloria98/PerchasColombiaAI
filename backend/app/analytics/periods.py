"""Periodos de análisis (semana ISO y mes) en America/Bogota, expresados en UTC."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from app.core.clock import Clock
from app.core.config import TIMEZONE

Kind = Literal["semanal", "mensual"]
_TZ = ZoneInfo(TIMEZONE)


@dataclass(frozen=True)
class Period:
    kind: Kind
    first_day: date  # primer día local (incluido)
    last_day: date  # último día local (incluido)
    label: str

    @property
    def start(self) -> datetime:
        return datetime.combine(self.first_day, time.min, tzinfo=_TZ).astimezone(UTC)

    @property
    def end(self) -> datetime:
        """Fin exclusivo (medianoche local del día siguiente al último)."""
        return datetime.combine(self.last_day + timedelta(days=1), time.min, tzinfo=_TZ).astimezone(
            UTC
        )


def local_today(clock: Clock) -> date:
    return clock.now().astimezone(_TZ).date()


def week_period(day: date) -> Period:
    monday = day - timedelta(days=day.weekday())
    iso = monday.isocalendar()
    return Period("semanal", monday, monday + timedelta(days=6), f"{iso.year}-W{iso.week:02d}")


def month_period(day: date) -> Period:
    first = day.replace(day=1)
    nxt = date(first.year + (first.month == 12), first.month % 12 + 1, 1)
    return Period("mensual", first, nxt - timedelta(days=1), f"{first.year}-{first.month:02d}")


def period_of(kind: Kind, day: date) -> Period:
    return week_period(day) if kind == "semanal" else month_period(day)


def previous_period(period: Period) -> Period:
    return period_of(period.kind, period.first_day - timedelta(days=1))


def last_completed(kind: Kind, clock: Clock) -> Period:
    """El último periodo ya terminado (la semana o el mes anterior al actual)."""
    return previous_period(period_of(kind, local_today(clock)))
