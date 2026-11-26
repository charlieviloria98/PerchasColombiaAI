"""Publicación, idempotencia ante respuesta ambigua, reintentos y rate limit (F2-01, T-40)."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.automation.engine import AutomationEngine
from app.automation.retry import ErrorClass, backoff_delay, classify, rate_limit_delay
from app.core.clock import FixedClock
from app.integrations.base import (
    AmbiguousPublishError,
    PermanentPublishError,
    RateLimitedError,
    TransientPublishError,
)
from app.integrations.simulator import SimFault, SimulatedProcessKill, SimulatorPublisher
from app.models.audit import ErrorLog
from app.models.enums import PublishStatus as S

from .conftest import START, enqueue, remote_published

# Se arma en tiempo de ejecución: el escáner de secretos no debe verlo como token real.
FAKE_TOKEN = "EA" + "AB" + "1234567890123456789012345"


def test_publica_en_el_simulador_y_marca_simulado(
    engine: AutomationEngine, session_factory: sessionmaker[Session], sim: SimulatorPublisher
) -> None:
    job, target_id = enqueue(engine, session_factory)
    (result,) = engine.worker.run_pending()
    assert result.outcome == "PUBLICADO"
    target = remote_published(session_factory, target_id)
    assert target.status is S.PUBLICADO
    assert target.is_simulated is True
    assert target.external_id and target.external_id.startswith("SIM-")
    assert target.published_at == START
    assert sim.remote_count() == 1
    assert engine.queue.get(job.id).status is S.PUBLICADO


def test_trabajo_futuro_no_se_ejecuta_todavia(
    engine: AutomationEngine, session_factory: sessionmaker[Session], sim: SimulatorPublisher
) -> None:
    enqueue(engine, session_factory, run_at=START + timedelta(hours=1))
    assert engine.worker.run_pending() == []
    assert sim.publish_calls == 0


# ------------------------------------------------------------------ T-40 (1)
def test_F2_01_timeout_tras_publicar_consulta_estado_y_no_publica_otra_vez(
    engine: AutomationEngine, session_factory: sessionmaker[Session], sim: SimulatorPublisher
) -> None:
    job, target_id = enqueue(engine, session_factory)
    sim.inject_publish_fault(SimFault.TIMEOUT_AFTER_PUBLISH)
    (result,) = engine.worker.run_pending()
    assert result.outcome == "PUBLICADO"
    assert sim.publish_calls == 1  # NUNCA un segundo publish
    assert sim.status_calls >= 1
    assert sim.remote_count() == 1
    assert (
        remote_published(session_factory, target_id).external_id == sim.remote_posts[0].external_id
    )
    assert engine.queue.get(job.id).status is S.PUBLICADO


def test_F2_01_ambiguo_confirmado_no_publicado_reintenta_y_publica_una_vez(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    sim: SimulatorPublisher,
    clock: FixedClock,
) -> None:
    job, _ = enqueue(engine, session_factory)
    sim.inject_publish_fault(SimFault.TIMEOUT_BEFORE_PUBLISH)
    (first,) = engine.worker.run_pending()
    assert first.outcome == "REPROGRAMADO"
    assert sim.remote_count() == 0
    clock.advance(timedelta(minutes=2))
    (second,) = engine.worker.run_pending()
    assert second.outcome == "PUBLICADO"
    assert sim.remote_count() == 1
    assert engine.queue.get(job.id).attempts == 2


def test_F2_01_ambiguo_sin_poder_comprobar_nunca_republica(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    sim: SimulatorPublisher,
    clock: FixedClock,
) -> None:
    job, _ = enqueue(engine, session_factory)
    sim.inject_publish_fault(SimFault.TIMEOUT_AFTER_PUBLISH)
    sim.inject_status_fault(SimFault.STATUS_UNKNOWN, times=2)
    (first,) = engine.worker.run_pending()
    assert first.outcome == "REPROGRAMADO"
    assert engine.queue.get(job.id).engine["needs_verification"] is True
    clock.advance(timedelta(minutes=5))
    engine.worker.run_pending()  # sigue sin respuesta: solo comprueba
    assert sim.publish_calls == 1
    clock.advance(timedelta(minutes=10))
    (third,) = engine.worker.run_pending()  # ahora la consulta responde: ya estaba publicada
    assert third.outcome == "PUBLICADO"
    assert sim.publish_calls == 1
    assert sim.remote_count() == 1


def test_F2_01_verificacion_agotada_pide_revision_manual_sin_republicar(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    sim: SimulatorPublisher,
    clock: FixedClock,
) -> None:
    job, _ = enqueue(engine, session_factory, max_attempts=3)
    sim.inject_publish_fault(SimFault.TIMEOUT_AFTER_PUBLISH)
    sim.inject_status_fault(SimFault.STATUS_UNKNOWN, times=20)
    for _ in range(8):
        engine.worker.run_pending()
        clock.advance(timedelta(hours=2))
    assert engine.queue.get(job.id).status is S.FALLIDO
    assert sim.publish_calls == 1
    with session_factory() as s:
        row = s.scalars(select(ErrorLog)).first()
        assert row is not None and row.context is not None
        assert "revise" in row.context["que_hacer"].lower()


# ------------------------------------------------------------------ T-40 (3)
def test_F2_01_proceso_muerto_entre_contenedor_y_publish_se_reanuda_sin_duplicar(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    sim: SimulatorPublisher,
    clock: FixedClock,
) -> None:
    job, _ = enqueue(engine, session_factory)
    sim.inject_publish_fault(SimFault.KILL_BEFORE_PUBLISH)
    with pytest.raises(SimulatedProcessKill):
        engine.worker.run_pending()
    stuck = engine.queue.get(job.id)
    assert stuck.status is S.PROCESANDO
    assert stuck.engine["container_id"].startswith("SIM-C-")  # guardado ANTES de publicar
    clock.advance(timedelta(minutes=6))  # el bloqueo vence ("reinicio")
    results = engine.worker.run_pending()
    assert [r.outcome for r in results] == ["PUBLICADO"]
    assert sim.remote_count() == 1
    assert sim.container_calls == 1  # se reutilizó el contenedor


def test_F2_01_proceso_muerto_tras_publicar_no_duplica_al_reiniciar(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    sim: SimulatorPublisher,
    clock: FixedClock,
) -> None:
    job, target_id = enqueue(engine, session_factory)
    sim.inject_publish_fault(SimFault.KILL_AFTER_PUBLISH)
    with pytest.raises(SimulatedProcessKill):
        engine.worker.run_pending()
    assert sim.remote_count() == 1
    clock.advance(timedelta(minutes=6))
    results = engine.worker.run_pending()
    assert [r.outcome for r in results] == ["PUBLICADO"]
    assert sim.publish_calls == 1
    assert sim.remote_count() == 1
    assert remote_published(session_factory, target_id).status is S.PUBLICADO
    assert engine.queue.get(job.id).status is S.PUBLICADO


# ------------------------------------------------------------------ reintentos y backoff
def test_reintentos_con_backoff_exponencial_y_agotan_en_fallido(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    sim: SimulatorPublisher,
    clock: FixedClock,
) -> None:
    job, target_id = enqueue(engine, session_factory)
    sim.inject_publish_fault(SimFault.TRANSIENT, times=3)
    engine.worker.run_pending()
    first = engine.queue.get(job.id)
    assert first.status is S.REPROGRAMADO
    assert first.run_at == START + timedelta(seconds=30)  # 30 s * 2^0
    clock.set(first.run_at)
    engine.worker.run_pending()
    second = engine.queue.get(job.id)
    assert second.run_at == clock.now() + timedelta(seconds=60)  # 30 s * 2^1
    clock.set(second.run_at)
    (last,) = engine.worker.run_pending()
    assert last.outcome == "FALLIDO"
    assert engine.queue.get(job.id).status is S.FALLIDO
    assert remote_published(session_factory, target_id).status is S.FALLIDO
    assert sim.remote_count() == 0


def test_backoff_exponencial_con_jitter_y_tope() -> None:
    assert backoff_delay(1, jitter=lambda: 1.0) == timedelta(seconds=30)
    assert backoff_delay(2, jitter=lambda: 1.0) == timedelta(seconds=60)
    assert backoff_delay(3, jitter=lambda: 1.0) == timedelta(seconds=120)
    assert backoff_delay(3, jitter=lambda: 0.0) == timedelta(seconds=60)  # jitter mínimo 50 %
    assert backoff_delay(50, jitter=lambda: 1.0) == timedelta(seconds=3600)  # tope
    for j in (0.0, 0.3, 0.99):
        assert 15 <= backoff_delay(1, jitter=lambda j=j: j).total_seconds() <= 30


def test_clasificacion_de_errores() -> None:
    assert classify(TransientPublishError()) is ErrorClass.TRANSITORIO
    assert classify(PermanentPublishError()) is ErrorClass.PERMANENTE
    assert classify(AmbiguousPublishError()) is ErrorClass.AMBIGUO
    assert classify(RateLimitedError("x", 5)) is ErrorClass.RATE_LIMIT
    assert classify(ConnectionRefusedError()) is ErrorClass.TRANSITORIO
    assert classify(RuntimeError("desconocido")) is ErrorClass.AMBIGUO  # lo seguro


def test_rate_limit_respeta_retry_after_y_no_gasta_el_intento(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    sim: SimulatorPublisher,
    clock: FixedClock,
) -> None:
    job, _ = enqueue(engine, session_factory)
    sim.inject_publish_fault(SimFault.RATE_LIMIT, retry_after=600)
    engine.worker.run_pending()
    after = engine.queue.get(job.id)
    assert after.status is S.REPROGRAMADO
    assert after.attempts == 0
    assert after.run_at >= START + timedelta(seconds=600)
    clock.advance(timedelta(seconds=300))
    assert engine.worker.run_pending() == []  # aún no
    clock.set(after.run_at)
    (done,) = engine.worker.run_pending()
    assert done.outcome == "PUBLICADO"


def test_rate_limit_retry_after_se_acota() -> None:
    assert rate_limit_delay(0, jitter=lambda: 0.0) == timedelta(seconds=5)
    assert rate_limit_delay(10**9, jitter=lambda: 0.0) == timedelta(hours=6)


def test_error_permanente_falla_y_registra_error_comprensible_sin_secretos(
    engine: AutomationEngine, session_factory: sessionmaker[Session], sim: SimulatorPublisher
) -> None:
    job, _ = enqueue(engine, session_factory)
    sim.inject_publish_fault(SimFault.PERMANENT)
    (result,) = engine.worker.run_pending()
    assert result.outcome == "FALLIDO"
    with session_factory() as s:
        row = s.scalars(select(ErrorLog)).one()
        assert row.context is not None
        assert row.context["reintentable"] is True
        assert row.context["job_id"] == job.id
        assert "Revise" in row.context["que_hacer"]
        assert "Traceback" not in str(row.context)


def test_los_errores_con_secretos_se_redactan(
    engine: AutomationEngine, session_factory: sessionmaker[Session], sim: SimulatorPublisher
) -> None:
    class Leaky(SimulatorPublisher):
        def publish(self, request):  # type: ignore[no-untyped-def]
            raise PermanentPublishError(f"falló con access_token={FAKE_TOKEN}")

    leaky = Leaky()
    engine.publishers._simulator = leaky
    enqueue(engine, session_factory)
    engine.worker.run_pending()
    with session_factory() as s:
        row = s.scalars(select(ErrorLog)).one()
        assert FAKE_TOKEN not in str(row.context)
        assert FAKE_TOKEN not in row.message
    from app.models.publishing import Job

    with session_factory() as s:
        assert FAKE_TOKEN[:24] not in (s.scalars(select(Job)).one().last_error or "")


def test_error_interno_no_deja_el_trabajo_colgado(
    engine: AutomationEngine, session_factory: sessionmaker[Session]
) -> None:
    job, _ = enqueue(engine, session_factory)

    def boom(_ctx: object) -> object:
        raise RuntimeError("bug")

    engine.worker._revalidate = boom  # type: ignore[method-assign,assignment]
    (result,) = engine.worker.run_pending()
    assert result.outcome == "REPROGRAMADO"
    assert engine.queue.get(job.id).status is S.REPROGRAMADO
