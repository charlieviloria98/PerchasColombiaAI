"""Scheduler (APScheduler, America/Bogota), franjas y ContentPlanner."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta

from sqlalchemy.orm import Session, sessionmaker

from app.automation.engine import AutomationEngine
from app.automation.planner import NullContentPlanner, PlannedItem
from app.automation.slots import ScheduleConfig, SlotCalendar
from app.core.clock import FixedClock
from app.models.enums import Platform

from .conftest import FB, START, make_target, set_setting

CAL = SlotCalendar(ScheduleConfig(("08:30", "17:30")))


def test_franjas_se_calculan_en_hora_de_bogota() -> None:
    slots = CAL.slots_on(date(2026, 3, 10))
    assert slots == [
        datetime(2026, 3, 10, 13, 30, tzinfo=UTC),  # 08:30 Bogotá
        datetime(2026, 3, 10, 22, 30, tzinfo=UTC),  # 17:30 Bogotá
    ]


def test_cambio_de_dia_la_siguiente_franja_tras_medianoche_local() -> None:
    late = datetime(2026, 3, 11, 4, 50, tzinfo=UTC)  # 23:50 del 10 en Bogotá
    assert CAL.next_slot_after(late) == datetime(2026, 3, 11, 13, 30, tzinfo=UTC)
    assert CAL.local_day(late) == date(2026, 3, 10)
    assert CAL.local_day(late + timedelta(minutes=10)) == date(2026, 3, 11)


def test_limites_del_dia_local_son_de_medianoche_a_medianoche_en_bogota() -> None:
    start, end = CAL.day_bounds(datetime(2026, 3, 10, 20, 0, tzinfo=UTC))
    assert start == datetime(2026, 3, 10, 5, 0, tzinfo=UTC)
    assert end == datetime(2026, 3, 11, 5, 0, tzinfo=UTC)


def test_iter_slots_incluye_la_franja_exacta_y_cruza_dias() -> None:
    first = list(
        zip(range(5), CAL.iter_slots(datetime(2026, 3, 10, 13, 30, tzinfo=UTC)), strict=False)
    )
    values = [s for _, s in first]
    assert values[0] == datetime(2026, 3, 10, 13, 30, tzinfo=UTC)
    assert values[2] == datetime(2026, 3, 11, 13, 30, tzinfo=UTC)
    assert values == sorted(values)


def test_el_scheduler_arranca_con_las_franjas_de_horarios_y_se_apaga_limpio(
    engine: AutomationEngine,
) -> None:
    engine.start(run_scheduler=True)
    assert engine.scheduler_running
    assert engine.scheduled_slot_ids() == ["slot-08:30", "slot-17:30"]
    scheduler = engine._scheduler
    assert scheduler is not None
    assert str(scheduler.timezone) == "America/Bogota"
    job = scheduler.get_job("slot-08:30")
    assert str(job.trigger.timezone) == "America/Bogota"
    engine.shutdown()
    assert not engine.scheduler_running


def test_cambiar_horarios_reprograma_los_disparos(
    engine: AutomationEngine, session_factory: sessionmaker[Session]
) -> None:
    engine.start(run_scheduler=True)
    set_setting(session_factory, "horarios", {"horas": ["09:00", "18:15"]})
    engine.reload_schedule()
    assert engine.scheduled_slot_ids() == ["slot-09:00", "slot-18:15"]


def test_el_planificador_nulo_no_genera_nada(engine: AutomationEngine) -> None:
    assert isinstance(engine.planner, NullContentPlanner)
    assert engine.slot_tick(datetime(2026, 3, 10, 13, 30, tzinfo=UTC)) == 0
    assert engine.queue.stats(timedelta(minutes=10)).queued == 0


def test_el_tick_diario_encola_lo_que_planifica_la_fase_6_de_forma_idempotente(
    engine: AutomationEngine, session_factory: sessionmaker[Session]
) -> None:
    target = make_target(session_factory, FB)

    class OnePlanner:
        def plan_for_slot(self, slot: datetime) -> Sequence[PlannedItem]:
            return [PlannedItem(post_id=1, post_target_id=target, platform=Platform.FACEBOOK)]

    engine.planner = OnePlanner()
    slot = datetime(2026, 3, 10, 13, 30, tzinfo=UTC)
    assert engine.slot_tick(slot) == 1
    assert engine.slot_tick(slot) == 0  # misma franja: misma clave, no duplica
    assert engine.queue.stats(timedelta(minutes=10)).queued == 1


def test_el_tick_de_franja_no_planifica_en_pausa(
    engine: AutomationEngine, session_factory: sessionmaker[Session]
) -> None:
    target = make_target(session_factory, FB)

    class OnePlanner:
        def plan_for_slot(self, slot: datetime) -> Sequence[PlannedItem]:
            return [PlannedItem(1, target, Platform.FACEBOOK)]

    engine.planner = OnePlanner()
    engine.pause.pause(reason="prueba")
    assert engine.slot_tick(datetime(2026, 3, 10, 13, 30, tzinfo=UTC)) == 0


def test_franja_vigente_segun_el_reloj(engine: AutomationEngine, clock: FixedClock) -> None:
    clock.set(datetime(2026, 3, 10, 13, 32, tzinfo=UTC))
    assert engine.current_slot(clock.now()) == datetime(2026, 3, 10, 13, 30, tzinfo=UTC)
    clock.set(START)  # 09:00 Bogotá: la de 08:30 ya pasó hace más de 10 min
    assert engine.current_slot(clock.now()) is None
