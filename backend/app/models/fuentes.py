"""Fuentes autorizadas (ADR-025): cuentas de origen, sus publicaciones y el libro de lecturas."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UtcDateTime


class FuenteAutorizada(TimestampMixin, Base):
    """Cuenta de un familiar que dio permiso. El handle solo vive en la base local."""

    __tablename__ = "fuentes_autorizadas"
    __table_args__ = (
        CheckConstraint("red IN ('INSTAGRAM', 'FACEBOOK', 'TIKTOK')", name="red_valida"),
        CheckConstraint("estado IN ('ACTIVA', 'PAUSADA', 'ELIMINADA')", name="estado_valido"),
        Index(
            "uq_fuente_activa",
            "red",
            "identificador",
            unique=True,
            sqlite_where=text("estado <> 'ELIMINADA'"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    red: Mapped[str] = mapped_column(String(20), nullable=False)
    identificador: Mapped[str] = mapped_column(String(200), nullable=False)
    etiqueta: Mapped[str | None] = mapped_column(String(100))
    permiso_otorgado_por: Mapped[str] = mapped_column(String(120), nullable=False)
    permiso_confirmado_en: Mapped[datetime] = mapped_column(UtcDateTime, nullable=False)
    declaracion_version: Mapped[str] = mapped_column(String(10), nullable=False)
    categoria: Mapped[str] = mapped_column(String(40), nullable=False)
    redes_destino: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    importar_desde: Mapped[datetime] = mapped_column(UtcDateTime, nullable=False)
    estado: Mapped[str] = mapped_column(String(12), default="ACTIVA", nullable=False)
    motivo_pausa: Mapped[str | None] = mapped_column(String(200))
    ultima_lectura_en: Mapped[datetime | None] = mapped_column(UtcDateTime)
    ultimo_error_codigo: Mapped[str | None] = mapped_column(String(60))
    errores_seguidos: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class FuentePublicacion(TimestampMixin, Base):
    """Publicación de origen ya vista (deduplicación) y su avance. Sin URL de CDN."""

    __tablename__ = "fuentes_publicaciones"
    __table_args__ = (
        UniqueConstraint("red", "id_origen", name="uq_fuente_pub_origen"),
        Index("ix_fuentes_publicaciones_fuente_estado", "fuente_id", "estado"),
        CheckConstraint(
            "estado IN ('DETECTADA', 'ANTERIOR', 'DESCARGADA', 'EN_DRIVE', 'TEXTO_LISTO', "
            "'EN_COLA', 'DESCARTADA', 'ERROR')",
            name="estado_valido",
        ),
        CheckConstraint("tipo IN ('IMAGEN', 'VIDEO', 'CARRUSEL')", name="tipo_valido"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fuente_id: Mapped[int] = mapped_column(ForeignKey("fuentes_autorizadas.id"), nullable=False)
    red: Mapped[str] = mapped_column(String(20), nullable=False)
    id_origen: Mapped[str] = mapped_column(String(100), nullable=False)
    publicada_en_origen: Mapped[datetime | None] = mapped_column(UtcDateTime)
    tipo: Mapped[str] = mapped_column(String(12), nullable=False)
    num_elementos: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    texto_origen: Mapped[str | None] = mapped_column(Text)
    sha256_original: Mapped[str | None] = mapped_column(String(64), index=True)
    estado: Mapped[str] = mapped_column(String(12), default="DETECTADA", nullable=False)
    motivo: Mapped[str | None] = mapped_column(String(300))
    codigo_motivo: Mapped[str | None] = mapped_column(String(60))
    intentos: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    meta: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    post_id: Mapped[int | None] = mapped_column(ForeignKey("posts.id", ondelete="SET NULL"))


class FuenteLectura(Base):
    """Libro del presupuesto: una fila por lectura de pago (reservada antes de llamar)."""

    __tablename__ = "fuentes_lecturas"
    __table_args__ = (
        CheckConstraint("origen IN ('PROGRAMADA', 'MANUAL')", name="origen_valido"),
        CheckConstraint(
            "resultado IN ('RESERVADA', 'OK', 'ERROR', 'SIN_CONEXION')", name="resultado_valido"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fuente_id: Mapped[int | None] = mapped_column(ForeignKey("fuentes_autorizadas.id"))
    herramienta: Mapped[str] = mapped_column(String(80), nullable=False)
    origen: Mapped[str] = mapped_column(String(12), nullable=False)
    iniciada_en: Mapped[datetime] = mapped_column(UtcDateTime, nullable=False)
    resultado: Mapped[str] = mapped_column(String(14), nullable=False)
    items_recibidos: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    costo_micro_usd: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    log_id: Mapped[str | None] = mapped_column(String(100))
    mes_local: Mapped[str] = mapped_column(String(7), nullable=False, index=True)
