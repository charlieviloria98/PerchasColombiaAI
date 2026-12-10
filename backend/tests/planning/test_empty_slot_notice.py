"""Aviso de franja vacía: motivo más probable y un solo aviso por franja."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.clock import FixedClock
from app.models.ai_analytics import Notification
from app.models.audit import AuditEvent
from app.models.enums import NotificationLevel
from app.planning.empty_slot_notice import (
    EMPTY_SLOT_ENTITY,
    MOTIVO_GOOGLE,
    MOTIVO_PESOS_CERO,
    MOTIVO_SIN_ARCHIVOS,
    MOTIVO_SIN_RED,
    EmptySlotNotifier,
)
from app.planning.planner import DeterministicContentPlanner
from tests.planning.helpers import FakeSource, mark_calendar_seeded, seed_catalog

SLOT = datetime(2027, 3, 8, 13, 30, tzinfo=UTC)  # 08:30 en Bogotá
ZERO = (("bordados", "Bordados", 0), ("estampados", "Estampados", 0))


def _notices(factory: sessionmaker[Session]) -> list[Notification]:
    with factory() as s:
        return list(
            s.scalars(select(Notification).where(Notification.entity_type == EMPTY_SLOT_ENTITY))
        )


def _planner(
    make_planner: Callable[..., DeterministicContentPlanner],
    factory: sessionmaker[Session],
    clock: FixedClock,
    *,
    google_down: bool = False,
) -> DeterministicContentPlanner:
    notifier = EmptySlotNotifier(factory, clock, google_needs_reconnect=lambda: google_down)
    return make_planner(on_empty_slot=notifier)


def test_sin_archivos_avisa_una_sola_vez_por_franja(
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    make_planner: Callable[..., DeterministicContentPlanner],
) -> None:
    mark_calendar_seeded(session_factory)
    planner = _planner(make_planner, session_factory, clock)
    assert planner.plan_for_slot(SLOT) == ()
    assert planner.plan_for_slot(SLOT) == ()  # reintento de la misma franja
    (notice,) = _notices(session_factory)
    assert notice.level is NotificationLevel.ADVERTENCIA
    assert notice.entity_id == "2027-03-08T13:30Z"
    assert "08/03/2027 a las 08:30" in notice.message
    assert MOTIVO_SIN_ARCHIVOS in notice.message
    with session_factory() as s:  # la constancia existente sigue igual
        assert s.scalars(
            select(AuditEvent).where(AuditEvent.action == "planner.no_content")
        ).first()


def test_leido_no_se_repite_en_la_misma_franja(
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    make_planner: Callable[..., DeterministicContentPlanner],
) -> None:
    mark_calendar_seeded(session_factory)
    planner = _planner(make_planner, session_factory, clock)
    planner.plan_for_slot(SLOT)
    with session_factory() as s:
        for row in s.scalars(select(Notification)):
            row.read_at = clock.now()
        s.commit()
    planner.plan_for_slot(SLOT)
    assert len(_notices(session_factory)) == 1


def test_todas_las_categorias_con_peso_cero(
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    make_planner: Callable[..., DeterministicContentPlanner],
) -> None:
    mark_calendar_seeded(session_factory)
    seed_catalog(session_factory, per_category=2, categories=ZERO)
    assert _planner(make_planner, session_factory, clock).plan_for_slot(SLOT) == ()
    (notice,) = _notices(session_factory)
    assert MOTIVO_PESOS_CERO in notice.message


def test_google_desconectado_es_el_motivo_mas_probable(
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    make_planner: Callable[..., DeterministicContentPlanner],
) -> None:
    mark_calendar_seeded(session_factory)
    seed_catalog(session_factory, per_category=2, categories=ZERO)
    planner = _planner(make_planner, session_factory, clock, google_down=True)
    assert planner.plan_for_slot(SLOT) == ()
    (notice,) = _notices(session_factory)
    assert MOTIVO_GOOGLE in notice.message


def test_todos_los_candidatos_fallaron(
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    make_planner: Callable[..., DeterministicContentPlanner],
    source: FakeSource,
) -> None:
    mark_calendar_seeded(session_factory)
    seed_catalog(session_factory, per_category=1)
    source.missing = {f"{s}-00" for s in ("bordados", "estampados", "dotaciones", "camisas_polos")}
    assert _planner(make_planner, session_factory, clock).plan_for_slot(SLOT) == ()
    (notice,) = _notices(session_factory)
    assert MOTIVO_SIN_RED in notice.message


def test_un_fallo_del_aviso_no_interrumpe_el_planificador(
    session_factory: sessionmaker[Session],
    make_planner: Callable[..., DeterministicContentPlanner],
) -> None:
    mark_calendar_seeded(session_factory)

    def boom(*_args: object) -> None:
        raise RuntimeError("fallo del aviso")

    assert make_planner(on_empty_slot=boom).plan_for_slot(SLOT) == ()


def test_sin_gancho_no_se_crea_aviso(
    session_factory: sessionmaker[Session], planner: DeterministicContentPlanner
) -> None:
    mark_calendar_seeded(session_factory)
    assert planner.plan_for_slot(SLOT) == ()
    assert _notices(session_factory) == []
