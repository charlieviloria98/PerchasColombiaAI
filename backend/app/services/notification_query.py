"""Lectura y marcado de notificaciones para el panel."""

from __future__ import annotations

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.clock import Clock
from app.core.errors import NotFoundError
from app.models.ai_analytics import Notification
from app.schemas.notifications import NotificationItem, NotificationPage

_LEVELS = {"INFO": "info", "ADVERTENCIA": "advertencia", "ERROR": "error", "CRITICA": "critica"}


def _item(row: Notification) -> NotificationItem:
    return NotificationItem(
        id=row.id,
        nivel=_LEVELS[row.level.value],  # type: ignore[arg-type]
        titulo=row.title,
        mensaje=row.message,
        creada_en=row.created_at.isoformat(),
        leida=row.read_at is not None,
        entidad=row.entity_type,
    )


def unread_count(session: Session) -> int:
    return int(
        session.scalar(select(func.count(Notification.id)).where(Notification.read_at.is_(None)))
        or 0
    )


def list_notifications(
    session: Session, *, only_unread: bool, page: int, page_size: int
) -> NotificationPage:
    base = select(Notification)
    if only_unread:
        base = base.where(Notification.read_at.is_(None))
    total = session.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = session.scalars(
        base.order_by(Notification.id.desc()).offset((page - 1) * page_size).limit(page_size)
    )
    return NotificationPage(
        items=[_item(r) for r in rows], total=int(total), page=page, page_size=page_size
    )


def mark_read(session: Session, clock: Clock, notification_id: int) -> NotificationItem:
    row = session.get(Notification, notification_id)
    if row is None:
        raise NotFoundError("No se encontró la notificación.")
    if row.read_at is None:
        row.read_at = clock.now()
        session.commit()
    return _item(row)


def mark_all_read(session: Session, clock: Clock) -> int:
    result = session.execute(
        update(Notification)
        .where(Notification.read_at.is_(None))
        .values(read_at=clock.now())
        .execution_options(synchronize_session=False)
    )
    session.commit()
    return int(result.rowcount or 0)  # type: ignore[attr-defined]
