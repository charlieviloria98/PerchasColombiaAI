"""Notificaciones del panel (el texto pasa por el filtro de redacción: F9-06)."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import Clock
from app.core.logging import redact_text
from app.models.ai_analytics import Notification
from app.models.enums import NotificationLevel


def create_notification(
    session: Session,
    clock: Clock,
    *,
    level: NotificationLevel,
    title: str,
    message: str,
    entity_type: str | None = None,
    entity_id: str | None = None,
) -> Notification:
    """Crea una notificación (el llamador hace commit). Título y mensaje se redactan."""
    now = clock.now()
    notification = Notification(
        level=level,
        title=redact_text(title)[:200],
        message=redact_text(message),
        entity_type=entity_type,
        entity_id=entity_id,
        created_at=now,
        updated_at=now,
    )
    session.add(notification)
    session.flush()
    return notification


def create_notification_once(
    session: Session,
    clock: Clock,
    *,
    level: NotificationLevel,
    title: str,
    message: str,
    entity_type: str,
    entity_id: str,
    same_title: bool = True,
) -> Notification | None:
    """Como ``create_notification`` pero sin repetir un aviso idéntico que siga sin leer.

    Evita llenar el panel de avisos iguales (p. ej. una publicación con varias redes). Devuelve
    ``None`` si ya había uno sin leer para la misma entidad (y el mismo título, si ``same_title``).
    """
    stmt = select(Notification.id).where(
        Notification.entity_type == entity_type,
        Notification.entity_id == entity_id,
        Notification.read_at.is_(None),
    )
    if same_title:
        stmt = stmt.where(Notification.title == redact_text(title)[:200])
    if session.scalars(stmt).first() is not None:
        return None
    return create_notification(
        session,
        clock,
        level=level,
        title=title,
        message=message,
        entity_type=entity_type,
        entity_id=entity_id,
    )
