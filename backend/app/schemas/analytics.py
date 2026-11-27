"""Formas de la Fase 9 (analítica) según el Contrato API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt

from app.schemas.automation import PostItem

Network = Literal["facebook", "instagram", "tiktok", "whatsapp"]


class DayCount(BaseModel):
    dia: str
    publicadas: int
    #: F-12: paquetes asistidos entregados (WhatsApp/TikTok); NO son publicaciones reales.
    listas_a_mano: int = 0


class DashboardSummary(BaseModel):
    publicaciones_hoy: int
    programadas_semana: int
    fallidas_por_revisar: int
    consumo_ia_mes_cop: int
    presupuesto_publicidad_usado_cop: int
    presupuesto_publicidad_semanal_cop: int
    proximas: list[PostItem]
    por_dia: list[DayCount]


class NetworkStat(BaseModel):
    red: Network
    alcance: int
    interacciones: int
    clics: int


class SeriesPoint(BaseModel):
    dia: str
    instagram: int | None = None
    facebook: int | None = None
    tiktok: int | None = None
    whatsapp: int | None = None


class StatsResponse(BaseModel):
    por_red: list[NetworkStat]
    serie: list[SeriesPoint]


class ManualMetricsIn(BaseModel):
    """Registro manual de métricas de una publicación de TikTok o WhatsApp."""

    model_config = ConfigDict(extra="forbid")

    publicacion_id: StrictInt = Field(gt=0)
    alcance: StrictInt | None = Field(default=None, ge=0)
    interacciones: StrictInt | None = Field(default=None, ge=0)
    guardados: StrictInt | None = Field(default=None, ge=0)
    comentarios: StrictInt | None = Field(default=None, ge=0)
    compartidos: StrictInt | None = Field(default=None, ge=0)
    vistas: StrictInt | None = Field(default=None, ge=0)
    clics: StrictInt | None = Field(default=None, ge=0)


class ManualMetricsOut(BaseModel):
    guardadas: int


class SupportItem(BaseModel):
    metrica: str
    observacion: str


class RecommendationItem(BaseModel):
    titulo: str
    propuesta: str
    datos_de_soporte: list[SupportItem]
    confianza: Literal["baja", "media", "alta"]
    limitaciones: str


class RecommendationsResponse(BaseModel):
    """Última corrida de recomendaciones. ``estado`` explica por qué puede venir vacía."""

    id: int | None = None
    estado: Literal["ok", "sin_muestra", "tope_ia", "error_ia", "sin_generar"]
    mensaje: str
    generado_en: str | None = None
    periodo: str | None = None
    muestra: int = 0
    muestra_minima: int = 0
    simulado: bool = False
    aviso: str
    recomendaciones: list[RecommendationItem] = Field(default_factory=list)
    descartadas: int = 0


class ProposalItem(BaseModel):
    id: int
    tipo: Literal["peso", "presupuesto"]
    objetivo: str
    descripcion: str
    actual: float | None = None
    propuesto: float
    rango: list[float] | None = None
    estado: Literal["propuesta", "aceptada", "rechazada", "invalida"]
    motivo: str
    soporte: dict[str, Any]
    confianza: Literal["baja", "media", "alta"]
    creada_en: str
    decidida_en: str | None = None


class ProposalPage(BaseModel):
    items: list[ProposalItem]
    total: int
    page: int = 1
    page_size: int = 50
