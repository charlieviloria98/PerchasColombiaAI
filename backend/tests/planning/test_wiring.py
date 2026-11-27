"""Enchufe de la Fase 6 en la aplicación y el motor."""

from __future__ import annotations

from datetime import date

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.automation.engine import AutomationEngine
from app.automation.slots import SlotCalendar
from app.core.clock import FixedClock
from app.models.enums import PublishStatus as S
from app.models.publishing import Job, PostTarget
from app.planning.planner import DeterministicContentPlanner
from tests.planning.helpers import SCHEDULE, mark_calendar_seeded, seed_catalog


def test_install_planning_instala_el_planificador_en_el_motor(app: FastAPI) -> None:
    engine: AutomationEngine = app.state.automation
    assert isinstance(engine.planner, DeterministicContentPlanner)


def test_el_motor_planifica_encola_aprueba_y_publica_en_simulador_de_punta_a_punta(
    client: TestClient,
    app: FastAPI,
    api_factory: sessionmaker[Session],
    clock: FixedClock,
) -> None:
    """ADR-021: se planifica la franja SIGUIENTE, el dueño aprueba y recién entonces se publica."""
    mark_calendar_seeded(api_factory)
    seed_catalog(api_factory, per_category=2)
    engine: AutomationEngine = app.state.automation
    morning, afternoon = SlotCalendar(SCHEDULE).slots_on(date(2027, 3, 8))
    clock.set(morning)
    # El proveedor de texto de la app es el SIMULADO (modo_real apagado) y la IA no usa la red.
    # Dispara la franja de la mañana y planifica la de la tarde (el planificador ya encola solo).
    engine.slot_tick(morning)
    with api_factory() as s:
        jobs = s.scalars(select(Job)).all()
        assert jobs and all(j.status is S.PENDIENTE_APROBACION for j in jobs)
        assert {j.run_at for j in jobs} == {afternoon}
    # Sin aprobación NO sale nada, ni aunque llegue la hora.
    clock.set(afternoon)
    engine.approvals.expire_overdue()
    assert engine.worker.run_pending() == []
    with api_factory() as s:
        assert S.PUBLICADO not in {t.status for t in s.scalars(select(PostTarget))}
        assert {j.status for j in s.scalars(select(Job))} == {S.OMITIDO}


def test_el_motor_publica_en_el_simulador_solo_lo_aprobado(
    client: TestClient,
    app: FastAPI,
    api_factory: sessionmaker[Session],
    clock: FixedClock,
) -> None:
    mark_calendar_seeded(api_factory)
    seed_catalog(api_factory, per_category=2)
    engine: AutomationEngine = app.state.automation
    morning, afternoon = SlotCalendar(SCHEDULE).slots_on(date(2027, 3, 8))
    clock.set(morning)
    engine.slot_tick(morning)
    with api_factory() as s:
        job_ids = [j.id for j in s.scalars(select(Job))]
    for job_id in job_ids:
        engine.approvals.approve(job_id, session_ref="abc123")
    clock.set(afternoon)
    engine.worker.run_pending()
    with api_factory() as s:
        statuses = {t.status for t in s.scalars(select(PostTarget))}
        assert S.PUBLICADO in statuses
        assert all(t.is_simulated for t in s.scalars(select(PostTarget)))
