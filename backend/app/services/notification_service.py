"""Notificaciones del panel (el texto pasa por el filtro de redacción: F9-06)."""

from __future__ import annotations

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
