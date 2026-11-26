"""Entorno de Alembic. Usa el engine inyectado o, desde la CLI, la BD real de la app."""

from __future__ import annotations

from alembic import context
from sqlalchemy import Engine

from app.core.config import get_settings
from app.models import Base
from app.storage.db import create_db_engine

target_metadata = Base.metadata


def _get_engine() -> Engine:
    engine = context.config.attributes.get("engine")
    if isinstance(engine, Engine):
        return engine
    settings = get_settings()
    settings.ensure_dirs()
    return create_db_engine(settings.db_path)


def run_migrations_online() -> None:
    engine = _get_engine()
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=True,
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()


run_migrations_online()
