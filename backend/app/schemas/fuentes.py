"""Esquemas de ``/api/fuentes/*``. Ninguna respuesta incluye URL de CDN ni texto de origen.

Las redes viajan en minúsculas (``instagram``, ``facebook``, ``tiktok``, ``whatsapp``); el modelo
las guarda en mayúsculas.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Red = Literal["instagram", "facebook", "tiktok"]
RedDestino = Literal["instagram", "facebook", "tiktok", "whatsapp"]
Categoria = Literal["bordados", "estampados", "dotaciones", "camisas_polos"]


class FuenteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    red: Red
    cuenta: str = Field(min_length=1, max_length=200)
    permiso_otorgado_por: str = Field(min_length=2, max_length=120)
    permiso_confirmado: Literal[True]
    declaracion_version: Literal["v1"]
    categoria: Categoria
    redes_destino: list[RedDestino] | None = Field(default=None, min_length=1, max_length=4)
    importar_desde_dias: int = Field(default=0, ge=0, le=30)
    etiqueta: str | None = Field(default=None, max_length=100)
    codigo: str | None = Field(default=None, max_length=16)

    @field_validator("permiso_otorgado_por", "etiqueta")
    @classmethod
    def _strip(cls, value: str | None) -> str | None:
        return value.strip() if isinstance(value, str) else value


class FuentePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    estado: Literal["ACTIVA", "PAUSADA"] | None = None
    categoria: Categoria | None = None
    redes_destino: list[RedDestino] | None = Field(default=None, min_length=1, max_length=4)


class ConfigIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    presupuesto_mensual_usd: float = Field(ge=0, le=1000)
    codigo: str | None = Field(default=None, max_length=16)


class ContadoresOut(BaseModel):
    descargadas: int
    pendientes_aprobacion: int
    publicadas: int
    descartadas: int


class FuenteOut(BaseModel):
    id: int
    red: Red
    cuenta: str
    etiqueta: str | None
    estado: str
    motivo_pausa: str | None
    permiso_otorgado_por: str
    permiso_confirmado_en: datetime
    categoria: str
    redes_destino: list[RedDestino]
    ultima_lectura_en: datetime | None
    ultimo_error: str | None
    contadores: ContadoresOut


class ConexionOut(BaseModel):
    estado: str
    mensaje: str


class PresupuestoOut(BaseModel):
    mes: str
    gastado_usd: float
    limite_usd: float
    pausado: bool


class FuentesOut(BaseModel):
    items: list[FuenteOut]
    conexion: ConexionOut
    presupuesto: PresupuestoOut
    proxima_lectura: datetime | None
    lectura_en_curso: bool


class PublicacionOut(BaseModel):
    id: int
    fecha_origen: datetime | None
    tipo: str
    estado: str
    motivo: str | None
    post_id: int | None
    estado_trabajo: str | None


class PublicacionesOut(BaseModel):
    items: list[PublicacionOut]
    page: int
    total: int


class LeerAhoraOut(BaseModel):
    aceptada: bool = True
