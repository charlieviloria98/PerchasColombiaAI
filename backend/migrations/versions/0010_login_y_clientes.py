"""Login multicliente (Etapa 1): tablas ``clientes`` y ``usuarios``; Perchas es el cliente 1

Solo crea tablas nuevas y el cliente 1; no toca ninguna tabla existente. La bajada las borra.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-14 12:00:00
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

from app.models.base import UtcDateTime

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    clientes = op.create_table(
        "clientes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("nombre", sa.String(length=120), nullable=False),
        sa.Column("estado", sa.String(length=12), nullable=False),
        sa.Column("created_at", UtcDateTime(), nullable=False),
        sa.Column("updated_at", UtcDateTime(), nullable=False),
        sa.CheckConstraint(
            "estado IN ('activo', 'suspendido')", name=op.f("ck_clientes_estado_valido")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_clientes")),
        sa.UniqueConstraint("nombre", name=op.f("uq_clientes_nombre")),
    )
    op.create_table(
        "usuarios",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("correo", sa.String(length=254), nullable=False),
        sa.Column("nombre", sa.String(length=120), nullable=True),
        sa.Column("rol", sa.String(length=10), nullable=False),
        sa.Column("cliente_id", sa.Integer(), nullable=True),
        sa.Column("activo", sa.Boolean(), nullable=False),
        sa.Column("google_sub", sa.String(length=64), nullable=True),
        sa.Column("ultimo_acceso", UtcDateTime(), nullable=True),
        sa.Column("created_at", UtcDateTime(), nullable=False),
        sa.Column("updated_at", UtcDateTime(), nullable=False),
        sa.CheckConstraint("rol IN ('admin', 'cliente')", name=op.f("ck_usuarios_rol_valido")),
        sa.CheckConstraint(
            "(rol = 'admin' AND cliente_id IS NULL) OR "
            "(rol = 'cliente' AND cliente_id IS NOT NULL)",
            name=op.f("ck_usuarios_rol_y_cliente"),
        ),
        sa.ForeignKeyConstraint(
            ["cliente_id"],
            ["clientes.id"],
            name=op.f("fk_usuarios_cliente_id_clientes"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_usuarios")),
        sa.UniqueConstraint("correo", name=op.f("uq_usuarios_correo")),
        sa.UniqueConstraint("google_sub", name=op.f("uq_usuarios_google_sub")),
    )
    now = datetime.now(UTC)
    op.bulk_insert(
        clientes,
        [
            {
                "id": 1,
                "nombre": "Perchas Colombia",
                "estado": "activo",
                "created_at": now,
                "updated_at": now,
            }
        ],
    )


def downgrade() -> None:
    op.drop_table("usuarios")
    op.drop_table("clientes")
