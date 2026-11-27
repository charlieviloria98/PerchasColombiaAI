"""Formas de ``/api/competitors`` (Contrato API: ``{id, nombre, enlace?, nota?}`` + extras)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Network = Literal["facebook", "instagram", "tiktok", "whatsapp"]
Origin = Literal["manual", "sugerido_ia"]


class CompetitorIn(BaseModel):
    """Alta o cambio manual. Solo texto: la app NUNCA abre el enlace (F9-05)."""

    model_config = ConfigDict(extra="forbid")

    nombre: str = Field(min_length=1, max_length=200)
    enlace: str | None = Field(default=None, max_length=500)
    nota: str | None = Field(default=None, max_length=2000)
    red: Network | None = None
    origen: Origin = "manual"


class CompetitorItem(BaseModel):
    id: int
    nombre: str
    enlace: str | None = None
    nota: str | None = None
    red: Network | None = None
    origen: Origin = "manual"


class CompetitorPage(BaseModel):
    items: list[CompetitorItem]
    total: int
    page: int
    page_size: int
