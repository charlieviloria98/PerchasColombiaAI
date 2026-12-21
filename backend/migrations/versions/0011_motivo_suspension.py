"""REDXORIA: motivo de suspensión del cliente (``clientes.motivo_suspension``)

Solo agrega una columna NULABLE (máx. 280 caracteres) a ``clientes``; no toca filas ni otras
tablas. Las filas existentes quedan con ``NULL`` (sin motivo). La bajada quita la columna.

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-21 12:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "clientes", sa.Column("motivo_suspension", sa.String(length=280), nullable=True)
    )


def downgrade() -> None:
    # DROP COLUMN nativo (SQLite >= 3.35): no reconstruye la tabla, así que no choca con la llave
    # foránea ``usuarios.cliente_id`` (ON DELETE RESTRICT) como lo haría el modo batch.
    op.execute("ALTER TABLE clientes DROP COLUMN motivo_suspension")
