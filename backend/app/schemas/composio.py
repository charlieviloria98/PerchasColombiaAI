"""Esquemas de ``/api/composio/*``. Ninguna respuesta incluye la clave de API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr

Red = Literal["FACEBOOK", "INSTAGRAM"]


class CredentialsIn(BaseModel):
    """La clave se acepta solo aquí y va directa al Administrador de credenciales."""

    model_config = ConfigDict(extra="forbid")

    api_key: SecretStr = Field(min_length=8, max_length=300)

    #: F-10: código de confirmación F7-04 (también se acepta en ``X-Confirm-Code``).
    codigo: str | None = Field(default=None, max_length=16)


class CredentialsOut(BaseModel):
    configurada: bool


class TargetOut(BaseModel):
    """Página de Facebook o cuenta de Instagram elegible dentro de una cuenta de Composio."""

    id: str
    nombre: str


class ConnectedAccountOut(BaseModel):
    id: str
    red: Red
    estado: str
    activa: bool
    etiqueta: str = ""
    destinos: list[TargetOut] = []


class AccountsOut(BaseModel):
    cuentas: list[ConnectedAccountOut]


class AccountChoiceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    connected_account_id: str = Field(pattern=r"^[A-Za-z0-9_\-]{3,100}$")
    #: ``page_id`` (Facebook) o ``ig_user_id`` (Instagram): solo dígitos.
    target_id: str = Field(pattern=r"^[0-9]{3,30}$")
    etiqueta: str = Field(default="", max_length=100)


class AccountsPutIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    facebook: AccountChoiceIn | None = None
    instagram: AccountChoiceIn | None = None

    #: F-10: código de confirmación F7-04 (también se acepta en ``X-Confirm-Code``).
    codigo: str | None = Field(default=None, max_length=16)


class NetworkStatusOut(BaseModel):
    red: Red
    elegida: bool
    cuenta_id: str | None = None
    destino_id: str | None = None
    estado: str  # ACTIVE | otro estado de Composio | NO_ENCONTRADA | SIN_VERIFICAR | SIN_ELEGIR
    pausada_por_cuenta: str | None = None


class StatusOut(BaseModel):
    configurada: bool
    alcanzable: bool | None = None
    version_herramientas: str
    redes: list[NetworkStatusOut]


class DisconnectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    codigo: str | None = Field(default=None, max_length=16)


class DisconnectOut(BaseModel):
    desconectada: bool
    nota: str
