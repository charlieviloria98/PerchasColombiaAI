"""Esquemas de ``/api/campaigns`` (formas del Contrato API) y de sus promociones."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Literal, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

CampaignState = Literal["borrador", "activa", "finalizada"]
NetworkName = Literal["facebook", "instagram", "tiktok", "whatsapp"]

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
RequiredText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
]
LongText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]


class CampaignItem(BaseModel):
    """Forma de la lista: ``{id, nombre, inicia, termina, redes, estado}``."""

    id: int
    nombre: str
    inicia: str | None
    termina: str | None
    redes: list[NetworkName]
    estado: CampaignState


class CampaignPage(BaseModel):
    items: list[CampaignItem]
    total: int
    page: int
    page_size: int


class ProductIn(BaseModel):
    """Producto asociado a una campaña (puede apuntar a un archivo del inventario)."""

    model_config = ConfigDict(extra="forbid")

    nombre: Name
    descripcion: LongText | None = None
    archivo_drive_id: Annotated[str, StringConstraints(min_length=1, max_length=200)] | None = None
    categoria: Annotated[str, StringConstraints(min_length=1, max_length=100)] | None = None
    activo: bool = True


class ProductOut(BaseModel):
    id: int
    nombre: str
    descripcion: str | None
    archivo_drive_id: str | None
    categoria: str | None
    activo: bool


class CampaignCreate(BaseModel):
    """``POST /api/campaigns``: lo mínimo del contrato más campos opcionales."""

    model_config = ConfigDict(extra="forbid")

    nombre: Name
    inicia: date
    termina: date
    redes: list[NetworkName] = Field(min_length=1, max_length=4)
    descripcion: LongText | None = None
    prioridad: int = Field(default=0, ge=0, le=100)
    condiciones_autorizadas: LongText | None = None
    max_por_semana: int | None = Field(default=None, ge=1, le=14)
    estado: CampaignState = "borrador"
    productos: list[ProductIn] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def _fechas(self) -> Self:
        if self.termina < self.inicia:
            raise ValueError("La fecha de fin no puede ser anterior a la de inicio.")
        if len(set(self.redes)) != len(self.redes):
            raise ValueError("Las redes no pueden repetirse.")
        return self


class CampaignUpdate(BaseModel):
    """``PUT /api/campaigns/{id}``: solo se cambia lo que se envía."""

    model_config = ConfigDict(extra="forbid")

    nombre: Name | None = None
    inicia: date | None = None
    termina: date | None = None
    redes: list[NetworkName] | None = Field(default=None, min_length=1, max_length=4)
    descripcion: LongText | None = None
    prioridad: int | None = Field(default=None, ge=0, le=100)
    condiciones_autorizadas: LongText | None = None
    max_por_semana: int | None = Field(default=None, ge=1, le=14)
    estado: CampaignState | None = None
    productos: list[ProductIn] | None = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def _repetidas(self) -> Self:
        if self.redes is not None and len(set(self.redes)) != len(self.redes):
            raise ValueError("Las redes no pueden repetirse.")
        return self


class PromotionIn(BaseModel):
    """Promoción con condiciones autorizadas y vigencia (zona America/Bogota)."""

    model_config = ConfigDict(extra="forbid")

    titulo: Name
    condiciones_autorizadas: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
    ]
    vigente_desde: AwareDatetime
    vigente_hasta: AwareDatetime
    activa: bool = True
    porcentaje_descuento: float | None = Field(default=None, ge=0, le=100)
    precio_cop: int | None = Field(default=None, ge=0, le=1_000_000_000)

    @model_validator(mode="after")
    def _vigencia(self) -> Self:
        if self.vigente_hasta <= self.vigente_desde:
            raise ValueError("La fecha de fin debe ser posterior a la de inicio.")
        return self


class PromotionOut(BaseModel):
    id: int
    titulo: str
    condiciones_autorizadas: str
    vigente_desde: str
    vigente_hasta: str
    activa: bool
    vigente_ahora: bool


class CampaignDetail(CampaignItem):
    descripcion: str | None
    prioridad: int
    condiciones_autorizadas: str | None
    max_por_semana: int | None
    carpeta_drive: str | None
    productos: list[ProductOut]
    promociones: list[PromotionOut]
    creada_en: datetime | None = None
