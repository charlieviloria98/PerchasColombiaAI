"""Ejecución programática de las migraciones Alembic."""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine

BACKEND_DIR = Path(__file__).resolve().parents[2]
MIGRATIONS_DIR = BACKEND_DIR / "migrations"


def make_alembic_config(engine: Engine | None = None) -> Config:
    """Config de Alembic. Si se pasa un engine, las migraciones usan ese engine."""
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(MIGRATIONS_DIR))
    if engine is not None:
        config.attributes["engine"] = engine
    return config


def upgrade_to_head(engine: Engine) -> None:
    command.upgrade(make_alembic_config(engine), "head")


def downgrade_to_base(engine: Engine) -> None:
    command.downgrade(make_alembic_config(engine), "base")
