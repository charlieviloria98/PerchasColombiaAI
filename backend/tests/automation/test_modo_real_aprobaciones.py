"""F-02: al activar el modo real de una red, lo aprobado en simulador pide aprobación de nuevo."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.automation.engine import AutomationEngine
from app.automation.real_mode_guard import REASON, invalidate_approvals
from app.core.clock import FixedClock
from app.integrations.simulator import SimulatorPublisher
from app.models.enums import Platform
from app.models.enums import PublishStatus as S
from app.services.automation_service import AutomationService
from tests.automation.conftest import FB, IG, START, enqueue, set_setting
from tests.automation.test_limits_pause_breaker import ALL_REAL, FakeReal, _engine_with_real

LATER = START + timedelta(hours=3)


def test_activar_una_red_invalida_las_aprobaciones_solo_de_esa_red(
    engine: AutomationEngine, session_factory: sessionmaker[Session], clock: FixedClock
) -> None:
    set_setting(session_factory, "aprobacion_por_publicacion", True)
    fb1, _ = enqueue(engine, session_factory, FB, run_at=LATER)
    fb2, _ = enqueue(engine, session_factory, FB, run_at=LATER)
    ig, _ = enqueue(engine, session_factory, IG, run_at=LATER)
    engine.approvals.approve(fb1.id, session_ref=None)
    engine.approvals.approve(ig.id, session_ref=None)
    assert engine.queue.get(fb1.id).status is S.PROGRAMADO
    assert engine.queue.get(fb2.id).status is S.PENDIENTE_APROBACION

    moved = invalidate_approvals(session_factory, clock, None, Platform.FACEBOOK)

    assert moved == 2
    for job in (fb1, fb2):
        snap = engine.queue.get(job.id)
        assert snap.status is S.PENDIENTE_APROBACION
        with session_factory() as s:
            from app.models.publishing import Job

            row = s.get(Job, job.id)
            assert row is not None and row.payload["motivo_pendiente"] == REASON
            assert row.payload.get("aprobacion") is None
    assert engine.queue.get(ig.id).status is S.PROGRAMADO  # otra red: no se toca
    assert invalidate_approvals(session_factory, clock, None, Platform.TIKTOK) == 0


# ================================================================== N-01
def _real_state(since: str) -> dict[str, object]:
    return {"facebook": {"activo": True, "activado_en": since}}


def _fallido_aprobado_en_simulador(
    eng: AutomationEngine, factory: sessionmaker[Session], clock: FixedClock
) -> str:
    set_setting(factory, "aprobacion_por_publicacion", True)
    job, _ = enqueue(eng, factory, FB, run_at=LATER)
    eng.approvals.approve(job.id, session_ref=None)
    clock.set(LATER)
    eng.queue.claim_specific(job.id, "w")
    eng.queue.transition(job.id, S.FALLIDO, worker_id="w", event_type="job.failed", reason="prueba")
    return job.id


@pytest.mark.parametrize("anular", [True, False], ids=["con_guarda", "solo_huella"])
def test_N01_fallido_aprobado_en_simulador_no_publica_en_real_tras_reintento_manual(
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
    anular: bool,
) -> None:
    real = FakeReal()
    eng = _engine_with_real(session_factory, clock, sim, real)
    try:
        job_id = _fallido_aprobado_en_simulador(eng, session_factory, clock)
        if anular:
            invalidate_approvals(session_factory, clock, None, Platform.FACEBOOK)
        set_setting(session_factory, "modo_real_redes", _real_state(START.isoformat()))

        AutomationService(eng).retry_job(job_id, session_ref=None)
        assert eng.queue.get(job_id).status is S.PENDIENTE_APROBACION

        clock.set(LATER + timedelta(minutes=1))
        eng.worker.run_pending()
        assert eng.queue.get(job_id).status is S.PENDIENTE_APROBACION
        assert real.calls == 0 and sim.publish_calls == 0
    finally:
        eng.shutdown()


def test_N01_la_huella_falla_en_el_worker_si_cambia_el_modo_sin_anular_la_aprobacion(
    session_factory: sessionmaker[Session], clock: FixedClock, sim: SimulatorPublisher
) -> None:
    real = FakeReal()
    eng = _engine_with_real(session_factory, clock, sim, real)
    try:
        set_setting(session_factory, "aprobacion_por_publicacion", True)
        job, _ = enqueue(eng, session_factory, FB, run_at=LATER)
        eng.approvals.approve(job.id, session_ref=None)
        set_setting(session_factory, "modo_real_redes", _real_state(START.isoformat()))
        clock.set(LATER + timedelta(minutes=1))
        eng.worker.run_pending()  # la revalidación de huella lo devuelve a pendiente
        assert eng.queue.get(job.id).status is S.PENDIENTE_APROBACION
        assert real.calls == 0 and sim.publish_calls == 0
    finally:
        eng.shutdown()


def test_N01_tras_reiniciar_la_recuperacion_no_publica_lo_aprobado_en_otro_modo(
    session_factory: sessionmaker[Session], clock: FixedClock, sim: SimulatorPublisher
) -> None:
    real = FakeReal()
    eng = _engine_with_real(session_factory, clock, sim, real)
    try:
        set_setting(session_factory, "aprobacion_por_publicacion", True)
        job, _ = enqueue(eng, session_factory, FB, run_at=LATER)
        eng.approvals.approve(job.id, session_ref=None)
    finally:
        eng.shutdown()
    set_setting(session_factory, "modo_real_redes", _real_state(START.isoformat()))
    clock.set(LATER + timedelta(minutes=30))  # la app estuvo apagada pasada la hora

    eng2 = _engine_with_real(session_factory, clock, sim, real)
    try:
        eng2.start(run_scheduler=False)
        clock.set(LATER + timedelta(minutes=33))
        eng2.worker.run_pending()
        assert eng2.queue.get(job.id).status in (S.PENDIENTE_APROBACION, S.OMITIDO)
        assert real.calls == 0 and sim.publish_calls == 0
    finally:
        eng2.shutdown()


def test_N01_lo_aprobado_en_real_sigue_publicando_en_real(
    session_factory: sessionmaker[Session], clock: FixedClock, sim: SimulatorPublisher
) -> None:
    real = FakeReal()
    eng = _engine_with_real(session_factory, clock, sim, real)
    try:
        set_setting(session_factory, "aprobacion_por_publicacion", True)
        set_setting(session_factory, "modo_real_redes", ALL_REAL)
        job, _ = enqueue(eng, session_factory, FB, run_at=LATER)
        eng.approvals.approve(job.id, session_ref=None)
        clock.set(LATER + timedelta(minutes=1))
        (done,) = eng.worker.run_pending()
        assert done.outcome == "PUBLICADO"
        assert real.calls == 2 and sim.publish_calls == 0
    finally:
        eng.shutdown()
