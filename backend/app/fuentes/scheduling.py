"""Búsqueda de hueco para una pieza de fuente (réplica acotada de las reglas del planificador).

La pieza se programa en una franja habitual + 90 min (así no choca con las franjas del
planificador), entre ``ahora + anticipación`` y ``ahora + horizonte``, respetando:

* ``max_contenidos_dia`` contenidos originales por día local (límite del motor);
* ``max_por_red_dia`` publicaciones por red en cualquier ventana de 24 h;
* separación mínima de 60 min entre publicaciones de la misma red;
* ``max_piezas_por_dia`` piezas de fuentes por día local.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy.orm import Session

from app.automation.config import EffectiveLimits
from app.automation.constants import HARD_MIN_SEPARATION
from app.automation.slots import ScheduleConfig, SlotCalendar
from app.fuentes import constants as k
from app.fuentes.repository import FuentesConfig, FuentesRepository
from app.models.enums import Platform
from app.repositories.planning_repository import PlanningRepository

DAY = timedelta(hours=24)


def _day_bounds(tz_day: date, schedule: ScheduleConfig) -> tuple[datetime, datetime]:
    tz = schedule.tz
    start = datetime.combine(tz_day, time(0, 0), tzinfo=tz)
    end = datetime.combine(tz_day + timedelta(days=1), time(0, 0), tzinfo=tz)
    return start.astimezone(UTC), end.astimezone(UTC)


def _window_ok(times: list[datetime], candidate: datetime, max_per_24h: int) -> bool:
    """``True`` si ``candidate`` no deja más de ``max_per_24h`` en ninguna ventana de 24 h."""
    if max_per_24h <= 0:
        return False
    ordered = sorted([*times, candidate])
    for i, start in enumerate(ordered):
        inside = [t for t in ordered[i:] if t < start + DAY]
        if candidate in inside and len(inside) > max_per_24h:
            return False
    return True


def find_free_time(
    session: Session,
    config: ScheduleConfig,
    limits: EffectiveLimits,
    platforms: Sequence[Platform],
    now: datetime,
    source_config: FuentesConfig | None = None,
    *,
    taken: Sequence[datetime] = (),
) -> datetime | None:
    """Primer hueco libre (UTC) o ``None`` si no lo hay dentro del horizonte.

    ``taken`` permite reservar huecos ya elegidos en la misma lectura (aún sin guardar).
    """
    cfg = source_config or FuentesConfig()
    planning = PlanningRepository(session)
    fuentes = FuentesRepository(session)
    calendar = SlotCalendar(config)
    earliest = now + timedelta(hours=cfg.anticipacion_min_horas)
    latest = now + timedelta(days=cfg.horizonte_max_dias)
    separation = HARD_MIN_SEPARATION
    first_day = calendar.local_day(now)
    for offset in range(cfg.horizonte_max_dias + 2):
        day = first_day + timedelta(days=offset)
        day_start, day_end = _day_bounds(day, config)
        originals = len(planning.originals_between(day_start, day_end))
        pieces = len(fuentes.posts_from_sources_between(day_start, day_end)) + sum(
            1 for t in taken if day_start <= t < day_end
        )
        for slot in calendar.slots_on(day):
            candidate = slot + timedelta(minutes=k.SLOT_OFFSET_MINUTES)
            if candidate < earliest or candidate > latest:
                continue
            extra_today = sum(1 for t in taken if day_start <= t < day_end)
            if originals + extra_today >= limits.max_contenidos_dia:
                continue
            if pieces >= cfg.max_piezas_por_dia:
                continue
            if all(
                _platform_free(planning, p, candidate, limits.max_por_red_dia, separation, taken)
                for p in platforms
            ):
                return candidate
    return None


def _platform_free(
    planning: PlanningRepository,
    platform: Platform,
    candidate: datetime,
    max_per_24h: int,
    separation: timedelta,
    taken: Sequence[datetime],
) -> bool:
    existing = planning.platform_times(platform, candidate - DAY, candidate + DAY)
    existing = [*existing, *(t for t in taken if abs(t - candidate) < DAY)]
    if any(abs(t - candidate) < separation for t in existing):
        return False
    return _window_ok(existing, candidate, max_per_24h)
