"""Esquemas de ``/api/master-document`` (forma EXACTA del contrato) y endpoints extra."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class MasterDocOut(BaseModel):
    """Contrato: ``{version, estado, validado_en?, errores?}``."""

    version: str | None
    estado: Literal["valido", "con_errores", "sin_cargar"]
    validado_en: str | None = None
    errores: list[str] | None = None


class MasterDocSourceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    documento: str = Field(min_length=5, max_length=300, description="ID o URL del Google Doc")


class MasterDocSourceOut(BaseModel):
    id: str | None = None
    nombre: str | None = None


class MasterDocSyncOut(BaseModel):
    resultado: Literal[
        "sin_cambios", "aplicada", "pendiente_aprobacion", "invalida", "rechazada_antes"
    ]
    version: str | None = None
    errores: list[str] = Field(default_factory=list)
    cambios_sensibles: list[str] = Field(default_factory=list)


class MasterDocDecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: str = Field(min_length=1, max_length=20, pattern=r"^\d+$")


class MasterDocDecisionOut(BaseModel):
    version: str
    aprobada: bool


class MasterDocChangesOut(BaseModel):
    pendiente: dict[str, Any] | None = None
    permisos: dict[str, Any]
    editores_autorizados: list[str] | None = None
    ultimo_modificador: dict[str, Any] | None = None


class MasterDocEditorsIO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    correos: list[str] = Field(default_factory=list, max_length=50)


class MasterDocFactsOut(BaseModel):
    """Lo que el motor de IA puede usar (solo la versión aprobada)."""

    version: str | None
    precios: list[str]
    promociones: list[dict[str, Any]]
    contacto: dict[str, Any]
    condiciones: list[str]
    materiales: list[str]
    secciones: list[str]
