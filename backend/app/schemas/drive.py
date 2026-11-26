"""Esquemas de ``/api/drive/*`` (formas EXACTAS del Contrato API) y de sus endpoints extra."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class DriveFolderOut(BaseModel):
    id: str
    nombre: str
    ruta: str
    archivos: int
    tipo: Literal["carpeta", "documento"] | None = None


class DriveFolderPage(BaseModel):
    items: list[DriveFolderOut]
    total: int
    page: int
    page_size: int


class DriveFileOut(BaseModel):
    id: str
    nombre: str
    tipo: str
    ruta: str
    ultimo_uso: str | None = None
    miniatura_url: str | None = None


class DriveFilePage(BaseModel):
    items: list[DriveFileOut]
    total: int
    page: int
    page_size: int


class DriveProgress(BaseModel):
    revisados: int
    total: int


class DriveStatusOut(BaseModel):
    ultima_sincronizacion: str | None = None
    sincronizando: bool
    progreso: DriveProgress | None = None


class DriveSyncStarted(BaseModel):
    estado: Literal["iniciada", "ya_en_curso"]


# --- endpoints extra ---------------------------------------------------------------------------
class DriveRootIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    folder_id: str = Field(min_length=5, max_length=128)


class DriveRootOut(BaseModel):
    id: str | None = None
    nombre: str | None = None
    elegida_en: str | None = None


class CategoryMapIO(BaseModel):
    """Mapeo carpeta de primer nivel -> categoría (``{"01_Bordados": "bordados"}``)."""

    model_config = ConfigDict(extra="forbid")

    items: dict[str, str] = Field(default_factory=dict, max_length=60)


class CampaignFolderIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    anio: int = Field(ge=2000, le=2100)
    mes: int = Field(ge=1, le=12)


class CampaignFolderOut(BaseModel):
    id: str
    ruta: str
    creada: bool
