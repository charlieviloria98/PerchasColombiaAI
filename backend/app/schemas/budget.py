"""Esquemas de ``/api/settings/budget``: ``{semanal_cop, usado_cop?}``."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, StrictInt

MAX_COP = 10_000_000_000  # 10 mil millones de pesos: tope de cordura


class BudgetResponse(BaseModel):
    semanal_cop: int
    usado_cop: int


class BudgetUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    semanal_cop: StrictInt = Field(ge=0, le=MAX_COP)
    usado_cop: StrictInt | None = Field(default=None, ge=0, le=MAX_COP)


class SpendIn(BaseModel):
    """Gasto manual de publicidad (solo un registro: la app no compra anuncios)."""

    model_config = ConfigDict(extra="forbid")

    monto_cop: StrictInt = Field(gt=0, le=MAX_COP)
    nota: str | None = Field(default=None, max_length=300)
