"""Esquemas de GET/PUT ``/api/settings/ai``.

Contrato API: ``{proveedor, modelo, limite_mensual_cop}``.

La configuración interna (``ia``) guarda el tope mensual en USD; el contrato del panel lo expone
en pesos colombianos con una tasa fija y documentada (``COP_PER_USD``): el tope es una
salvaguarda de gasto, no una contabilidad cambiaria.
"""

from __future__ import annotations

from typing import Final, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt

COP_PER_USD: Final[int] = 4_000
MAX_LIMIT_USD: Final[int] = 10_000  # igual que IaConfig.tope_mensual_usd (le=10_000)

AiModel = Literal["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"]


class AiSettingsResponse(BaseModel):
    proveedor: Literal["claude"]
    modelo: AiModel
    limite_mensual_cop: int


class AiSettingsUpdate(BaseModel):
    """Los campos ausentes conservan su valor actual."""

    model_config = ConfigDict(extra="forbid")

    proveedor: Literal["claude"] | None = None
    modelo: AiModel | None = None
    limite_mensual_cop: StrictInt | None = Field(default=None, ge=0, le=MAX_LIMIT_USD * COP_PER_USD)
