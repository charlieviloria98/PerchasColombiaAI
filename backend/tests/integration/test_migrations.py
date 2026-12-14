from __future__ import annotations

from pathlib import Path

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Engine, inspect, text

from app.core.config import Settings
from app.models import Base
from app.storage.db import create_db_engine
from app.storage.migrate import downgrade_to_base, upgrade_to_head

EXPECTED_TABLES = {
    "clientes",  # 0010: login multicliente
    "usuarios",  # 0010: login multicliente
    "settings",
    "secret_refs",
    "platform_accounts",
    "content_categories",
    "media_files",
    "master_doc_versions",
    "campaigns",
    "campaign_products",
    "promotions",
    "priority_rules",
    "schedule_slots",
    "posts",
    "post_targets",
    "jobs",
    "job_events",
    "audit_events",
    "ai_generations",
    "ai_usage_daily",
    "metrics",
    "competitors",
    "notifications",
    "error_log",
    "backups",
    "ad_budget_weeks",
    "commercial_calendar",
    # ADR-025: Fuentes autorizadas (migración 0009).
    "fuentes_autorizadas",
    "fuentes_publicaciones",
    "fuentes_lecturas",
}


def _tables(engine: Engine) -> set[str]:
    return set(inspect(engine).get_table_names()) - {"alembic_version"}


def test_upgrade_y_downgrade(tmp_path: Path) -> None:
    engine = create_db_engine(tmp_path / "m.db")
    assert _tables(engine) == set()
    upgrade_to_head(engine)
    assert _tables(engine) == EXPECTED_TABLES
    upgrade_to_head(engine)  # idempotente
    downgrade_to_base(engine)
    assert _tables(engine) == set()
    upgrade_to_head(engine)
    assert _tables(engine) == EXPECTED_TABLES
    engine.dispose()


def test_modelos_y_migracion_sin_deriva(db_engine: Engine) -> None:
    with db_engine.connect() as conn:
        context = MigrationContext.configure(conn, opts={"compare_type": True})
        diff = compare_metadata(context, Base.metadata)
    assert diff == []


def test_pragmas_e_indices(db_engine: Engine) -> None:
    with db_engine.connect() as conn:
        assert conn.execute(text("PRAGMA journal_mode")).scalar() == "wal"
        assert conn.execute(text("PRAGMA foreign_keys")).scalar() == 1
        assert conn.execute(text("PRAGMA busy_timeout")).scalar() == 5000
    insp = inspect(db_engine)
    jobs_idx = {i["name"]: i["column_names"] for i in insp.get_indexes("jobs")}
    assert jobs_idx["ix_jobs_status_run_at"] == ["status", "run_at"]
    uniques = {tuple(u["column_names"]) for u in insp.get_unique_constraints("jobs")}
    assert ("idempotency_key",) in uniques
    media = {tuple(u["column_names"]) for u in insp.get_unique_constraints("media_files")}
    assert ("drive_file_id",) in media
    targets = {tuple(u["column_names"]) for u in insp.get_unique_constraints("post_targets")}
    assert ("post_id", "platform") in targets


def test_la_app_migra_al_arrancar(client: object, settings: Settings) -> None:
    engine = create_db_engine(settings.db_path)
    assert _tables(engine) == EXPECTED_TABLES
    engine.dispose()
