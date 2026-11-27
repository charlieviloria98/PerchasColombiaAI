"""ADR-021 / P-20: estado ``PENDIENTE_APROBACION`` (aprobación del dueño por publicación)

Qué hace:

1. Amplía las restricciones CHECK de ``jobs.status``, ``post_targets.status`` y
   ``job_events.from_status/to_status`` con el valor nuevo. SQLite no permite alterar un CHECK:
   se hace con el procedimiento documentado ``PRAGMA writable_schema`` (cambia solo el texto del
   esquema, no reescribe filas ni toca las llaves foráneas ni los triggers de ``job_events``;
   reconstruir las tablas con ``ON DELETE CASCADE`` activo borraría los eventos inmutables).
2. Rehace el índice único parcial ``uq_jobs_publicar_activo_por_destino`` (migración 0007) para
   que el estado nuevo cuente como "activo".
3. DECISIÓN sobre lo que ya existía: todo trabajo de publicación pendiente de publicarse
   (``PENDIENTE``, ``PROGRAMADO`` o ``REPROGRAMADO``) pasa a ``PENDIENTE_APROBACION``, con su
   destino en ``post_targets`` espejado. Ninguno tiene aprobación y el motor nunca publica sin
   ella; así el dueño los ve en «Por aprobar» y, si su hora ya pasó, el motor los omite al
   arrancar ("sin aprobación del dueño"). Los ``PROCESANDO`` no se tocan: el motor los libera
   al arrancar y la puerta de aprobación los devuelve a pendiente. No se escriben eventos de
   ``job_events`` ni de auditoría aquí (están encadenados con HMAC y la clave no existe en la
   migración); el cambio queda en ``updated_at``.

Bajada: los trabajos ``PENDIENTE_APROBACION`` vuelven a ``PENDIENTE`` (que el motor anterior NO
reclama: nunca se publica algo sin aprobar al volver atrás) y se restaura el índice 0007. Las
restricciones de ``job_events`` se dejan ampliadas: esa tabla es de solo inserción y puede tener
filas con el estado nuevo.

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-26 18:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_INDEX = "uq_jobs_publicar_activo_por_destino"
_OLD_LIST = (
    "'PENDIENTE', 'PROGRAMADO', 'PROCESANDO', 'PUBLICADO', 'FALLIDO', 'REPROGRAMADO', 'OMITIDO'"
)
_NEW_LIST = (
    "'PENDIENTE', 'PENDIENTE_APROBACION', 'PROGRAMADO', 'PROCESANDO', 'PUBLICADO', 'FALLIDO', "
    "'REPROGRAMADO', 'OMITIDO'"
)
_OLD_ACTIVE = "('PENDIENTE', 'PROGRAMADO', 'PROCESANDO', 'REPROGRAMADO')"
_NEW_ACTIVE = "('PENDIENTE', 'PENDIENTE_APROBACION', 'PROGRAMADO', 'PROCESANDO', 'REPROGRAMADO')"
_TABLES_BOTH_WAYS = ("jobs", "post_targets")  # job_events solo se amplía (inmutable)
_TABLES_UP = ("jobs", "post_targets", "job_events")


def _rewrite_check(table: str, old: str, new: str) -> None:
    """Sustituye la lista de valores de los CHECK de estado en el esquema de ``table``."""
    bind = op.get_bind()
    version = int(bind.exec_driver_sql("PRAGMA schema_version").scalar() or 0)
    bind.exec_driver_sql("PRAGMA writable_schema=ON")
    bind.execute(
        sa.text(
            "UPDATE sqlite_master SET sql = replace(sql, :old, :new) "
            "WHERE type = 'table' AND name = :table"
        ),
        {"old": f"IN ({old})", "new": f"IN ({new})", "table": table},
    )
    bind.exec_driver_sql(f"PRAGMA schema_version={version + 1}")
    bind.exec_driver_sql("PRAGMA writable_schema=OFF")


def _create_index(active: str) -> None:
    op.create_index(
        _INDEX,
        "jobs",
        ["post_target_id"],
        unique=True,
        sqlite_where=sa.text(
            f"job_type = 'PUBLICAR' AND post_target_id IS NOT NULL AND status IN {active}"
        ),
    )


def upgrade() -> None:
    op.drop_index(_INDEX, table_name="jobs")
    for table in _TABLES_UP:
        _rewrite_check(table, _OLD_LIST, _NEW_LIST)
    op.execute(
        sa.text(
            "UPDATE jobs SET status = 'PENDIENTE_APROBACION', updated_at = CURRENT_TIMESTAMP "
            "WHERE job_type = 'PUBLICAR' AND status IN ('PENDIENTE', 'PROGRAMADO', 'REPROGRAMADO')"
        )
    )
    op.execute(
        sa.text(
            "UPDATE post_targets SET status = 'PENDIENTE_APROBACION', "
            "updated_at = CURRENT_TIMESTAMP "
            "WHERE published_at IS NULL AND external_id IS NULL "
            "AND status IN ('PENDIENTE', 'PROGRAMADO', 'REPROGRAMADO') "
            "AND id IN (SELECT post_target_id FROM jobs "
            "WHERE job_type = 'PUBLICAR' AND status = 'PENDIENTE_APROBACION' "
            "AND post_target_id IS NOT NULL)"
        )
    )
    _create_index(_NEW_ACTIVE)


def downgrade() -> None:
    op.drop_index(_INDEX, table_name="jobs")
    op.execute(
        sa.text("UPDATE jobs SET status = 'PENDIENTE' WHERE status = 'PENDIENTE_APROBACION'")
    )
    op.execute(
        sa.text(
            "UPDATE post_targets SET status = 'PENDIENTE' WHERE status = 'PENDIENTE_APROBACION'"
        )
    )
    for table in _TABLES_BOTH_WAYS:
        _rewrite_check(table, _NEW_LIST, _OLD_LIST)
    _create_index(_OLD_ACTIVE)
