"""Formas de ``/api/backups`` (Contrato API) y de sus acciones."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

PASSPHRASE_MAX = 300


class BackupItem(BaseModel):
    id: int
    creado_en: str
    tamano_bytes: int
    valido: bool | None = None


class BackupPage(BaseModel):
    items: list[BackupItem]
    total: int
    page: int
    page_size: int


class BackupCreateIn(BaseModel):
    """``destino`` vacío = carpeta de respaldos de la app. La frase de paso no se guarda."""

    model_config = ConfigDict(extra="forbid")

    frase_de_paso: str = Field(min_length=1, max_length=PASSPHRASE_MAX)
    destino: str | None = Field(default=None, max_length=500)
    #: Código F7-04: obligatorio si ``destino`` no es la carpeta de respaldos de la app.
    codigo: str | None = Field(default=None, max_length=16)


class BackupValidateIn(BaseModel):
    """Sin frase de paso solo se comprueba la huella del archivo; con ella, todo el contenido."""

    model_config = ConfigDict(extra="forbid")

    frase_de_paso: str | None = Field(default=None, min_length=1, max_length=PASSPHRASE_MAX)


class BackupValidation(BaseModel):
    id: int
    valido: bool
    verificacion: Literal["huella", "completa"]
    problemas: list[str]
    avisos: list[str]


class RestoreIn(BaseModel):
    """``confirmacion`` debe ser exactamente ``RESTAURAR`` (el backend lo vuelve a exigir)."""

    model_config = ConfigDict(extra="forbid")

    confirmacion: str = Field(max_length=40)
    frase_de_paso: str = Field(min_length=1, max_length=PASSPHRASE_MAX)
    codigo: str | None = Field(default=None, max_length=16)


class RestoreOut(BaseModel):
    restaurado: bool
    automatizacion: Literal["pausada"]
    respaldo_previo_id: int | None
    trabajos_omitidos: int
    avisos: list[str]
