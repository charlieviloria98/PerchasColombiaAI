"""A-01: un solo trabajo de publicación activo por destino

Índice único parcial sobre ``jobs(post_target_id)`` para ``job_type = 'PUBLICAR'`` y los estados
activos. Evita que dos trabajos del mismo destino (franjas distintas) se publiquen ambos.

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-26 15:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_INDEX = "uq_jobs_publicar_activo_por_destino"


def upgrade() -> None:
    op.create_index(
        _INDEX,
        "jobs",
        ["post_target_id"],
        unique=True,
        sqlite_where=sa.text(
            "job_type = 'PUBLICAR' AND post_target_id IS NOT NULL AND status IN "
            "('PENDIENTE', 'PROGRAMADO', 'PROCESANDO', 'REPROGRAMADO')"
        ),
    )


def downgrade() -> None:
    op.drop_index(_INDEX, table_name="jobs")
