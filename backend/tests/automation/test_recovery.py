"""Recuperación al arrancar tras un apagado (F2-07, T-41, sección 12 del prompt)."""

from __future__ import annotations

from collections import Counter
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.automation.engine import AutomationEngine
from app.core.clock import FixedClock
from app.integrations.base import PublishRequest
from app.integrations.simulator import SimFault, SimulatorPublisher
from app.models.audit import AuditEvent
from app.models.enums import Platform
from app.models.enums import PublishStatus as S
from app.models.publishing import JobEvent, PostTarget

from .conftest import FB, IG, START, enqueue, remote_published, set_setting


def decisions_of(factory: sessionmaker[Session], job_id: str) -> list[JobEvent]:
    with factory() as s:
        return list(
            s.scalars(
                select(JobEvent).where(
                    JobEvent.job_id == job_id, JobEvent.event_type == "recovery.decision"
                )
            )
        )


def test_F2_07_cero_vencidas_no_hace_nada(
    engine: AutomationEngine, session_factory: sessionmaker[Session], sim: SimulatorPublisher
) -> None:
    summary = engine.start(run_scheduler=False)
    assert summary.overdue == 0 and summary.decisions == []
    assert sim.publish_calls == 0
    with session_factory() as s:
        actions = set(s.scalars(select(AuditEvent.action)))
    assert "automation.recovery.summary" in actions


def test_F2_07_una_vencida_sale_ahora_y_se_registra_la_decision(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
) -> None:
    job, _ = enqueue(engine, session_factory, run_at=START - timedelta(hours=3))
    summary = engine.start(run_scheduler=False)
    assert [d.decision for d in summary.decisions] == ["PUBLICAR_AHORA"]
    (event,) = decisions_of(session_factory, job.id)
    assert event.detail and event.detail["motivo"]
    assert engine.worker.run_pending() == []  # sale en 1 minuto, no de golpe
    clock.advance(timedelta(minutes=2))
    assert [r.outcome for r in engine.worker.run_pending()] == ["PUBLICADO"]
    assert sim.remote_count() == 1


def test_F2_07_dentro_del_margen_de_gracia_no_cuenta_como_vencida(
    engine: AutomationEngine, session_factory: sessionmaker[Session]
) -> None:
    job, _ = enqueue(engine, session_factory, run_at=START - timedelta(minutes=5))
    summary = engine.start(run_scheduler=False)
    assert summary.overdue == 0
    assert decisions_of(session_factory, job.id) == []


def test_F2_07_diez_vencidas_en_dos_redes_sin_avalancha(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
) -> None:
    jobs = []
    for i in range(5):
        for platform in (FB, IG):
            job, _ = enqueue(
                engine, session_factory, platform, run_at=START - timedelta(hours=1 + 2 * i)
            )
            jobs.append(job)
    summary = engine.start(run_scheduler=False)
    counts = Counter(d.decision for d in summary.decisions)
    assert counts["PUBLICAR_AHORA"] == 2  # una por plataforma
    assert counts["REPROGRAMAR"] == 8
    assert len(summary.decisions) == 10
    for job in jobs:  # F2-07: cada vencida tiene su decisión con motivo
        (event,) = decisions_of(session_factory, job.id)
        assert event.detail and event.detail["motivo"]
    clock.advance(timedelta(minutes=2))
    engine.worker.run_pending()
    assert sim.remote_count(FB) == 1 and sim.remote_count(IG) == 1
    # las reprogramadas ocupan franjas distintas por plataforma y respetan los topes
    slots = Counter(
        (d.platform, d.new_run_at) for d in summary.decisions if d.decision == "REPROGRAMAR"
    )
    assert all(n == 1 for n in slots.values())
    per_day = Counter(
        (d.platform, d.new_run_at.date()) for d in summary.decisions if d.new_run_at is not None
    )
    assert max(per_day.values()) <= 3


def test_F2_07_siete_dias_apagado_catorce_vencidas_maximo_una_por_red(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
) -> None:
    jobs = []
    for d in range(1, 8):
        for hh, mm in ((13, 30), (22, 30)):
            run_at = (START - timedelta(days=d)).replace(hour=hh, minute=mm)
            job, _ = enqueue(engine, session_factory, FB, run_at=run_at)
            jobs.append(job)
    summary = engine.start(run_scheduler=False)
    assert len(jobs) == 14 and len(summary.decisions) == 14
    counts = Counter(d.decision for d in summary.decisions)
    assert counts["PUBLICAR_AHORA"] == 1
    assert counts["OMITIR"] >= 10  # más de 48 h de atraso: ya no tiene sentido
    for job in jobs:
        assert len(decisions_of(session_factory, job.id)) == 1
    clock.advance(timedelta(minutes=2))
    engine.worker.run_pending()
    assert sim.remote_count(FB) == 1


def test_F2_07_promocion_caducada_se_omite_con_motivo(
    engine: AutomationEngine, session_factory: sessionmaker[Session]
) -> None:
    job, target_id = enqueue(
        engine,
        session_factory,
        run_at=START - timedelta(hours=5),
        promotion_valid_to=START - timedelta(hours=1),
    )
    summary = engine.start(run_scheduler=False)
    (decision,) = summary.decisions
    assert decision.decision == "OMITIR" and "caducó" in decision.reason
    assert engine.queue.get(job.id).status is S.OMITIDO
    assert remote_published(session_factory, target_id).status is S.OMITIDO


def test_F2_07_ya_publicada_se_marca_publicada_sin_publicar_de_nuevo(
    engine: AutomationEngine, session_factory: sessionmaker[Session], sim: SimulatorPublisher
) -> None:
    job, target_id = enqueue(engine, session_factory, run_at=START - timedelta(hours=4))
    sim.seed_remote(
        PublishRequest(
            idempotency_key=job.idempotency_key, platform=FB, post_id=1, post_target_id=target_id
        )
    )
    summary = engine.start(run_scheduler=False)
    assert [d.decision for d in summary.decisions] == ["YA_PUBLICADA"]
    assert sim.publish_calls == 0
    assert engine.queue.get(job.id).status is S.PUBLICADO
    assert remote_published(session_factory, target_id).status is S.PUBLICADO


def test_F2_07_estado_remoto_desconocido_marca_verificacion_y_no_publica(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
) -> None:
    job, _ = enqueue(engine, session_factory, run_at=START - timedelta(hours=4))
    sim.inject_status_fault(SimFault.STATUS_UNKNOWN)
    engine.start(run_scheduler=False)
    assert engine.queue.get(job.id).engine["needs_verification"] is True
    assert sim.publish_calls == 0


def test_F2_07_trabajo_procesando_huerfano_se_libera_y_se_verifica(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
) -> None:
    job, target_id = enqueue(engine, session_factory)
    engine.queue.claim_specific(job.id, "proceso-anterior")
    sim.seed_remote(
        PublishRequest(
            idempotency_key=job.idempotency_key, platform=FB, post_id=1, post_target_id=target_id
        )
    )
    clock.advance(timedelta(minutes=10))
    summary = engine.start(run_scheduler=False)
    assert summary.released_locks == 1
    assert engine.queue.get(job.id).status is S.PUBLICADO
    assert sim.publish_calls == 0


def test_F2_07_con_max_atrasados_cero_nada_sale_de_inmediato(
    engine: AutomationEngine, session_factory: sessionmaker[Session], clock: FixedClock
) -> None:
    set_setting(session_factory, "limites", {"max_atrasados_al_arrancar": 0})
    enqueue(engine, session_factory, run_at=START - timedelta(hours=2))
    summary = engine.start(run_scheduler=False)
    assert [d.decision for d in summary.decisions] == ["REPROGRAMAR"]
    clock.advance(timedelta(minutes=5))
    assert engine.worker.run_pending() == []


def test_F2_07_sin_hueco_libre_en_siete_dias_se_omite(
    engine: AutomationEngine, session_factory: sessionmaker[Session]
) -> None:
    set_setting(session_factory, "limites", {"max_atrasados_al_arrancar": 0, "max_por_red_dia": 0})
    # con max_por_red_dia = 0 no cabe nada en ninguna franja
    enqueue(engine, session_factory, run_at=START - timedelta(hours=2))
    summary = engine.start(run_scheduler=False)
    assert [d.decision for d in summary.decisions] == ["OMITIR"]
    with session_factory() as s:
        assert s.scalars(select(PostTarget)).one().status is S.OMITIDO


def test_F2_07_las_decisiones_quedan_en_cadena_valida(
    engine: AutomationEngine, session_factory: sessionmaker[Session]
) -> None:
    from app.automation.events import verify_job_events_chain

    for i in range(4):
        enqueue(engine, session_factory, IG, run_at=START - timedelta(hours=1 + i))
    engine.start(run_scheduler=False)
    with session_factory() as s:
        assert verify_job_events_chain(s).ok
    assert Platform.INSTAGRAM
