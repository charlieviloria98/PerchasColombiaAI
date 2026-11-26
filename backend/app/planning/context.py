"""Construye la entrada inmutable de una franja a partir de la base de datos."""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.automation.slots import SlotCalendar
from app.planning.config import PlannerConfig
from app.planning.domain import SlotInput
from app.planning.stages import make_seed
from app.repositories.commercial_calendar_repository import CommercialCalendarRepository
from app.repositories.planning_repository import PlanningRepository


def slot_label(local_hour: int) -> str:
    """``manana`` antes del mediodía local y ``tarde`` desde las 12:00."""
    return "manana" if local_hour < 12 else "tarde"


def day_bounds_utc(local_day_start: datetime) -> tuple[datetime, datetime]:
    tz = local_day_start.tzinfo
    nxt = datetime.combine(local_day_start.date() + timedelta(days=1), time(0, 0), tzinfo=tz)
    return local_day_start.astimezone(UTC), nxt.astimezone(UTC)


def week_bounds_utc(slot: datetime, tz: ZoneInfo) -> tuple[datetime, datetime]:
    """Semana local de lunes 00:00 a lunes siguiente 00:00 (en UTC)."""
    local = slot.astimezone(tz)
    monday = local.date() - timedelta(days=local.weekday())
    start = datetime.combine(monday, time(0, 0), tzinfo=tz)
    end = datetime.combine(monday + timedelta(days=7), time(0, 0), tzinfo=tz)
    return start.astimezone(UTC), end.astimezone(UTC)


def build_slot_input(
    session: Session, slot: datetime, tz: ZoneInfo, config: PlannerConfig
) -> SlotInput:
    repo = PlanningRepository(session)
    local = slot.astimezone(tz)
    day = local.date()
    day_start, day_end = day_bounds_utc(datetime.combine(day, time(0, 0), tzinfo=tz))
    week_start, week_end = week_bounds_utc(slot, tz)

    season: dict[str, list[str]] = {}
    for event in CommercialCalendarRepository(session).upcoming_events(day):
        for slug in event.suggested_categories or []:
            names = season.setdefault(slug, [])
            if event.name not in names:
                names.append(event.name)

    key = SlotCalendar.slot_key(slot)
    return SlotInput(
        slot=slot,
        slot_key=key,
        local_day=day,
        weekday=local.weekday(),
        slot_label=slot_label(local.hour),
        seed=make_seed(key),
        config=config,
        candidates=tuple(repo.candidates()),
        campaigns=tuple(
            repo.campaigns(
                local_day=day, at=slot, week_start=week_start, week_end=week_end, config=config
            )
        ),
        weights=repo.weights(),
        history=tuple(repo.history(slot, config.ventana_historial)),
        admin_rules=tuple(repo.admin_rules()),
        season={slug: tuple(sorted(names)) for slug, names in season.items()},
        used_today=frozenset(
            media_id
            for _, media_id in repo.originals_between(day_start, day_end)
            if media_id is not None
        ),
    )
