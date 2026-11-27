"""Esquemas de ``/api/oauth/google/*``. Ninguna respuesta incluye tokens ni secretos."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr


class GoogleCredentialsIn(BaseModel):
    """ID y secreto del cliente OAuth «Desktop app» (solo entrada; nunca se devuelven)."""

    model_config = ConfigDict(extra="forbid")

    client_id: str = Field(min_length=10, max_length=200)
    client_secret: SecretStr = Field(min_length=10, max_length=200)

    #: F-10: código de confirmación F7-04 (también se acepta en ``X-Confirm-Code``).
    codigo: str | None = Field(default=None, max_length=16)


class GoogleCredentialsOut(BaseModel):
    configurada: bool


class GoogleStartOut(BaseModel):
    url: str
    expira_en_segundos: int


class GooglePermissions(BaseModel):
    drive_lectura: bool
    drive_archivos: bool
    calendario: bool


class GoogleStatusOut(BaseModel):
    configurada: bool
    conectada: bool
    estado: Literal["sin_configurar", "sin_conectar", "conectada", "parcial", "requiere_reconexion"]
    permisos: GooglePermissions
    calendario_solicitado: bool
    funciones_no_disponibles: list[str]
    conectada_en: str | None = None
    mensaje: str | None = None


class GoogleDisconnectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    borrar_credenciales: bool = False
    codigo: str | None = Field(default=None, max_length=16)


class GoogleDisconnectOut(BaseModel):
    desconectada: bool
    revocada_en_google: bool
    aviso: str | None = None


class CalendarToggleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    activo: bool


class CalendarStatusOut(BaseModel):
    activo: bool
