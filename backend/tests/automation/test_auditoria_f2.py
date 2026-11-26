"""Hallazgos de la auditoría de las Fases 2-4-5 (A-01 y M-01) sobre el motor de automatización."""

from __future__ import annotations

import threading
from datetime import timedelta
from pathlib import Path

import pytest
from alembic import command
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.automation.engine import AutomationEngine
from app.automation.queue import make_idempotency_key
from app.core.clock import FixedClock
from app.core.errors import ConflictError
from app.integrations.simulator import SimulatorPublisher
from app.models.config_models import Setting
from app.models.enums import JobType
from app.models.enums import PublishStatus as S
from app.models.publishing import Job, PostTarget
from app.storage.db import create_db_engine
from app.storage.migrate import downgrade_to_base, make_alembic_config, upgrade_to_head
from tests.automation.conftest import FB, START, make_target

INDEX = "uq_jobs_publicar_activo_por_destino"


def _post_id(factory: sessionmaker[Session], target_id: int) -> int:
    with factory() as s:
        target = s.get(PostTarget, target_id)
        assert target is not None
        return target.post_id


def _target_of(factory: sessionmaker[Session], job_id: str) -> int:
    with factory() as s:
        job = s.get(Job, job_id)
        assert job is not None and job.post_target_id is not None
        return job.post_target_id


def _drop_index(factory: sessionmaker[Session]) -> None:
    with factory() as s:
        s.execute(text(f"DROP INDEX {INDEX}"))
        s.commit()


def _add_job(factory: sessionmaker[Session], key: str, target_id: int, status: S) -> None:
    with factory() as s:
        s.add(
            Job(
                job_type=JobType.PUBLICAR,
                status=status,
                idempotency_key=key,
                run_at=START,
                post_target_id=target_id,
            )
        )
        s.commit()


def test_F2_01_dos_jobs_mismo_target_no_doble_publicacion(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
) -> None:
    """Escenario exacto del informe (defensa en profundidad: sin el índice de la BD)."""
    _drop_index(session_factory)
    target_id = make_target(session_factory, FB)
    post_id = _post_id(session_factory, target_id)
    k0 = make_idempotency_key(post_id, FB, "slot0")
    k1 = make_idempotency_key(post_id, FB, "slot1")
    first, _ = engine.queue.enqueue(idempotency_key=k0, run_at=START, post_target_id=target_id)
    _add_job(session_factory, k1, target_id, S.PROGRAMADO)
    with session_factory() as s:  # el segundo trabajo es de la franja siguiente
        row = s.query(Job).filter(Job.idempotency_key == k1).one()
        row.run_at = START + timedelta(hours=2)
        s.commit()
    engine.worker.run_pending()
    clock.advance(timedelta(hours=2, minutes=1))
    engine.worker.run_pending()

    assert sim.remote_count(FB) == 1
    second = engine.queue.get_by_key(k1)
    assert second is not None and second.status is S.OMITIDO
    assert engine.queue.get(first.id).status is S.PUBLICADO
    with session_factory() as s:
        target = s.get(PostTarget, target_id)
        assert target is not None
        assert target.status is S.PUBLICADO and target.external_id
        assert target.error_code is None  # el omitido no ensucia el destino publicado


def test_F2_01_enqueue_no_crea_segundo_trabajo_activo_para_el_destino(
    engine: AutomationEngine, session_factory: sessionmaker[Session]
) -> None:
    target_id = make_target(session_factory, FB)
    post_id = _post_id(session_factory, target_id)
    a, created_a = engine.queue.enqueue(
        idempotency_key=make_idempotency_key(post_id, FB, "slot0"),
        run_at=START,
        post_target_id=target_id,
    )
    b, created_b = engine.queue.enqueue(
        idempotency_key=make_idempotency_key(post_id, FB, "slot1"),
        run_at=START + timedelta(hours=2),
        post_target_id=target_id,
    )
    assert created_a is True and created_b is False
    assert a.id == b.id


def test_F2_01_enqueue_rechaza_target_ya_publicado(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    sim: SimulatorPublisher,
) -> None:
    target_id = make_target(session_factory, FB)
    post_id = _post_id(session_factory, target_id)
    first, _ = engine.queue.enqueue(
        idempotency_key=make_idempotency_key(post_id, FB, "slot0"),
        run_at=START,
        post_target_id=target_id,
    )
    engine.worker.run_pending()
    again, created = engine.queue.enqueue(
        idempotency_key=make_idempotency_key(post_id, FB, "slot1"),
        run_at=START + timedelta(hours=3),
        post_target_id=target_id,
    )
    assert created is False and again.id == first.id and again.status is S.PUBLICADO
    assert sim.remote_count(FB) == 1
    # destino publicado sin ningún trabajo (p. ej. a mano): se rechaza
    manual = make_target(session_factory, FB)
    with session_factory() as s:
        row = s.get(PostTarget, manual)
        assert row is not None
        row.published_at = START
        row.status = S.PUBLICADO
        s.commit()
    with pytest.raises(ConflictError):
        engine.queue.enqueue(
            idempotency_key="otra-clave", run_at=START + timedelta(hours=3), post_target_id=manual
        )


def test_F2_01_la_bd_rechaza_dos_trabajos_activos_del_mismo_destino(
    session_factory: sessionmaker[Session],
) -> None:
    target_id = make_target(session_factory, FB)
    _add_job(session_factory, "a", target_id, S.PROGRAMADO)
    with pytest.raises(IntegrityError):
        _add_job(session_factory, "b", target_id, S.REPROGRAMADO)
    # uno terminal no bloquea: el índice solo cubre los estados activos
    _add_job(session_factory, "c", target_id, S.OMITIDO)


def test_F2_01_concurrencia_en_hilos_solo_un_trabajo_activo_por_destino(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
) -> None:
    target_id = make_target(session_factory, FB)
    post_id = _post_id(session_factory, target_id)
    created: list[bool] = []
    errors: list[BaseException] = []
    barrier = threading.Barrier(8)

    def run(n: int) -> None:
        barrier.wait()
        try:
            _, ok = engine.queue.enqueue(
                idempotency_key=make_idempotency_key(post_id, FB, f"slot{n}"),
                run_at=START + timedelta(hours=n),
                post_target_id=target_id,
            )
            created.append(ok)
        except BaseException as exc:
            errors.append(exc)

    threads = [threading.Thread(target=run, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert created.count(True) == 1
    with session_factory() as s:
        assert s.query(Job).filter(Job.post_target_id == target_id).count() == 1
    clock.advance(timedelta(hours=9))  # el ganador pudo quedar en cualquier franja
    engine.worker.run_pending()
    assert sim.remote_count(FB) == 1


def test_F2_01_migracion_crea_y_revierte_el_indice_unico_parcial(tmp_path: Path) -> None:
    eng = create_db_engine(tmp_path / "m.db")
    try:
        upgrade_to_head(eng)
        assert INDEX in {i["name"] for i in inspect(eng).get_indexes("jobs")}
        with eng.connect() as conn:
            sql = conn.execute(
                text("SELECT sql FROM sqlite_master WHERE name = :n"), {"n": INDEX}
            ).scalar_one()
        assert "UNIQUE" in sql.upper() and "WHERE" in sql.upper()
        command.downgrade(make_alembic_config(eng), "0006")
        assert INDEX not in {i["name"] for i in inspect(eng).get_indexes("jobs")}
        downgrade_to_base(eng)
    finally:
        eng.dispose()


def _publish_first(
    engine: AutomationEngine, factory: sessionmaker[Session], sim: SimulatorPublisher
) -> None:
    target_id = make_target(factory, FB)
    post_id = _post_id(factory, target_id)
    engine.queue.enqueue(
        idempotency_key=make_idempotency_key(post_id, FB, "s0"),
        run_at=START,
        post_target_id=target_id,
    )
    engine.worker.run_pending()
    assert sim.remote_count(FB) == 1


def _enqueue_new(engine: AutomationEngine, factory: sessionmaker[Session], n: int) -> str:
    target_id = make_target(factory, FB)
    post_id = _post_id(factory, target_id)
    job, _ = engine.queue.enqueue(
        idempotency_key=make_idempotency_key(post_id, FB, f"n{n}"),
        run_at=START - timedelta(hours=6),
        post_target_id=target_id,
    )
    return job.id


def test_F2_02_reloj_atras_no_salta_separacion(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
) -> None:
    _publish_first(engine, session_factory, sim)
    clock.set(START - timedelta(hours=2))
    job_id = _enqueue_new(engine, session_factory, 1)
    engine.worker.run_pending()
    assert sim.remote_count(FB) == 1
    assert engine.queue.get(job_id).status is not S.PUBLICADO
    decision = engine.limits.check(_target_of(session_factory, job_id))
    assert not decision.allowed and "separación" in decision.reason


def test_F2_02_tope_de_3_en_24h_con_reloj_atras(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
) -> None:
    for i in range(3):  # tres publicaciones válidas, separadas 61 min
        clock.set(START + timedelta(minutes=61 * i))
        target_id = make_target(session_factory, FB)
        post_id = _post_id(session_factory, target_id)
        engine.queue.enqueue(
            idempotency_key=make_idempotency_key(post_id, FB, f"t{i}"),
            run_at=clock.now(),
            post_target_id=target_id,
        )
        engine.worker.run_pending()
    assert sim.remote_count(FB) == 3
    clock.set(START - timedelta(hours=5))
    job_id = _enqueue_new(engine, session_factory, 9)
    engine.worker.run_pending()
    assert sim.remote_count(FB) == 3
    assert engine.queue.get(job_id).status is not S.PUBLICADO


def test_F2_03_saltos_acumulados_de_1h_bajo_el_umbral_no_saltan_limites(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
) -> None:
    _publish_first(engine, session_factory, sim)
    engine.tick()  # guarda la marca de agua en START
    for hours_back in (1, 2, 3, 4, 5):  # cada salto de 1 h es menor que el umbral de 6 h
        clock.set(START - timedelta(hours=hours_back))
        engine.tick()
        _enqueue_new(engine, session_factory, hours_back)
        engine.tick()
        assert sim.remote_count(FB) == 1
    with session_factory() as s:
        row = s.get(Setting, "automation.heartbeat")
        assert row is not None and row.value["watermark"] == START.isoformat()
    assert engine.pause.check(None).paused  # el retroceso acumulado pausó el motor


def _publish_new(
    engine: AutomationEngine, factory: sessionmaker[Session], tag: str, run_at: object
) -> None:
    target_id = make_target(factory, FB)
    post_id = _post_id(factory, target_id)
    engine.queue.enqueue(
        idempotency_key=make_idempotency_key(post_id, FB, tag),
        run_at=START - timedelta(hours=6),
        post_target_id=target_id,
    )
    engine.worker.run_pending()


def test_F2_03_salto_adelante_corregido_y_reanudado_respeta_60min(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
) -> None:
    """R-01, escenario exacto: adelante 5 h, corrección, reanudar y 3 intentos en 4 min."""
    clock.set(START + timedelta(hours=5))
    engine.tick()  # marca de agua START+5h (menos de 6 h: sin alarma)
    clock.set(START)
    engine.tick()  # retroceso: pausa
    assert engine.pause.check(None).paused
    engine.pause.resume()
    for minutes in (0, 2, 4):
        clock.set(START + timedelta(minutes=minutes))
        _publish_new(engine, session_factory, f"r{minutes}", START)
    assert sim.remote_count(FB) == 1


def test_F2_03_salto_adelante_y_atras_combinados_bloquean_hasta_superar_la_marca(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
) -> None:
    clock.set(START + timedelta(hours=5))
    engine.tick()
    clock.set(START)
    engine.pause.resume()
    _publish_new(engine, session_factory, "a", START)
    assert sim.remote_count(FB) == 1
    with session_factory() as s:  # sellado con la marca de agua, no con el reloj corregido
        stamp = s.query(PostTarget).filter(PostTarget.status == S.PUBLICADO).one().published_at
    assert stamp is not None and stamp.replace(tzinfo=START.tzinfo) == START + timedelta(hours=5)
    clock.set(START + timedelta(hours=5, minutes=30))  # reloj real ya pasó la marca, <60 min
    _publish_new(engine, session_factory, "b", START)
    assert sim.remote_count(FB) == 1
    clock.set(START + timedelta(hours=6, minutes=1))
    _publish_new(engine, session_factory, "c", START)
    assert sim.remote_count(FB) == 2
