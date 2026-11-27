"""ADR-021 / P-20: el motor nunca publica sin una aprobación válida del dueño.

A diferencia del resto de ``tests/automation``, aquí el ajuste ``aprobacion_por_publicacion``
queda en su valor PREDETERMINADO (activo): se anula el fixture que lo apaga.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session, sessionmaker

from app.automation.approvals import compute_fingerprint
from app.automation.engine import AutomationEngine
from app.automation.queue import JobSnapshot
from app.core.audit import verify_chain
from app.core.clock import FixedClock
from app.core.errors import ConflictError, NotFoundError
from app.integrations.simulator import SimulatorPublisher
from app.models.ai_analytics import Notification
from app.models.audit import AuditEvent
from app.models.campaigns import Promotion
from app.models.content import MediaFile
from app.models.enums import MediaType, Platform
from app.models.enums import PublishStatus as S
from app.models.publishing import Job, JobEvent, Post, PostTarget

from .conftest import FB, IG, START, enqueue, make_target, set_setting

HOUR = timedelta(hours=1)
AUDIT_KEY = b"k" * 32


@pytest.fixture(autouse=True)
def _sin_aprobacion() -> None:
    """Anula el fixture de ``conftest``: aquí la aprobación SÍ está activa (valor por defecto)."""


@pytest.fixture
def signed_engine(
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
    tmp_path: Path,
) -> Iterator[AutomationEngine]:
    eng = AutomationEngine(
        factory=session_factory,
        clock=clock,
        data_dir=tmp_path,
        simulator=sim,
        jitter=lambda: 1.0,
        audit_key_provider=lambda: AUDIT_KEY,
    )
    yield eng
    eng.shutdown()


def status_of(factory: sessionmaker[Session], job_id: str) -> S:
    with factory() as s:
        job = s.get(Job, job_id)
        assert job is not None
        return job.status


def pending_job(
    engine: AutomationEngine,
    factory: sessionmaker[Session],
    platform: Platform = FB,
    **kwargs: Any,
) -> tuple[JobSnapshot, int]:
    kwargs.setdefault("run_at", START + HOUR)
    return enqueue(engine, factory, platform, **kwargs)


def notifications(factory: sessionmaker[Session], entity_type: str = "aprobacion") -> list[str]:
    with factory() as s:
        return [
            n.title
            for n in s.scalars(select(Notification).where(Notification.entity_type == entity_type))
        ]


# ================================================================== nace pendiente
def test_todo_trabajo_de_publicacion_nace_pendiente_de_aprobacion(
    engine: AutomationEngine, session_factory: sessionmaker[Session]
) -> None:
    job, target_id = pending_job(engine, session_factory)
    assert job.status is S.PENDIENTE_APROBACION
    assert job.payload["franja_programada"].startswith("2026-03-10T15:00")
    with session_factory() as s:
        target = s.get(PostTarget, target_id)
        assert target is not None and target.status is S.PENDIENTE_APROBACION
    assert notifications(session_factory) == ["Hay una publicación por aprobar"]


def test_una_sola_notificacion_por_publicacion_aunque_tenga_varias_redes(
    engine: AutomationEngine, session_factory: sessionmaker[Session]
) -> None:
    first = make_target(session_factory, FB)
    with session_factory() as s:
        post_id = s.get(PostTarget, first).post_id  # type: ignore[union-attr]
    second = make_target(session_factory, IG, post_id=post_id)
    for i, target in enumerate((first, second)):
        engine.queue.enqueue(idempotency_key=f"k{i}", run_at=START + HOUR, post_target_id=target)
    assert len(notifications(session_factory)) == 1


def test_el_ajuste_desactivado_conserva_el_comportamiento_anterior(
    engine: AutomationEngine, session_factory: sessionmaker[Session]
) -> None:
    set_setting(session_factory, "aprobacion_por_publicacion", False)
    job, _ = pending_job(engine, session_factory)
    assert job.status is S.PROGRAMADO


@pytest.mark.parametrize("value", [None, "no", 0, "false", {"x": 1}])
def test_un_valor_raro_del_ajuste_nunca_desactiva_la_aprobacion(
    engine: AutomationEngine, session_factory: sessionmaker[Session], value: Any
) -> None:
    set_setting(session_factory, "aprobacion_por_publicacion", value)
    job, _ = pending_job(engine, session_factory)
    assert job.status is S.PENDIENTE_APROBACION


# ================================================================== el worker nunca publica
def test_el_worker_no_reclama_un_pendiente_aunque_llegue_la_hora(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
) -> None:
    job, _ = pending_job(engine, session_factory)
    clock.set(START + 2 * HOUR)
    assert engine.worker.run_pending() == []
    assert sim.publish_calls == 0
    assert status_of(session_factory, job.id) is S.PENDIENTE_APROBACION


def test_llegada_la_hora_sin_aprobar_se_omite_con_motivo_y_se_avisa(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
) -> None:
    job, target_id = pending_job(engine, session_factory)
    clock.set(START + HOUR)
    assert engine.approvals.expire_overdue() == [job.id]
    assert engine.worker.run_pending() == []
    assert sim.publish_calls == 0
    with session_factory() as s:
        row = s.get(Job, job.id)
        assert row is not None and row.status is S.OMITIDO
        target = s.get(PostTarget, target_id)
        assert target is not None and target.status is S.OMITIDO
        assert target.error_code == "sin_aprobacion"
        events = s.scalars(select(JobEvent).where(JobEvent.job_id == job.id)).all()
        expired = [e for e in events if e.event_type == "approval.expired"]
        assert expired and (expired[0].detail or {})["motivo"] == "sin aprobación del dueño"
    assert "Una publicación se omitió: no se aprobó a tiempo" in notifications(session_factory)


def test_el_tick_omite_lo_vencido_sin_aprobar(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
) -> None:
    job, _ = pending_job(engine, session_factory)
    clock.set(START + HOUR + timedelta(seconds=15))
    assert engine.tick() == []
    assert status_of(session_factory, job.id) is S.OMITIDO
    assert sim.publish_calls == 0


# ================================================================== aprobar y publicar
def test_aprobado_se_publica_una_sola_vez_y_la_auditoria_lleva_la_huella(
    signed_engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
) -> None:
    engine = signed_engine
    job, target_id = pending_job(engine, session_factory)
    result = engine.approvals.approve(job.id, session_ref="ses-123")
    assert result.job.status is S.PROGRAMADO and len(result.huella) == 64
    clock.set(START + HOUR)
    (done,) = engine.worker.run_pending()
    assert done.outcome == "PUBLICADO" and sim.remote_count() == 1
    assert engine.worker.run_pending() == []  # ni una vez más
    with session_factory() as s:
        approved = [e for e in s.scalars(select(AuditEvent)) if e.action == "approval.approved"]
        assert len(approved) == 1
        payload = approved[0].payload or {}
        assert approved[0].actor == "panel" and approved[0].entity_id == job.id
        assert payload["huella"] == result.huella and payload["sesion"] == "ses-123"
        assert set(payload["componentes"]) == {
            "archivo", "texto", "red", "modo", "hora", "promocion", "campana",
        }  # fmt: skip
        assert approved[0].created_at == START  # cuándo
        assert verify_chain(s, AUDIT_KEY).ok  # la cadena HMAC sigue válida
        saved = (s.get(Job, job.id).payload or {})["aprobacion"]  # type: ignore[union-attr]
        assert saved["huella"] == result.huella and saved["firma"]
        target = s.get(PostTarget, target_id)
        assert target is not None and target.status is S.PUBLICADO


def test_aprobar_con_una_huella_vieja_se_rechaza(
    engine: AutomationEngine, session_factory: sessionmaker[Session]
) -> None:
    job, _ = pending_job(engine, session_factory)
    seen = engine.approvals.current_fingerprint(job.id).huella
    with session_factory() as s:
        post = s.scalars(select(Post)).one()
        post.caption = "Otro texto distinto para la publicación"
        s.commit()
    with pytest.raises(ConflictError) as err:
        engine.approvals.approve(job.id, session_ref=None, expected_huella=seen)
    assert err.value.code == "contenido_cambio"
    assert status_of(session_factory, job.id) is S.PENDIENTE_APROBACION


def test_no_se_puede_aprobar_lo_que_ya_paso_de_hora(
    engine: AutomationEngine, session_factory: sessionmaker[Session], clock: FixedClock
) -> None:
    job, _ = pending_job(engine, session_factory)
    clock.set(START + HOUR)
    with pytest.raises(ConflictError) as err:
        engine.approvals.approve(job.id, session_ref=None)
    assert err.value.code == "hora_vencida"


def test_no_se_aprueba_dos_veces(
    engine: AutomationEngine, session_factory: sessionmaker[Session]
) -> None:
    job, _ = pending_job(engine, session_factory)
    engine.approvals.approve(job.id, session_ref=None)
    with pytest.raises(ConflictError):
        engine.approvals.approve(job.id, session_ref=None)


def test_rechazar_omite_con_motivo_y_nunca_se_publica(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
) -> None:
    job, target_id = pending_job(engine, session_factory)
    engine.approvals.reject(job.id, motivo="No me gusta la foto", session_ref="s1")
    clock.set(START + 2 * HOUR)
    assert engine.worker.run_pending() == []
    assert sim.publish_calls == 0
    with session_factory() as s:
        target = s.get(PostTarget, target_id)
        assert target is not None and target.status is S.OMITIDO
        assert "No me gusta la foto" in (target.error_message or "")
        rejected = [e for e in s.scalars(select(AuditEvent)) if e.action == "approval.rejected"]
        assert len(rejected) == 1 and (rejected[0].payload or {})["sesion"] == "s1"
    with pytest.raises(ConflictError):
        engine.approvals.approve(job.id, session_ref=None)


def test_se_puede_revocar_lo_aprobado_antes_de_que_se_publique(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
) -> None:
    job, _ = pending_job(engine, session_factory)
    engine.approvals.approve(job.id, session_ref=None)
    engine.approvals.reject(job.id, motivo=None, session_ref=None)
    clock.set(START + HOUR)
    assert engine.worker.run_pending() == []
    assert sim.publish_calls == 0


def test_inexistente_o_de_otro_tipo_da_no_encontrado(engine: AutomationEngine) -> None:
    with pytest.raises(NotFoundError):
        engine.approvals.approve("no-existe", session_ref=None)


# ================================================================== algo cambió tras aprobar
def _change_text(factory: sessionmaker[Session]) -> None:
    with factory() as s:
        s.scalars(select(Post)).one().caption = "Texto cambiado después de aprobar"
        s.commit()


def _change_hashtags(factory: sessionmaker[Session]) -> None:
    with factory() as s:
        s.scalars(select(Post)).one().hashtags = ["#Nuevo"]
        s.commit()


def _change_file(factory: sessionmaker[Session]) -> None:
    with factory() as s:
        post = s.scalars(select(Post)).one()
        media = MediaFile(
            drive_file_id="f1", name="f1.jpg", media_type=MediaType.IMAGEN, md5="a" * 32
        )
        s.add(media)
        s.flush()
        post.media_id = media.id
        s.commit()


def _change_adapted_hash(factory: sessionmaker[Session]) -> None:
    with factory() as s:
        post = s.scalars(select(Post)).one()
        post.extra = {"redes": {"FACEBOOK": {"adaptacion": {"sha256": "b" * 64}}}}
        s.commit()


def _change_promotion(factory: sessionmaker[Session]) -> None:
    with factory() as s:
        promo = s.scalars(select(Promotion)).one()
        promo.valid_to = promo.valid_to - timedelta(days=1)
        s.commit()


def _deactivate_promotion(factory: sessionmaker[Session]) -> None:
    with factory() as s:
        s.scalars(select(Promotion)).one().active = False
        s.commit()


@pytest.mark.parametrize(
    ("mutate", "label"),
    [
        (_change_text, "el texto"),
        (_change_hashtags, "el texto"),
        (_change_file, "el archivo"),
        (_change_adapted_hash, "el archivo"),
        (_change_promotion, "la promoción"),
        (_deactivate_promotion, "la promoción"),
    ],
)
def test_si_algo_cambia_tras_aprobar_vuelve_a_pendiente_y_no_se_publica(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
    mutate: Callable[[sessionmaker[Session]], None],
    label: str,
) -> None:
    job, target_id = pending_job(
        engine, session_factory, promotion_valid_to=START + timedelta(days=10)
    )
    engine.approvals.approve(job.id, session_ref=None)
    mutate(session_factory)
    clock.set(START + HOUR)
    (result,) = engine.worker.run_pending()
    assert result.outcome == "PENDIENTE_APROBACION" and label in result.reason
    assert sim.publish_calls == 0 and sim.container_calls == 0
    with session_factory() as s:
        row = s.get(Job, job.id)
        assert row is not None and row.status is S.PENDIENTE_APROBACION
        assert "aprobacion" not in (row.payload or {})
        assert row.locked_by is None and row.attempts == 0  # el intento no se gasta
        target = s.get(PostTarget, target_id)
        assert target is not None and target.status is S.PENDIENTE_APROBACION
    assert "Una publicación necesita su aprobación de nuevo" in notifications(session_factory)


def test_tras_volver_a_pendiente_hay_que_aprobar_de_nuevo_o_se_omite(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
) -> None:
    job, _ = pending_job(engine, session_factory, run_at=START + 3 * HOUR)
    engine.approvals.approve(job.id, session_ref=None)
    _change_text(session_factory)
    clock.set(START + 3 * HOUR)
    engine.approvals.enforce()
    assert status_of(session_factory, job.id) is S.PENDIENTE_APROBACION
    engine.approvals.expire_overdue()
    assert status_of(session_factory, job.id) is S.OMITIDO
    assert sim.publish_calls == 0


def test_editar_el_texto_de_lo_aprobado_lo_devuelve_a_pendiente(
    engine: AutomationEngine, session_factory: sessionmaker[Session], clock: FixedClock
) -> None:
    job, _ = pending_job(engine, session_factory)
    engine.approvals.approve(job.id, session_ref=None)
    before = engine.approvals.current_fingerprint(job.id).huella
    edited = engine.approvals.set_text(job.id, "  Texto nuevo del dueño  ", session_ref="s9")
    assert edited.job.status is S.PENDIENTE_APROBACION and edited.huella != before
    with session_factory() as s:
        row = s.get(Job, job.id)
        assert row is not None
        assert (row.payload or {})["texto_final"] == "Texto nuevo del dueño"
        assert "aprobacion" not in (row.payload or {})
        audit = [e for e in s.scalars(select(AuditEvent)) if e.action == "approval.text_edited"]
        assert len(audit) == 1 and (audit[0].payload or {})["huella"] == edited.huella
        assert (audit[0].payload or {})["sesion"] == "s9"


def test_el_texto_editado_es_el_que_se_publica(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
) -> None:
    job, _ = pending_job(engine, session_factory)
    engine.approvals.set_text(job.id, "Texto final editado", session_ref=None)
    engine.approvals.approve(job.id, session_ref=None)
    clock.set(START + HOUR)
    (done,) = engine.worker.run_pending()
    assert done.outcome == "PUBLICADO"
    assert [p.caption for p in sim.remote_posts] == ["Texto final editado"]


def test_no_se_edita_lo_que_ya_se_esta_publicando_ni_lo_terminado(
    engine: AutomationEngine, session_factory: sessionmaker[Session], clock: FixedClock
) -> None:
    job, _ = pending_job(engine, session_factory)
    engine.approvals.approve(job.id, session_ref=None)
    clock.set(START + HOUR)
    claimed = engine.queue.claim_next("w")
    assert claimed is not None
    with pytest.raises(ConflictError) as err:
        engine.approvals.set_text(job.id, "Texto nuevo", session_ref=None)
    assert err.value.code == "en_proceso"
    with pytest.raises(ConflictError):
        engine.approvals.reject(job.id, motivo=None, session_ref=None)


def test_el_contenedor_viejo_no_se_reutiliza_si_cambia_el_contenido(
    engine: AutomationEngine, session_factory: sessionmaker[Session], clock: FixedClock
) -> None:
    job, _ = pending_job(engine, session_factory)
    engine.approvals.approve(job.id, session_ref=None)
    with session_factory() as s:
        row = s.get(Job, job.id)
        assert row is not None
        row.payload = {**(row.payload or {}), "engine": {"container_id": "VIEJO"}}
        s.commit()
    engine.approvals.set_text(job.id, "Texto cambiado", session_ref=None)
    with session_factory() as s:
        row = s.get(Job, job.id)
        assert row is not None
        assert "container_id" not in (row.payload or {}).get("engine", {})


# ================================================================== falsificaciones
def test_un_programado_sin_aprobacion_nunca_se_publica(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
) -> None:
    """Aunque alguien deje el estado en PROGRAMADO a mano, el worker lo devuelve a pendiente."""
    job, _ = pending_job(engine, session_factory)
    with session_factory() as s:
        s.execute(text("UPDATE jobs SET status = 'PROGRAMADO'"))
        s.commit()
    clock.set(START + HOUR)
    (result,) = engine.worker.run_pending()
    assert result.outcome == "PENDIENTE_APROBACION"
    assert sim.publish_calls == 0 and sim.container_calls == 0
    assert status_of(session_factory, job.id) is S.PENDIENTE_APROBACION


def test_una_aprobacion_falsificada_en_la_base_de_datos_no_vale(
    signed_engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
) -> None:
    engine = signed_engine
    job, target_id = pending_job(engine, session_factory)
    fp = engine.approvals.current_fingerprint(job.id)
    with session_factory() as s:
        row = s.get(Job, job.id)
        assert row is not None
        row.status = S.PROGRAMADO
        row.payload = {
            **(row.payload or {}),
            "aprobacion": {
                "huella": fp.huella,
                "componentes": fp.componentes,
                "aprobado_en": "2026-03-10T14:00:00+00:00",
                "firma": "0" * 64,
            },
        }
        s.commit()
    clock.set(START + HOUR)
    (result,) = engine.worker.run_pending()
    assert result.outcome == "PENDIENTE_APROBACION" and "auténtica" in result.reason
    assert sim.publish_calls == 0
    assert target_id


def test_con_firma_valida_pero_otra_clave_la_aprobacion_tampoco_vale(
    signed_engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
    tmp_path: Path,
) -> None:
    job, _ = pending_job(signed_engine, session_factory)
    signed_engine.approvals.approve(job.id, session_ref=None)
    other = AutomationEngine(
        factory=session_factory,
        clock=clock,
        data_dir=tmp_path,
        simulator=sim,
        audit_key_provider=lambda: b"z" * 32,
    )
    clock.set(START + HOUR)
    (result,) = other.worker.run_pending()
    assert result.outcome == "PENDIENTE_APROBACION"
    assert sim.publish_calls == 0


# ================================================================== recuperación
def test_la_recuperacion_no_publica_lo_antiguo_que_estaba_programado_sin_aprobacion(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
) -> None:
    """Trabajos viejos ya PROGRAMADO (sin aprobación) al arrancar: nunca salen."""
    old, _ = pending_job(engine, session_factory, run_at=START - timedelta(hours=3))
    future, _ = pending_job(engine, session_factory, run_at=START + 5 * HOUR)
    with session_factory() as s:
        s.execute(text("UPDATE jobs SET status = 'PROGRAMADO'"))
        s.commit()
    summary = engine.start(run_scheduler=False)
    assert summary.unapproved == 2 and summary.expired_approvals == 1
    assert status_of(session_factory, old.id) is S.OMITIDO  # su hora ya pasó: sin aprobación
    assert status_of(session_factory, future.id) is S.PENDIENTE_APROBACION
    assert engine.worker.run_pending() == []
    assert sim.publish_calls == 0
    with session_factory() as s:
        row = s.scalars(
            select(JobEvent).where(
                JobEvent.job_id == old.id, JobEvent.event_type == "approval.expired"
            )
        ).one()
        assert (row.detail or {})["motivo"] == "sin aprobación del dueño"


def test_la_recuperacion_conserva_lo_aprobado_y_lo_publica_como_antes(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
) -> None:
    job, _ = pending_job(engine, session_factory, run_at=START + HOUR)
    engine.approvals.approve(job.id, session_ref=None)
    clock.set(START + HOUR + timedelta(minutes=30))  # la app estuvo apagada pasada la hora
    summary = engine.start(run_scheduler=False)
    assert summary.unapproved == 0
    assert summary.count("PUBLICAR_AHORA") == 1
    clock.set(START + HOUR + timedelta(minutes=32))
    (done,) = engine.worker.run_pending()
    assert done.outcome == "PUBLICADO" and sim.remote_count() == 1


def test_la_recuperacion_no_aprueba_lo_pendiente(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
) -> None:
    job, _ = pending_job(engine, session_factory, run_at=START + 5 * HOUR)
    engine.start(run_scheduler=False)
    assert status_of(session_factory, job.id) is S.PENDIENTE_APROBACION
    clock.set(START + 5 * HOUR)
    assert engine.worker.run_pending() == []
    assert sim.publish_calls == 0


# ================================================================== reintentos
def test_un_reintento_tecnico_conserva_la_aprobacion(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
) -> None:
    from app.integrations.simulator import SimFault

    job, _ = pending_job(engine, session_factory)
    engine.approvals.approve(job.id, session_ref=None)
    clock.set(START + HOUR)
    sim.inject_publish_fault(SimFault.TRANSIENT)
    (first,) = engine.worker.run_pending()
    assert first.outcome == "REPROGRAMADO"
    clock.set(START + 3 * HOUR)  # el reintento mueve ``run_at``, no la franja aprobada
    (second,) = engine.worker.run_pending()
    assert second.outcome == "PUBLICADO" and sim.remote_count() == 1


# ================================================================== concurrencia
def test_aprobar_y_publicar_a_la_vez_no_publica_dos_veces_ni_sin_huella(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
) -> None:
    rounds = 12
    jobs: list[str] = []
    for i in range(rounds):
        job, _ = pending_job(engine, session_factory)
        engine.approvals.approve(job.id, session_ref=f"s{i}")
        jobs.append(job.id)
    clock.set(START + HOUR)
    errors: list[BaseException] = []
    start = threading.Barrier(4)

    def guard(fn: Callable[[], object]) -> None:
        start.wait()
        try:
            fn()
        except (ConflictError, NotFoundError):
            pass
        except BaseException as exc:
            errors.append(exc)

    def worker() -> None:
        engine.worker.run_pending(max_jobs=rounds)

    def approve_again() -> None:
        for job_id in jobs:
            try:
                engine.approvals.approve(job_id, session_ref="otra")
            except (ConflictError, NotFoundError):
                continue

    def reject_some() -> None:
        for job_id in jobs[::3]:
            try:
                engine.approvals.reject(job_id, motivo="carrera", session_ref="rej")
            except (ConflictError, NotFoundError):
                continue

    def edit_some() -> None:
        for job_id in jobs[1::3]:
            try:
                engine.approvals.set_text(job_id, "Texto en carrera", session_ref="ed")
            except (ConflictError, NotFoundError):
                continue

    threads = [
        threading.Thread(target=guard, args=(fn,))
        for fn in (worker, approve_again, reject_some, edit_some)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    assert not errors, errors

    with session_factory() as s:
        published = [j for j in s.scalars(select(Job)) if j.status is S.PUBLICADO]
        # Nunca dos publicaciones del mismo destino, ni más publicaciones que trabajos.
        assert sim.remote_count() == len(published)
        keys = [p.idempotency_key for p in sim.remote_posts]
        assert len(keys) == len(set(keys))
        for job in published:
            record = (job.payload or {}).get("aprobacion")
            assert record and record["huella"]  # jamás publicado sin huella
            current = compute_fingerprint(s, job.payload, job.run_at, job.post_target_id)  # type: ignore[arg-type]
            assert current.huella == record["huella"]  # y la huella es la del contenido publicado
        for job in s.scalars(select(Job)):
            if job.status is S.OMITIDO:
                assert "rechazada" in (s.get(PostTarget, job.post_target_id).error_code or "")  # type: ignore[union-attr, arg-type]


def test_dos_aprobaciones_simultaneas_solo_una_gana(
    engine: AutomationEngine, session_factory: sessionmaker[Session]
) -> None:
    job, _ = pending_job(engine, session_factory)
    outcomes: list[str] = []
    barrier = threading.Barrier(6)

    def go() -> None:
        barrier.wait()
        try:
            engine.approvals.approve(job.id, session_ref="x")
            outcomes.append("ok")
        except ConflictError:
            outcomes.append("conflicto")

    threads = [threading.Thread(target=go) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert outcomes.count("ok") == 1 and outcomes.count("conflicto") == 5
    with session_factory() as s:
        approved = [e for e in s.scalars(select(AuditEvent)) if e.action == "approval.approved"]
        assert len(approved) == 1


def test_un_trabajo_huerfano_no_frena_la_cola_ni_el_barrido(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
) -> None:
    orphan, _ = pending_job(engine, session_factory)
    good, _ = pending_job(engine, session_factory)
    engine.approvals.approve(good.id, session_ref=None)
    with session_factory() as s:
        s.execute(
            text("UPDATE jobs SET status = 'PROGRAMADO', post_target_id = NULL WHERE id = :id"),
            {"id": orphan.id},
        )
        s.commit()
    clock.set(START + HOUR)
    results = engine.tick()
    assert [r.outcome for r in results] == ["PUBLICADO"] and sim.remote_count() == 1
    assert status_of(session_factory, orphan.id) is not S.PUBLICADO
