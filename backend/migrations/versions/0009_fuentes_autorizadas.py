"""ADR-025: Fuentes autorizadas (cuentas de origen, publicaciones vistas y libro de lecturas)

Solo crea tablas nuevas; no toca ninguna existente. La bajada borra las 3 tablas.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-01 12:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.models.base import UtcDateTime

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "fuentes_autorizadas",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("red", sa.String(length=20), nullable=False),
        sa.Column("identificador", sa.String(length=200), nullable=False),
        sa.Column("etiqueta", sa.String(length=100), nullable=True),
        sa.Column("permiso_otorgado_por", sa.String(length=120), nullable=False),
        sa.Column("permiso_confirmado_en", UtcDateTime(), nullable=False),
        sa.Column("declaracion_version", sa.String(length=10), nullable=False),
        sa.Column("categoria", sa.String(length=40), nullable=False),
        sa.Column("redes_destino", sa.JSON(), nullable=False),
        sa.Column("importar_desde", UtcDateTime(), nullable=False),
        sa.Column("estado", sa.String(length=12), nullable=False),
        sa.Column("motivo_pausa", sa.String(length=200), nullable=True),
        sa.Column("ultima_lectura_en", UtcDateTime(), nullable=True),
        sa.Column("ultimo_error_codigo", sa.String(length=60), nullable=True),
        sa.Column("errores_seguidos", sa.Integer(), nullable=False),
        sa.Column("created_at", UtcDateTime(), nullable=False),
        sa.Column("updated_at", UtcDateTime(), nullable=False),
        sa.CheckConstraint(
            "red IN ('INSTAGRAM', 'FACEBOOK', 'TIKTOK')",
            name=op.f("ck_fuentes_autorizadas_red_valida"),
        ),
        sa.CheckConstraint(
            "estado IN ('ACTIVA', 'PAUSADA', 'ELIMINADA')",
            name=op.f("ck_fuentes_autorizadas_estado_valido"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_fuentes_autorizadas")),
    )
    op.create_index(
        "uq_fuente_activa",
        "fuentes_autorizadas",
        ["red", "identificador"],
        unique=True,
        sqlite_where=sa.text("estado <> 'ELIMINADA'"),
    )
    op.create_table(
        "fuentes_publicaciones",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("fuente_id", sa.Integer(), nullable=False),
        sa.Column("red", sa.String(length=20), nullable=False),
        sa.Column("id_origen", sa.String(length=100), nullable=False),
        sa.Column("publicada_en_origen", UtcDateTime(), nullable=True),
        sa.Column("tipo", sa.String(length=12), nullable=False),
        sa.Column("num_elementos", sa.Integer(), nullable=False),
        sa.Column("texto_origen", sa.Text(), nullable=True),
        sa.Column("sha256_original", sa.String(length=64), nullable=True),
        sa.Column("estado", sa.String(length=12), nullable=False),
        sa.Column("motivo", sa.String(length=300), nullable=True),
        sa.Column("codigo_motivo", sa.String(length=60), nullable=True),
        sa.Column("intentos", sa.Integer(), nullable=False),
        sa.Column("meta", sa.JSON(), nullable=True),
        sa.Column("post_id", sa.Integer(), nullable=True),
        sa.Column("created_at", UtcDateTime(), nullable=False),
        sa.Column("updated_at", UtcDateTime(), nullable=False),
        sa.CheckConstraint(
            "estado IN ('DETECTADA', 'ANTERIOR', 'DESCARGADA', 'EN_DRIVE', 'TEXTO_LISTO', "
            "'EN_COLA', 'DESCARTADA', 'ERROR')",
            name=op.f("ck_fuentes_publicaciones_estado_valido"),
        ),
        sa.CheckConstraint(
            "tipo IN ('IMAGEN', 'VIDEO', 'CARRUSEL')",
            name=op.f("ck_fuentes_publicaciones_tipo_valido"),
        ),
        sa.ForeignKeyConstraint(
            ["fuente_id"],
            ["fuentes_autorizadas.id"],
            name=op.f("fk_fuentes_publicaciones_fuente_id_fuentes_autorizadas"),
        ),
        sa.ForeignKeyConstraint(
            ["post_id"],
            ["posts.id"],
            name=op.f("fk_fuentes_publicaciones_post_id_posts"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_fuentes_publicaciones")),
        sa.UniqueConstraint("red", "id_origen", name="uq_fuente_pub_origen"),
    )
    op.create_index(
        op.f("ix_fuentes_publicaciones_sha256_original"),
        "fuentes_publicaciones",
        ["sha256_original"],
    )
    op.create_index(
        "ix_fuentes_publicaciones_fuente_estado",
        "fuentes_publicaciones",
        ["fuente_id", "estado"],
    )
    op.create_table(
        "fuentes_lecturas",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("fuente_id", sa.Integer(), nullable=True),
        sa.Column("herramienta", sa.String(length=80), nullable=False),
        sa.Column("origen", sa.String(length=12), nullable=False),
        sa.Column("iniciada_en", UtcDateTime(), nullable=False),
        sa.Column("resultado", sa.String(length=14), nullable=False),
        sa.Column("items_recibidos", sa.Integer(), nullable=False),
        sa.Column("costo_micro_usd", sa.Integer(), nullable=False),
        sa.Column("log_id", sa.String(length=100), nullable=True),
        sa.Column("mes_local", sa.String(length=7), nullable=False),
        sa.CheckConstraint(
            "origen IN ('PROGRAMADA', 'MANUAL')", name=op.f("ck_fuentes_lecturas_origen_valido")
        ),
        sa.CheckConstraint(
            "resultado IN ('RESERVADA', 'OK', 'ERROR', 'SIN_CONEXION')",
            name=op.f("ck_fuentes_lecturas_resultado_valido"),
        ),
        sa.ForeignKeyConstraint(
            ["fuente_id"],
            ["fuentes_autorizadas.id"],
            name=op.f("fk_fuentes_lecturas_fuente_id_fuentes_autorizadas"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_fuentes_lecturas")),
    )
    op.create_index(op.f("ix_fuentes_lecturas_mes_local"), "fuentes_lecturas", ["mes_local"])


def downgrade() -> None:
    op.drop_index(op.f("ix_fuentes_lecturas_mes_local"), table_name="fuentes_lecturas")
    op.drop_table("fuentes_lecturas")
    op.drop_index("ix_fuentes_publicaciones_fuente_estado", table_name="fuentes_publicaciones")
    op.drop_index(
        op.f("ix_fuentes_publicaciones_sha256_original"), table_name="fuentes_publicaciones"
    )
    op.drop_table("fuentes_publicaciones")
    op.drop_index("uq_fuente_activa", table_name="fuentes_autorizadas")
    op.drop_table("fuentes_autorizadas")
