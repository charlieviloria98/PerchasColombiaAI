"""Sincronización OPCIONAL y de solo escritura hacia Google Calendar (ADR-013).

- Calendario dedicado «Perchas – Publicaciones» (scope ``calendar.app.created``: la app solo ve
  los calendarios que ella misma creó; nunca el calendario personal del dueño).
- Eventos de publicaciones programadas y de campañas, con IDs propios (``perchas`` + hash del
  origen): insertar es idempotente (si el ID ya existe se actualiza) y no hace falta leer nada.
- Solo corre si el dueño conectó Calendar (scope concedido) y no lo desactivó.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import to_local
from app.core.config import TIMEZONE
from app.core.errors import AppError
from app.core.logging import redact_text
from app.integrations.google.api import GoogleApi
from app.integrations.google.constants import (
    CALENDAR_SUMMARY,
    KEY_CALENDAR,
    SCOPE_CALENDAR_APP,
)
from app.integrations.google.errors import (
    DriveNotFoundError,
    GoogleNotConnectedError,
    GoogleReauthRequiredError,
    GoogleScopeMissingError,
)
from app.integrations.google.runtime import GoogleRuntime
from app.models.campaigns import Campaign
from app.models.enums import CampaignStatus, PublishStatus
from app.models.publishing import Post, PostTarget
from app.repositories.google_state_repository import GoogleStateRepository

logger = logging.getLogger(__name__)

POST_DURATION = timedelta(minutes=30)
WINDOW_BACK = timedelta(days=7)
WINDOW_AHEAD = timedelta(days=90)
_POST_STATUSES = (
    PublishStatus.PENDIENTE,
    PublishStatus.PROGRAMADO,
    PublishStatus.PROCESANDO,
    PublishStatus.REPROGRAMADO,
    PublishStatus.PUBLICADO,
)


@dataclass
class CalendarSyncResult:
    creados: int = 0
    actualizados: int = 0
    eliminados: int = 0
    sin_cambios: int = 0


def event_id_for(key: str) -> str:
    """ID propio del evento: solo ``a-v`` y ``0-9`` (requisito de Google), estable por origen."""
    return "perchas" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:32]


def _one_line(text: str, limit: int) -> str:
    return redact_text(" ".join(text.split()))[:limit]


def _body_hash(body: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode("utf-8")).hexdigest()


class CalendarSyncService:
    def __init__(self, runtime: GoogleRuntime) -> None:
        self._rt = runtime

    # -- activación ----------------------------------------------------------------------------
    def is_enabled(self) -> bool:
        """Solo si el dueño conectó Calendar (scope concedido) y no lo desactivó."""
        if SCOPE_CALENDAR_APP not in self._rt.auth.granted_scopes():
            return False
        with self._rt.session_factory() as session:
            state = GoogleStateRepository(session).get(KEY_CALENDAR)
        return bool(state.get("activo", True))

    def set_enabled(self, enabled: bool, *, actor: str, session_ref: str | None) -> bool:
        if enabled:
            self._rt.auth.require_scope(SCOPE_CALENDAR_APP)
        with self._rt.session_factory() as session:
            GoogleStateRepository(session).update(KEY_CALENDAR, activo=enabled)
            self._rt.audit(
                session,
                actor=actor,
                action="calendar.enabled" if enabled else "calendar.disabled",
                entity_type="calendar",
                entity_id=None,
                payload={"session": session_ref},
            )
            session.commit()
        return enabled

    # -- origen de datos -------------------------------------------------------------------------
    def desired_events(self, session: Session) -> dict[str, dict[str, Any]]:
        now = self._rt.clock.now()
        low, high = now - WINDOW_BACK, now + WINDOW_AHEAD
        events: dict[str, dict[str, Any]] = {}
        rows = session.execute(
            select(PostTarget, Post)
            .join(Post, Post.id == PostTarget.post_id)
            .where(
                PostTarget.scheduled_for.is_not(None),
                PostTarget.scheduled_for >= low,
                PostTarget.scheduled_for <= high,
                PostTarget.status.in_(_POST_STATUSES),
            )
        ).all()
        for target, post in rows:
            if target.scheduled_for is None:
                continue
            start = to_local(target.scheduled_for)
            prefix = "[SIMULADOR] " if target.is_simulated else ""
            if target.status == PublishStatus.PUBLICADO:
                prefix += "(Publicada) "
            caption = _one_line(post.caption or "", 50)
            summary = f"{prefix}{target.platform.value.title()}: {caption}".rstrip(": ")
            events[event_id_for(f"post_target:{target.id}")] = {
                "summary": summary,
                "description": "Publicación programada por Perchas Colombia AI.",
                "start": {"dateTime": start.isoformat(), "timeZone": TIMEZONE},
                "end": {"dateTime": (start + POST_DURATION).isoformat(), "timeZone": TIMEZONE},
                "reminders": {"useDefault": False},
            }
        campaigns = session.scalars(
            select(Campaign).where(
                Campaign.status != CampaignStatus.FINALIZADA,
                (Campaign.starts_on.is_not(None)) | (Campaign.ends_on.is_not(None)),
            )
        )
        for camp in campaigns:
            first: date = camp.starts_on or camp.ends_on  # type: ignore[assignment]
            last: date = camp.ends_on or camp.starts_on  # type: ignore[assignment]
            if last < low.date() or first > high.date():
                continue
            events[event_id_for(f"campaign:{camp.id}")] = {
                "summary": f"Campaña: {_one_line(camp.name, 80)}",
                "description": "Campaña registrada en Perchas Colombia AI.",
                "start": {"date": first.isoformat()},
                "end": {"date": (max(last, first) + timedelta(days=1)).isoformat()},
                "reminders": {"useDefault": False},
            }
        return events

    # -- sincronización ----------------------------------------------------------------------------
    async def sync(self) -> CalendarSyncResult:
        self._rt.auth.require_scope(SCOPE_CALENDAR_APP)
        if not self.is_enabled():
            raise GoogleScopeMissingError("El calendario de Google está desactivado.")
        with self._rt.session_factory() as session:
            desired = self.desired_events(session)
            state = GoogleStateRepository(session).get(KEY_CALENDAR)
        known: dict[str, str] = {}
        result = CalendarSyncResult()
        failure: AppError | None = None
        async with self._rt.open_http() as http:
            api = GoogleApi(http, self._rt.auth, self._rt.sleep)
            calendar_id = await self._ensure_calendar(api, state)
            known = dict(state.get("eventos", {}))
            try:
                for event_id, body in desired.items():
                    digest = _body_hash(body)
                    if known.get(event_id) == digest:
                        result.sin_cambios += 1
                        continue
                    action = await api.calendar_upsert_event(calendar_id, event_id, body)
                    known[event_id] = digest
                    if action == "creado":
                        result.creados += 1
                    else:
                        result.actualizados += 1
                for event_id in [e for e in known if e not in desired]:
                    await api.calendar_delete_event(calendar_id, event_id)
                    del known[event_id]
                    result.eliminados += 1
            except AppError as exc:
                failure = exc  # se guarda lo avanzado y se vuelve a lanzar
        with self._rt.session_factory() as session:
            repo = GoogleStateRepository(session)
            repo.update(
                KEY_CALENDAR,
                calendar_id=calendar_id,
                eventos=known,
                ultima_sincronizacion=self._rt.clock.now().isoformat(),
            )
            if failure is None:
                self._rt.audit(
                    session,
                    actor="sistema",
                    action="calendar.sync",
                    entity_type="calendar",
                    entity_id=None,
                    payload=asdict(result),
                )
            session.commit()
        if failure is not None:
            raise failure
        return result

    async def _ensure_calendar(self, api: GoogleApi, state: dict[str, Any]) -> str:
        existing = state.get("calendar_id")
        if isinstance(existing, str) and existing:
            try:
                if await api.calendar_event_exists(existing):
                    return existing
            except DriveNotFoundError:
                pass
            state["eventos"] = {}  # el calendario se borró: hay que recrear todo
        created = await api.calendar_insert(CALENDAR_SUMMARY, TIMEZONE)
        state["calendar_id"] = created
        state["eventos"] = {}
        with self._rt.session_factory() as session:
            repo = GoogleStateRepository(session)
            repo.update(KEY_CALENDAR, calendar_id=created, eventos={})
            session.commit()
        return created

    def run_job(self) -> CalendarSyncResult | None:
        """Función SÍNCRONA para el scheduler. Nunca lanza; inactiva si Calendar no está activo."""
        try:
            if not self.is_enabled():
                return None
            return asyncio.run(self.sync())
        except (GoogleNotConnectedError, GoogleReauthRequiredError, GoogleScopeMissingError):
            return None
        except Exception:
            logger.exception("Calendar: falló la sincronización periódica")
            return None
