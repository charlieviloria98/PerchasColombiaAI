"""Aviso de reconexión de Google: uno sin leer como mucho y, leído, no más de uno al día."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.clock import FixedClock
from app.models.ai_analytics import Notification
from app.models.enums import NotificationLevel
from app.services.google_reauth_notice import (
    GOOGLE_REAUTH_NOTICE_ENTITY,
    GOOGLE_REAUTH_NOTICE_MESSAGE,
    ensure_google_reauth_notice,
)

NOW = datetime(2026, 12, 10, 15, 0, tzinfo=UTC)


def _all(factory: sessionmaker[Session]) -> list[Notification]:
    with factory() as s:
        return list(
            s.scalars(
                select(Notification).where(Notification.entity_type == GOOGLE_REAUTH_NOTICE_ENTITY)
            )
        )


def _ensure(factory: sessionmaker[Session], clock: FixedClock) -> Notification | None:
    with factory() as s:
        created = ensure_google_reauth_notice(s, clock)
        s.commit()
        return created


def test_crea_el_aviso_con_el_texto_pedido(session_factory: sessionmaker[Session]) -> None:
    clock = FixedClock(NOW)
    assert _ensure(session_factory, clock) is not None
    (row,) = _all(session_factory)
    assert row.message == GOOGLE_REAUTH_NOTICE_MESSAGE
    assert "Volver a conectar con Google" in row.message
    assert row.level is NotificationLevel.CRITICA


def test_sin_leer_no_se_duplica(session_factory: sessionmaker[Session]) -> None:
    clock = FixedClock(NOW)
    _ensure(session_factory, clock)
    clock.set(NOW + timedelta(days=3))
    assert _ensure(session_factory, clock) is None
    assert len(_all(session_factory)) == 1


def test_leido_se_repite_como_mucho_una_vez_al_dia(session_factory: sessionmaker[Session]) -> None:
    clock = FixedClock(NOW)
    _ensure(session_factory, clock)
    with session_factory() as s:
        for row in s.scalars(select(Notification)):
            row.read_at = NOW + timedelta(minutes=5)
        s.commit()
    clock.set(NOW + timedelta(hours=23))
    assert _ensure(session_factory, clock) is None
    clock.set(NOW + timedelta(hours=24, minutes=1))
    assert _ensure(session_factory, clock) is not None
    assert len(_all(session_factory)) == 2


def test_respeta_el_aviso_sin_leer_de_mark_reauth(session_factory: sessionmaker[Session]) -> None:
    """``mark_reauth`` usa la misma entidad: si su aviso sigue sin leer, no se crea otro."""
    clock = FixedClock(NOW)
    with session_factory() as s:
        s.add(
            Notification(
                level=NotificationLevel.CRITICA,
                title="Vuelva a conectar Google Drive",
                message="x",
                entity_type=GOOGLE_REAUTH_NOTICE_ENTITY,
                entity_id="drive",
                created_at=NOW - timedelta(days=5),
                updated_at=NOW - timedelta(days=5),
            )
        )
        s.commit()
    assert _ensure(session_factory, clock) is None
