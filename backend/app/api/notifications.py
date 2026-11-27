"""Notificaciones internas y preferencias (``/api/settings/notifications``).

``settings_router`` debe registrarse ANTES de ``app.api.settings.router`` (ruta genérica
``/api/settings/{clave}``); ``install_analytics`` lo hace.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from app.api.health import get_clock
from app.core.audit import AuditService
from app.core.clock import Clock
from app.planning.runtime import AuditKeyDep, SessionRefDep
from app.schemas.notifications import (
    MarkedRead,
    NotificationItem,
    NotificationPage,
    NotificationPrefs,
    NotificationPrefsIn,
    UnreadCount,
)
from app.services.notification_events import get_prefs, set_prefs
from app.services.notification_query import (
    list_notifications,
    mark_all_read,
    mark_read,
    unread_count,
)
from app.storage.db import get_session

router = APIRouter(prefix="/api/notifications", tags=["notificaciones"])
settings_router = APIRouter(prefix="/api/settings/notifications", tags=["notificaciones"])

DbDep = Annotated[Session, Depends(get_session)]
ClockDep = Annotated[Clock, Depends(get_clock)]


@router.get("/unread", response_model=UnreadCount)
def unread(db: DbDep) -> UnreadCount:
    return UnreadCount(count=unread_count(db))


@router.get("", response_model=NotificationPage, response_model_exclude_none=True)
def list_all(
    db: DbDep,
    solo_no_leidas: bool = False,
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> NotificationPage:
    return list_notifications(db, only_unread=solo_no_leidas, page=page, page_size=page_size)


@router.post("/read-all", response_model=MarkedRead)
def read_all(db: DbDep, clock: ClockDep) -> MarkedRead:
    return MarkedRead(marcadas=mark_all_read(db, clock))


@router.post(
    "/{notification_id}/read", response_model=NotificationItem, response_model_exclude_none=True
)
def read_one(
    notification_id: Annotated[int, Path(ge=1)], db: DbDep, clock: ClockDep
) -> NotificationItem:
    return mark_read(db, clock, notification_id)


@settings_router.get("", response_model=NotificationPrefs)
def read_prefs(db: DbDep) -> NotificationPrefs:
    return NotificationPrefs(**get_prefs(db))


@settings_router.put("", response_model=NotificationPrefs)
def update_prefs(
    body: NotificationPrefsIn,
    db: DbDep,
    clock: ClockDep,
    audit_key: AuditKeyDep,
    session_ref: SessionRefDep,
) -> NotificationPrefs:
    prefs = set_prefs(db, body.model_dump())
    AuditService(db, clock, audit_key).record(
        actor="panel",
        action="settings.notifications",
        entity_type="settings",
        entity_id="notificaciones",
        payload={"sesion": session_ref, **prefs},
    )
    db.commit()
    return NotificationPrefs(**prefs)
