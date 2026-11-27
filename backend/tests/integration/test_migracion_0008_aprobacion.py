"""Migración 0008 (ADR-021): estado PENDIENTE_APROBACION, CHECK ampliado, índice y datos viejos."""

from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import IntegrityError

from app.storage.db import create_db_engine
from app.storage.migrate import make_alembic_config

NOW = "2026-01-01 00:00:00"


@pytest.fixture
def engine_0007(tmp_path: Path) -> Engine:
    engine = create_db_engine(tmp_path / "m.db")
    command.upgrade(make_alembic_config(engine), "0007")
    return engine


def add_post(conn: Connection) -> None:
    conn.execute(
        text("INSERT INTO posts (caption, created_at, updated_at) VALUES ('a', :n, :n)"),
        {"n": NOW},
    )


def add_target(
    conn: Connection, post_id: int, platform: str, status: str, published: str | None = None
) -> None:
    conn.execute(
        text(
            "INSERT INTO post_targets (post_id, platform, status, published_at, attempts, "
            "is_simulated, created_at, updated_at) "
            "VALUES (:p, :pl, :st, :pub, 0, 0, :n, :n)"
        ),
        {"p": post_id, "pl": platform, "st": status, "pub": published, "n": NOW},
    )


def add_job(conn: Connection, job_id: str, status: str, target_id: int) -> None:
    conn.execute(
        text(
            "INSERT INTO jobs (id, job_type, status, idempotency_key, run_at, attempts, "
            "max_attempts, post_target_id, created_at, updated_at) "
            "VALUES (:id, 'PUBLICAR', :st, :id, :n, 0, 3, :t, :n, :n)"
        ),
        {"id": job_id, "st": status, "t": target_id, "n": NOW},
    )


def add_event(conn: Connection, job_id: str, to_status: str, digest: str) -> None:
    conn.execute(
        text(
            "INSERT INTO job_events (job_id, created_at, event_type, from_status, to_status, "
            "prev_hash, hash) VALUES (:j, :n, 'x', NULL, :to, 'a', :h)"
        ),
        {"j": job_id, "n": NOW, "to": to_status, "h": digest},
    )


def seed_old_jobs(engine: Engine) -> None:
    """Un trabajo viejo por estado, con su destino espejo y un evento encadenado."""
    platforms = ["FACEBOOK", "INSTAGRAM", "TIKTOK", "WHATSAPP"]
    states = ["PROGRAMADO", "REPROGRAMADO", "PROCESANDO", "PUBLICADO"]
    with engine.begin() as conn:
        add_post(conn)
        for i, (platform, state) in enumerate(zip(platforms, states, strict=True)):
            add_target(conn, 1, platform, state, NOW if state == "PUBLICADO" else None)
            add_job(conn, f"j{i}", state, i + 1)
        add_event(conn, "j0", "PROGRAMADO", "h0")


def statuses(engine: Engine, table: str) -> dict[int | str, str]:
    query = {
        "jobs": "SELECT id, status FROM jobs",
        "post_targets": "SELECT id, status FROM post_targets",
    }
    with engine.connect() as conn:
        return {row[0]: row[1] for row in conn.execute(text(query[table]))}


def test_los_trabajos_viejos_pasan_a_pendiente_de_aprobacion(engine_0007: Engine) -> None:
    seed_old_jobs(engine_0007)
    command.upgrade(make_alembic_config(engine_0007), "head")
    # Decisión documentada: pendientes de publicarse -> PENDIENTE_APROBACION (nunca se publican
    # sin aprobación); lo que se está procesando o ya se publicó no se toca.
    assert statuses(engine_0007, "jobs") == {
        "j0": "PENDIENTE_APROBACION",
        "j1": "PENDIENTE_APROBACION",
        "j2": "PROCESANDO",
        "j3": "PUBLICADO",
    }
    assert statuses(engine_0007, "post_targets") == {
        1: "PENDIENTE_APROBACION",
        2: "PENDIENTE_APROBACION",
        3: "PROCESANDO",
        4: "PUBLICADO",
    }
    with engine_0007.connect() as conn:  # nada se perdió ni se rompió
        assert conn.execute(text("SELECT count(*) FROM job_events")).scalar() == 1
        assert conn.execute(text("PRAGMA integrity_check")).scalar() == "ok"
        assert conn.execute(text("PRAGMA foreign_key_check")).all() == []


def test_el_check_acepta_el_estado_nuevo_y_sigue_rechazando_otros(engine_0007: Engine) -> None:
    command.upgrade(make_alembic_config(engine_0007), "head")
    with engine_0007.begin() as conn:
        add_post(conn)
        add_target(conn, 1, "FACEBOOK", "PENDIENTE_APROBACION")
        add_job(conn, "n", "PENDIENTE_APROBACION", 1)
        add_event(conn, "n", "PENDIENTE_APROBACION", "z")
    with pytest.raises(IntegrityError), engine_0007.begin() as conn:
        conn.execute(text("UPDATE jobs SET status = 'INVENTADO' WHERE id = 'n'"))


def test_el_indice_unico_cuenta_el_estado_nuevo_como_activo(engine_0007: Engine) -> None:
    command.upgrade(make_alembic_config(engine_0007), "head")
    with engine_0007.begin() as conn:
        add_post(conn)
        add_target(conn, 1, "FACEBOOK", "PENDIENTE")
        add_job(conn, "a", "PENDIENTE_APROBACION", 1)
    with pytest.raises(IntegrityError), engine_0007.begin() as conn:
        add_job(conn, "b", "PENDIENTE_APROBACION", 1)
    with pytest.raises(IntegrityError), engine_0007.begin() as conn:
        add_job(conn, "c", "PROGRAMADO", 1)


def test_la_bajada_deja_los_pendientes_donde_el_motor_viejo_no_los_reclama(
    engine_0007: Engine,
) -> None:
    seed_old_jobs(engine_0007)
    config = make_alembic_config(engine_0007)
    command.upgrade(config, "head")
    command.downgrade(config, "0007")
    assert statuses(engine_0007, "jobs") == {
        "j0": "PENDIENTE",  # el motor anterior NO reclama PENDIENTE: nada sale sin aprobar
        "j1": "PENDIENTE",
        "j2": "PROCESANDO",
        "j3": "PUBLICADO",
    }
    with engine_0007.connect() as conn:
        assert conn.execute(text("PRAGMA integrity_check")).scalar() == "ok"
        sql = conn.execute(text("SELECT sql FROM sqlite_master WHERE name = 'jobs'")).scalar()
        assert "PENDIENTE_APROBACION" not in (sql or "")
    with pytest.raises(IntegrityError), engine_0007.begin() as conn:
        conn.execute(text("UPDATE jobs SET status = 'PENDIENTE_APROBACION' WHERE id = 'j0'"))
    command.upgrade(config, "head")  # y se puede volver a subir
