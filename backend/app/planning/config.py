"""Configuración del planificador (clave ``planificador`` de la tabla ``settings``).

No está en ``SETTINGS_REGISTRY``: el panel no la escribe directamente. Un valor inválido o
ausente vuelve a los valores por defecto seguros.
"""

from __future__ import annotations

from typing import Final, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.orm import Session

from app.models.config_models import Setting
from app.models.enums import Platform

KEY: Final[str] = "planificador"

PlatformName = Literal["facebook", "instagram", "tiktok", "whatsapp"]
ALL_PLATFORM_NAMES: Final[tuple[PlatformName, ...]] = (
    "instagram",
    "facebook",
    "tiktok",
    "whatsapp",
)

#: Orden fijo de las redes (la salida del planificador no depende del orden de la BD).
PLATFORM_ORDER: Final[tuple[Platform, ...]] = (
    Platform.INSTAGRAM,
    Platform.FACEBOOK,
    Platform.TIKTOK,
    Platform.WHATSAPP,
)


class PlannerConfig(BaseModel):
    """Parámetros del planificador. Los límites duros del motor NO se configuran aquí."""

    model_config = ConfigDict(extra="forbid")

    anti_repeticion_dias: int = Field(default=14, ge=0, le=365)
    ventana_historial: int = Field(default=20, ge=1, le=200)
    impulso_temporada: float = Field(default=1.5, ge=1.0, le=5.0)
    max_campana_semana: int = Field(default=7, ge=1, le=14)
    max_sustituciones: int = Field(default=2, ge=0, le=5)
    plataformas: list[PlatformName] = Field(
        default_factory=lambda: list(ALL_PLATFORM_NAMES), min_length=1
    )

    def enabled_platforms(self) -> tuple[Platform, ...]:
        wanted = {Platform(name.upper()) for name in self.plataformas}
        return tuple(p for p in PLATFORM_ORDER if p in wanted)


def load_planner_config(session: Session) -> PlannerConfig:
    row = session.get(Setting, KEY)
    if row is None or row.value is None:
        return PlannerConfig()
    try:
        return PlannerConfig.model_validate(row.value)
    except ValidationError:
        return PlannerConfig()
