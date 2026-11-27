"""Esquemas de la API de la Fase 2 (formas EXACTAS del Contrato API)."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints

HHMM = Annotated[str, StringConstraints(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]


# ------------------------------------------------------------------ /api/automation
class AutomationStatus(BaseModel):
    activa: bool
    motor: Literal["funcionando", "detenido", "error"]
    en_cola: int
    vencidas: int
    proxima_publicacion: str | None = None


class PauseRequest(BaseModel):
    """Cuerpo de pause/resume: ``{"confirmacion": true}`` (+ ``plataforma`` opcional)."""

    model_config = ConfigDict(extra="forbid")

    confirmacion: StrictBool
    plataforma: Literal["facebook", "instagram", "tiktok", "whatsapp"] | None = None
    #: Código de F7-04 (obligatorio al reanudar cuando el servicio de códigos está instalado).
    codigo: Annotated[str, StringConstraints(max_length=16)] | None = None


# ------------------------------------------------------------------ /api/system/status
ServiceId = Literal["drive", "claude", "facebook", "instagram", "tiktok", "whatsapp", "motor"]
ServiceState = Literal["funcionando", "avisos", "sin_conexion", "sin_configurar", "verificando"]


class ServiceStatus(BaseModel):
    id: ServiceId
    estado: ServiceState
    simulado: bool
    detalle: str | None = None
    ultima_sincronizacion: str | None = None


class SystemStatus(BaseModel):
    servicios: list[ServiceStatus]
    #: Redes en modo real (ADR-024); vacío = todo en simulador (cinta SIMULADOR).
    redes_en_real: list[str] = []


# ------------------------------------------------------------------ /api/errors
class ErrorItem(BaseModel):
    id: int
    gravedad: Literal["baja", "media", "alta"]
    ocurrio_en: str
    que_paso: str
    que_hacer: str
    revisado: bool
    reintentable: bool


class ErrorPage(BaseModel):
    items: list[ErrorItem]
    total: int
    page: int
    page_size: int


# ------------------------------------------------------------------ /api/schedule
class ScheduleResponse(BaseModel):
    manana: str
    tarde: str
    zona_horaria: str


class ScheduleUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    manana: HHMM
    tarde: HHMM
    codigo: Annotated[str, StringConstraints(max_length=16)] | None = None


# ------------------------------------------------------------------ /api/posts
PostState = Literal[
    "pendiente",
    "pendiente_aprobacion",
    "programado",
    "procesando",
    "publicado",
    "fallido",
    "reprogramado",
    "omitido",
]


class PostItem(BaseModel):
    id: int
    titulo: str | None = None
    texto: str | None = None
    red: Literal["facebook", "instagram", "tiktok", "whatsapp"]
    estado: PostState
    programada_para: str | None = None
    publicada_en: str | None = None
    simulado: bool
    miniatura_url: str | None = None
    campana: str | None = None
    motivo: str | None = None
    #: Id externo del destino; ``asistido-…`` = «Listo para publicar a mano» (F-12).
    external_id: str | None = None


class PostPage(BaseModel):
    items: list[PostItem]
    total: int
    page: int = Field(ge=1)
    page_size: int
