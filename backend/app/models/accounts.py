"""Clientes de la plataforma y usuarios que inician sesión con Google (login multicliente, Etapa 1).

- ``clientes``: cada negocio que usa la app. El cliente 1 es Perchas Colombia: todo lo que existía
  antes de esta migración le pertenece.
- ``usuarios``: personas autorizadas. No hay contraseñas: se entra con Google y el correo debe estar
  en esta tabla. ``google_sub`` se fija en el primer inicio de sesión y desde entonces debe
  coincidir (evita que un correo reasignado en Google herede el acceso).
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UtcDateTime

ROL_ADMIN = "admin"
ROL_CLIENTE = "cliente"
ESTADO_ACTIVO = "activo"
ESTADO_SUSPENDIDO = "suspendido"
#: Cliente al que pertenecen todos los datos existentes (Perchas Colombia).
CLIENTE_PERCHAS_ID = 1
#: Largo máximo del motivo de suspensión (migración 0011).
MAX_MOTIVO_SUSPENSION = 280


class Cliente(TimestampMixin, Base):
    __tablename__ = "clientes"
    __table_args__ = (CheckConstraint("estado IN ('activo', 'suspendido')", name="estado_valido"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nombre: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    estado: Mapped[str] = mapped_column(String(12), nullable=False, default=ESTADO_ACTIVO)
    #: Motivo que dejó el administrador al suspender (lo ve la persona). Se borra al reactivar.
    motivo_suspension: Mapped[str | None] = mapped_column(
        String(MAX_MOTIVO_SUSPENSION), nullable=True
    )


class Usuario(TimestampMixin, Base):
    __tablename__ = "usuarios"
    __table_args__ = (
        CheckConstraint("rol IN ('admin', 'cliente')", name="rol_valido"),
        CheckConstraint(
            "(rol = 'admin' AND cliente_id IS NULL) OR "
            "(rol = 'cliente' AND cliente_id IS NOT NULL)",
            name="rol_y_cliente",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    correo: Mapped[str] = mapped_column(String(254), nullable=False, unique=True)
    nombre: Mapped[str | None] = mapped_column(String(120), nullable=True)
    rol: Mapped[str] = mapped_column(String(10), nullable=False)
    cliente_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("clientes.id", ondelete="RESTRICT"), nullable=True
    )
    activo: Mapped[bool] = mapped_column(nullable=False, default=True)
    google_sub: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    ultimo_acceso: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
