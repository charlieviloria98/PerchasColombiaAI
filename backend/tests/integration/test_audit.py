from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DatabaseError
from sqlalchemy.orm import Session

from app.core.audit import AuditService, verify_chain
from app.core.clock import FixedClock
from app.models import AuditEvent
from app.models.audit import GENESIS_HASH


@pytest.fixture
def service(session: Session) -> AuditService:
    return AuditService(session, FixedClock(datetime(2027, 3, 1, 15, tzinfo=UTC)))


def _fill(service: AuditService, session: Session, n: int = 4) -> None:
    for i in range(n):
        service.record(
            actor="sistema",
            action="PRUEBA",
            entity_type="x",
            entity_id=str(i),
            payload={"i": i, "z": "ñ"},
        )
    session.commit()


def test_cadena_vacia_y_valida(service: AuditService, session: Session) -> None:
    assert verify_chain(session).ok
    _fill(service, session)
    result = verify_chain(session)
    assert result.ok
    assert result.checked == 4


def test_encadenado(service: AuditService, session: Session) -> None:
    _fill(service, session, 3)
    events = list(session.scalars(select(AuditEvent).order_by(AuditEvent.id)))
    assert events[0].prev_hash == GENESIS_HASH
    assert events[1].prev_hash == events[0].hash
    assert events[2].prev_hash == events[1].hash
    assert len({e.hash for e in events}) == 3


def test_triggers_impiden_update_y_delete(service: AuditService, session: Session) -> None:
    _fill(service, session)
    with pytest.raises(DatabaseError, match="inmutable"):
        session.execute(text("UPDATE audit_events SET actor='x' WHERE id=1"))
    session.rollback()
    with pytest.raises(DatabaseError, match="inmutable"):
        session.execute(text("DELETE FROM audit_events WHERE id=1"))
    session.rollback()
    assert verify_chain(session).ok


def _bypass(session: Session, sql: str) -> None:
    """Simula a un atacante con acceso al archivo: quita los triggers y altera la BD."""
    session.execute(text("DROP TRIGGER trg_audit_events_no_update"))
    session.execute(text("DROP TRIGGER trg_audit_events_no_delete"))
    session.execute(text(sql))
    session.commit()


def test_detecta_contenido_alterado(service: AuditService, session: Session) -> None:
    _fill(service, session)
    _bypass(session, "UPDATE audit_events SET actor='intruso' WHERE id=2")
    result = verify_chain(session)
    assert not result.ok
    assert result.broken_event_id == 2
    assert result.checked == 1


def test_detecta_payload_alterado(service: AuditService, session: Session) -> None:
    _fill(service, session)
    _bypass(session, """UPDATE audit_events SET payload='{"i": 99}' WHERE id=3""")
    assert verify_chain(session).broken_event_id == 3


def test_detecta_evento_eliminado(service: AuditService, session: Session) -> None:
    _fill(service, session)
    _bypass(session, "DELETE FROM audit_events WHERE id=2")
    result = verify_chain(session)
    assert not result.ok
    assert result.broken_event_id == 3


def test_detecta_eslabon_reencadenado(service: AuditService, session: Session) -> None:
    _fill(service, session)
    _bypass(session, "UPDATE audit_events SET prev_hash='" + "a" * 64 + "' WHERE id=2")
    assert not verify_chain(session).ok
