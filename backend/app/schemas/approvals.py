"""Esquemas de ``/api/approvals`` (formas en español, ver Contrato API)."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Huella = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Red = Literal["facebook", "instagram", "tiktok", "whatsapp"]
SongId = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class MusicaAplicada(BaseModel):
    """Canción de fondo puesta en el video de esa red."""

    cancion_id: str
    nombre: str
    volumen: int
    conservar_audio: bool


class ApprovalItem(BaseModel):
    """Una publicación (una red) pendiente de aprobación, con su vista previa."""

    id: str
    post_id: int
    red: Red
    estado: str
    titulo: str | None = None
    texto: str | None = None
    hashtags: list[str] = Field(default_factory=list)
    programada_para: str | None = None
    simulado: bool
    campana: str | None = None
    promocion: str | None = None
    motivo_eleccion: str | None = None
    motivo_pendiente: str | None = None
    huella: str
    nombre_archivo: str | None = None
    tipo_archivo: Literal["imagen", "video"] | None = None
    miniatura_url: str | None = None
    archivo_url: str | None = None
    asistida: bool = False
    carpeta_asistida: str | None = None
    #: Se puede elegir música de fondo (video con su copia preparada y servicio disponible).
    musica_disponible: bool = False
    musica: MusicaAplicada | None = None


class ApprovalPage(BaseModel):
    items: list[ApprovalItem]
    total: int
    page: int = Field(ge=1)
    page_size: int


class ApprovalCount(BaseModel):
    pendientes: int


class ApprovalConfig(BaseModel):
    activa: bool
    desactivar_disponible: bool


class ApproveBody(BaseModel):
    """``huella``: la que vio el dueño en pantalla. Si ya no coincide, no se aprueba (F-06:
    obligatoria, como en el lote)."""

    model_config = ConfigDict(extra="forbid")

    huella: Huella


class PackageResult(BaseModel):
    carpeta: str
    entregado: bool
    detalle: str


class ApproveResponse(BaseModel):
    id: str
    estado: str
    huella: str
    paquete: PackageResult | None = None


class RejectBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    motivo: Annotated[str, StringConstraints(max_length=300)] | None = None


class RejectResponse(BaseModel):
    id: str
    estado: str


class TextBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    texto: Annotated[str, StringConstraints(min_length=1, max_length=5000)]


class TextResponse(BaseModel):
    item: ApprovalItem
    mensaje: str


class BatchEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    huella: Huella  # obligatoria: cada elemento se aprueba con SU huella


class BatchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: Annotated[list[BatchEntry], Field(min_length=1, max_length=50)]


class BatchResult(BaseModel):
    id: str
    aprobada: bool
    estado: str | None = None
    error: str | None = None


class BatchResponse(BaseModel):
    resultados: list[BatchResult]
    aprobadas: int


class DisableBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    codigo: Annotated[str, StringConstraints(max_length=16)] | None = None


class MusicBody(BaseModel):
    """``cancion_id`` ``None`` quita la música. ``volumen`` en %, de la canción."""

    model_config = ConfigDict(extra="forbid")

    cancion_id: SongId | None = None
    volumen: Annotated[int, Field(ge=5, le=100)] = 60
    conservar_audio: bool = True


class MusicResponse(BaseModel):
    item: ApprovalItem
    mensaje: str
