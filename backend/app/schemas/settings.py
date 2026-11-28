"""Esquemas de la configuración por capas (valores JSON validados con Pydantic).

Los valores por defecto son SEGUROS: modo simulador, límites duros de F2-02 y topes de costo.
Ninguna clave guarda secretos (los secretos viven en el Administrador de credenciales).
"""

from __future__ import annotations

import re
from typing import Annotated, Any, Final, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    TypeAdapter,
    field_validator,
)

_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_MODEL_NAME = re.compile(r"^[a-z0-9][a-z0-9.\-]{2,63}$")

Effort = Literal["low", "medium", "high"]


class Limites(BaseModel):
    """Límites duros de publicación (F2-02): la configuración solo puede bajarlos."""

    model_config = ConfigDict(extra="forbid")

    max_contenidos_dia: StrictInt = Field(default=8, ge=0, le=8)
    max_por_red_dia: StrictInt = Field(default=8, ge=0, le=8)
    max_atrasados_al_arrancar: StrictInt = Field(default=1, ge=0, le=1)


class Horarios(BaseModel):
    """Horas de publicación (hora local de ``zona_horaria``)."""

    model_config = ConfigDict(extra="forbid")

    horas: list[str] = Field(default_factory=lambda: ["08:30", "17:30"], min_length=1, max_length=4)
    zona_horaria: str = "America/Bogota"

    @field_validator("horas")
    @classmethod
    def _validar_horas(cls, horas: list[str]) -> list[str]:
        for hora in horas:
            if not _HHMM.match(hora):
                raise ValueError("Cada hora debe tener el formato HH:MM (24 h)")
        if len(set(horas)) != len(horas):
            raise ValueError("Las horas no pueden repetirse")
        return sorted(horas)

    @field_validator("zona_horaria")
    @classmethod
    def _validar_zona(cls, zona: str) -> str:
        try:
            ZoneInfo(zona)
        except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
            raise ValueError("Zona horaria desconocida") from exc
        return zona


class IaConfig(BaseModel):
    """Proveedor de IA, nivel de esfuerzo por tarea y tope de gasto mensual."""

    model_config = ConfigDict(extra="forbid")

    proveedor: Literal["claude"] = "claude"
    modelo: str = "claude-opus-5-5"
    effort_copy: Effort = "low"
    effort_analisis: Effort = "medium"
    tope_mensual_usd: float = Field(default=10.0, ge=0, le=10_000)

    @field_validator("modelo")
    @classmethod
    def _validar_modelo(cls, modelo: str) -> str:
        if not _MODEL_NAME.match(modelo):
            raise ValueError("Nombre de modelo no válido")
        return modelo


PresupuestoCop = Annotated[StrictInt, Field(ge=0, le=1_000_000_000)]

# clave -> (validador, valor por defecto ya validado, descripción)
SETTINGS_REGISTRY: Final[dict[str, tuple[TypeAdapter[Any], Any, str]]] = {
    "modo_real": (
        TypeAdapter(StrictBool),
        False,
        "false = modo simulador: nunca se publica en redes reales",
    ),
    "limites": (
        TypeAdapter(Limites),
        Limites().model_dump(mode="json"),
        "Límites de publicación (no pueden superar los límites duros)",
    ),
    "horarios": (
        TypeAdapter(Horarios),
        Horarios().model_dump(mode="json"),
        "Horas de publicación y zona horaria",
    ),
    "ia": (
        TypeAdapter(IaConfig),
        IaConfig().model_dump(mode="json"),
        "Proveedor, modelo, esfuerzo y tope mensual de la IA",
    ),
    "aprobacion_por_publicacion": (
        TypeAdapter(StrictBool),
        True,
        "true = cada publicación exige su aprobación (ADR-021); solo se desactiva con código",
    ),
    "presupuesto_publicidad_semanal_cop": (
        TypeAdapter(PresupuestoCop),
        0,
        "Tope semanal de publicidad en COP (solo registro, ADR-004)",
    ),
}

# Claves cuyo cambio requerirá confirmación fuera del navegador (F7-04, Fase 7).
CRITICAL_KEYS: Final[frozenset[str]] = frozenset(
    {"modo_real", "limites", "horarios", "aprobacion_por_publicacion"}
)


class SettingsResponse(BaseModel):
    """``settings`` (interno) más las formas planas del Contrato API (``GET /api/settings``)."""

    settings: dict[str, Any]
    modo_real: bool | None = None
    zona_horaria: str | None = None
    version: str | None = None
    ultimo_respaldo: str | None = None


class SettingUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    valor: Any
    #: Código de F7-04 (límites y horarios, cuando el servicio de códigos está instalado).
    codigo: str | None = Field(default=None, max_length=16)


class SettingResponse(BaseModel):
    clave: str
    valor: Any
