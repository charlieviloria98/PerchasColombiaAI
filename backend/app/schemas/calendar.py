"""Esquemas de ``GET /api/calendar`` (forma exacta del Contrato API) y de las propuestas."""

from __future__ import annotations

from pydantic import BaseModel

from app.schemas.automation import PostItem


class CommercialDateItem(BaseModel):
    fecha: str
    nombre: str


class CalendarResponse(BaseModel):
    items: list[PostItem]
    fechas_comerciales: list[CommercialDateItem]


class ProposalItem(BaseModel):
    """Borrador de campaña sugerido por una fecha comercial. NUNCA incluye descuentos."""

    clave: str
    nombre: str
    fecha: str
    publicar_desde: str
    anticipacion_dias: int
    categorias_sugeridas: list[str]
    verificada: bool
    nota: str


class ProposalPage(BaseModel):
    items: list[ProposalItem]
    total: int
