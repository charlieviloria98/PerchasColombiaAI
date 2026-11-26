"""Cola persistente, máquina de estados, job_events encadenados (F2-01, T-40, T-45, M-05)."""

from __future__ import annotations

import itertools
import threading
from datetime import timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker

from app.automation.engine import AutomationEngine
from app.automation.events import verify_job_events_chain
from app.automation.queue import LockLostError
from app.automation.state_machine import (
    ALLOWED_TRANSITIONS,
    InvalidTransitionError,
    assert_transition,
)
from app.core.clock import FixedClock
from app.integrations.simulator import SimulatorPublisher
from app.models.enums import PublishStatus as S
from app.models.publishing import JobEvent

from .conftest import START, enqueue

ALL = list(S)


@pytest.mark.parametrize(("a", "b"), list(itertools.product(ALL, ALL)))
def test_F2_01_maquina_de_estados_solo_permite_las_transiciones_declaradas(a: S, b: S) -> None:
    if b in ALLOWED_TRANSITIONS[a]:
        assert_transition(a, b)
    else:
        with pytest.raises(InvalidTransitionError):
            assert_transition(a, b)


def test_F2_01_estados_terminales_no_salen(
    engine: AutomationEngine, session_factory: sessionmaker[Session]
) -> None:
    job, _ = enqueue(engine, session_factory)
    engine.queue.transition(job.id, S.OMITIDO, event_type="x", reason="prueba")
    with pytest.raises(InvalidTransitionError):
        engine.queue.transition(job.id, S.PROCESANDO, event_type="x", reason="prueba")


def test_F2_01_encolar_es_idempotente_por_clave(
    engine: AutomationEngine, session_factory: sessionmaker[Session]
) -> None:
    job, _ = enqueue(engine, session_factory)
    again, created = engine.queue.enqueue(idempotency_key=job.idempotency_key, run_at=START)
    assert created is False
    assert again.id == job.id


def test_F2_01_la_bd_exige_clave_unica(session_factory: sessionmaker[Session]) -> None:
    from app.models.enums import JobType
    from app.models.publishing import Job

    with session_factory() as s:
        s.add(Job(job_type=JobType.PUBLICAR, idempotency_key="k", run_at=START))
        s.commit()
        s.add(Job(job_type=JobType.PUBLICAR, idempotency_key="k", run_at=START))
        with pytest.raises(Exception, match="UNIQUE"):
            s.commit()


def test_F2_01_dos_reclamos_del_mismo_trabajo_solo_gana_uno(
    engine: AutomationEngine, session_factory: sessionmaker[Session]
) -> None:
    job, _ = enqueue(engine, session_factory)
    first = engine.queue.claim_specific(job.id, "worker-a")
    second = engine.queue.claim_specific(job.id, "worker-b")
    assert first is not None
    assert second is None
    assert engine.queue.get(job.id).locked_by == "worker-a"


def test_F2_01_un_worker_que_perdio_el_bloqueo_no_puede_transicionar(
    engine: AutomationEngine, session_factory: sessionmaker[Session]
) -> None:
    job, _ = enqueue(engine, session_factory)
    engine.queue.claim_specific(job.id, "worker-a")
    with pytest.raises(LockLostError):
        engine.queue.transition(
            job.id, S.PUBLICADO, worker_id="worker-b", event_type="x", reason="intruso"
        )


def test_F2_01_carrera_de_dos_workers_publica_una_sola_vez(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
) -> None:
    from app.automation.worker import PublishWorker

    job, target_id = enqueue(engine, session_factory)
    other = PublishWorker(
        factory=session_factory,
        clock=clock,
        queue=engine.queue,
        pause=engine.pause,
        limits=engine.limits,
        breaker=engine.breaker,
        publishers=engine.publishers,
        revalidators=engine.revalidators,
        config=engine.config,
        worker_id="worker-2",
    )
    results: list[list[object]] = []

    def run(worker: PublishWorker) -> None:
        results.append(list(worker.run_pending()))

    threads = [threading.Thread(target=run, args=(w,)) for w in (engine.worker, other)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sim.remote_count() == 1
    assert sum(len(r) for r in results) == 1
    assert engine.queue.get(job.id).status is S.PUBLICADO
    assert target_id


def test_F2_01_bloqueo_vencido_vuelve_a_evaluarse_no_se_republica_a_ciegas(
    engine: AutomationEngine, session_factory: sessionmaker[Session], clock: FixedClock
) -> None:
    job, _ = enqueue(engine, session_factory)
    claimed = engine.queue.claim_specific(job.id, "worker-muerto")
    assert claimed is not None
    clock.advance(timedelta(minutes=6))
    released = engine.queue.release_expired_locks()
    assert [j.id for j in released] == [job.id]
    after = engine.queue.get(job.id)
    assert after.status is S.REPROGRAMADO
    assert after.engine["needs_verification"] is True
    assert after.locked_by is None


def test_F2_01_transicion_escribe_evento_encadenado_y_auditoria(
    engine: AutomationEngine, session_factory: sessionmaker[Session]
) -> None:
    from sqlalchemy import select

    from app.models.audit import AuditEvent

    job, _ = enqueue(engine, session_factory)
    engine.queue.transition(job.id, S.OMITIDO, event_type="job.test", reason="motivo de prueba")
    with session_factory() as s:
        events = s.scalars(select(JobEvent).order_by(JobEvent.id)).all()
        assert [e.event_type for e in events] == ["job.created", "job.test"]
        assert events[1].prev_hash == events[0].hash
        assert events[1].detail == {"motivo": "motivo de prueba"}
        assert verify_job_events_chain(s).ok
        actions = set(s.scalars(select(AuditEvent.action)))
        assert "automation.job.transition" in actions


def test_T45_job_events_es_solo_de_insercion(
    engine: AutomationEngine, session_factory: sessionmaker[Session]
) -> None:
    enqueue(engine, session_factory)
    with session_factory() as s, pytest.raises(DBAPIError):
        s.execute(text("UPDATE job_events SET event_type='x'"))


def test_T45_manipular_un_evento_rompe_la_cadena_en_el_id_exacto(
    engine: AutomationEngine, session_factory: sessionmaker[Session]
) -> None:
    job, _ = enqueue(engine, session_factory)
    engine.queue.transition(job.id, S.OMITIDO, event_type="job.test", reason="a")
    with session_factory() as s:
        s.execute(text("DROP TRIGGER trg_job_events_no_update"))
        s.execute(text('UPDATE job_events SET detail=\'{"motivo": "falso"}\' WHERE id = 2'))
        s.commit()
        result = verify_job_events_chain(s)
    assert result.ok is False
    assert result.broken_event_id == 2


def test_M05_job_events_se_encadena_con_hmac_y_sin_la_clave_no_verifica(
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
    tmp_path: object,
) -> None:
    key = bytes.fromhex("ab" * 32)
    eng = AutomationEngine(
        factory=session_factory,
        clock=clock,
        simulator=sim,
        audit_key_provider=lambda: key,
    )
    job, _ = enqueue(eng, session_factory)
    eng.queue.transition(job.id, S.OMITIDO, event_type="job.test", reason="a")
    with session_factory() as s:
        assert verify_job_events_chain(s, key).ok
        assert verify_job_events_chain(s, None).ok is False  # SHA-256 simple no coincide
        assert verify_job_events_chain(s, bytes.fromhex("cd" * 32)).ok is False
        # Insertar un evento con hash calculado SIN la clave se detecta.
        s.execute(text("DROP TRIGGER trg_job_events_no_update"))
        s.execute(text("UPDATE job_events SET hash = '" + "f" * 64 + "' WHERE id = 1"))
        s.commit()
        assert verify_job_events_chain(s, key).broken_event_id == 1
