"""Formas de ``/api/notifications`` y ``/api/settings/notifications`` (Contrato API)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, StrictBool


class UnreadCount(BaseModel):
    count: int


class NotificationItem(BaseModel):
    id: int
    nivel: Literal["info", "advertencia", "error", "critica"]
    titulo: str
    mensaje: str
    creada_en: str
    leida: bool
    entidad: str | None = None


class NotificationPage(BaseModel):
    items: list[NotificationItem]
    total: int
    page: int
    page_size: int


class NotificationPrefs(BaseModel):
    errores: bool
    presupuesto: bool
    resumen_semanal: bool


class NotificationPrefsIn(BaseModel):
    """PUT: todos los campos son booleanos estrictos (sin ``"false"`` como texto)."""

    model_config = ConfigDict(extra="forbid")

    errores: StrictBool
    presupuesto: StrictBool
    resumen_semanal: StrictBool


class MarkedRead(BaseModel):
    marcadas: int
