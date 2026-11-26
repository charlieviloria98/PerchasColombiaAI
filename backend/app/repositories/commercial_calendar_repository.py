"""Acceso a la tabla ``commercial_calendar``."""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.ai_analytics import CommercialCalendar
from app.planning.calendar_rules import CalendarEntry

MAX_LEAD_DAYS = 120


class CommercialCalendarRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def between(self, start: date, end: date) -> list[CommercialCalendar]:
        """Fechas con ``start <= día <= end`` (ambos inclusive)."""
        return list(
            self._session.scalars(
                select(CommercialCalendar)
                .where(CommercialCalendar.day >= start, CommercialCalendar.day <= end)
                .order_by(CommercialCalendar.day, CommercialCalendar.name)
            )
        )

    def years_present(self) -> set[int]:
        days = self._session.scalars(select(CommercialCalendar.day)).all()
        return {d.year for d in days}

    def upsert(self, entry: CalendarEntry) -> bool:
        """Inserta o refresca una fecha (clave: día + nombre). Devuelve ``True`` si es nueva."""
        row = self._session.scalars(
            select(CommercialCalendar).where(
                CommercialCalendar.day == entry.day, CommercialCalendar.name == entry.name
            )
        ).first()
        created = row is None
        if row is None:
            row = CommercialCalendar(day=entry.day, name=entry.name, kind=entry.kind)
            self._session.add(row)
        row.kind = entry.kind
        row.region = entry.region
        row.relevance = entry.relevance
        row.source = entry.source[:200]
        row.rule = entry.rule[:300]
        row.verified = entry.verified
        row.event_key = entry.event_key
        row.suggested_categories = list(entry.categories) if entry.categories else None
        row.lead_days = entry.lead_days
        return created

    def upcoming_events(self, local_day: date) -> list[CommercialCalendar]:
        """Eventos con ``event_key`` cuya ventana de anticipación incluye ``local_day``."""
        rows = self._session.scalars(
            select(CommercialCalendar)
            .where(
                CommercialCalendar.event_key.is_not(None),
                CommercialCalendar.day >= local_day,
                CommercialCalendar.day <= local_day + timedelta(days=MAX_LEAD_DAYS),
            )
            .order_by(CommercialCalendar.day, CommercialCalendar.id)
        )
        return [
            r
            for r in rows
            if r.lead_days is not None and r.day - timedelta(days=r.lead_days) <= local_day
        ]
