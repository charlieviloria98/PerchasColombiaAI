"""Fase 6: datos de campañas y del calendario comercial

Añade a ``campaigns`` las redes, la frecuencia máxima semanal, las condiciones comerciales
autorizadas y la ruta de la carpeta de Drive; a ``commercial_calendar``, la regla de cálculo,
la marca verificada/por confirmar y los datos para proponer campañas.

Revision ID: 0006
Revises: 0001
Create Date: 2026-11-26 12:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("campaigns", schema=None) as batch_op:
        batch_op.add_column(sa.Column("platforms", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("max_per_week", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("authorized_conditions", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("drive_folder_path", sa.String(length=300), nullable=True))

    with op.batch_alter_table("commercial_calendar", schema=None) as batch_op:
        batch_op.add_column(sa.Column("event_key", sa.String(length=60), nullable=True))
        batch_op.add_column(sa.Column("rule", sa.String(length=300), nullable=True))
        batch_op.add_column(
            sa.Column("verified", sa.Boolean(), server_default=sa.true(), nullable=False)
        )
        batch_op.add_column(sa.Column("suggested_categories", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("lead_days", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("commercial_calendar", schema=None) as batch_op:
        batch_op.drop_column("lead_days")
        batch_op.drop_column("suggested_categories")
        batch_op.drop_column("verified")
        batch_op.drop_column("rule")
        batch_op.drop_column("event_key")

    with op.batch_alter_table("campaigns", schema=None) as batch_op:
        batch_op.drop_column("drive_folder_path")
        batch_op.drop_column("authorized_conditions")
        batch_op.drop_column("max_per_week")
        batch_op.drop_column("platforms")
