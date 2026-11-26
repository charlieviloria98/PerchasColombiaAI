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


def test_el_motor_planifica_encola_y_publica_en_simulador_de_punta_a_punta(
    client: TestClient,
    app: FastAPI,
    api_factory: sessionmaker[Session],
    clock: FixedClock,
) -> None:
    mark_calendar_seeded(api_factory)
    seed_catalog(api_factory, per_category=2)
    engine: AutomationEngine = app.state.automation
    slot = SlotCalendar(SCHEDULE).slots_on(date(2027, 3, 8))[0]
    clock.set(slot)
    # El proveedor de texto de la app es el SIMULADO (modo_real apagado) y la IA no usa la red.
    engine.slot_tick(slot)  # devuelve 0: el planificador ya encoló (misma clave idempotente)
    with api_factory() as s:
        assert s.scalars(select(Job)).first() is not None
    engine.worker.run_pending()
    with api_factory() as s:
        statuses = {t.status for t in s.scalars(select(PostTarget))}
        assert S.PUBLICADO in statuses
        assert all(t.is_simulated for t in s.scalars(select(PostTarget)))
