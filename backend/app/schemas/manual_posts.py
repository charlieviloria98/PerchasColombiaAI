"""Esquemas de ``POST /api/posts/manual`` (cuerpo exacto del Contrato API)."""

from __future__ import annotations

from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.schemas.automation import PostItem
from app.schemas.campaigns import NetworkName

SCHEDULE_PATTERN = r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:00[+-]\d{2}:\d{2}$"
MAX_TEXT = 2500


class ManualPostCreate(BaseModel):
    """``{drive_file_id, texto, redes: [...], programada_para: 'YYYY-MM-DDTHH:mm:00-05:00'}``."""

    model_config = ConfigDict(extra="forbid")

    drive_file_id: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    texto: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_TEXT)
    ]
    redes: list[NetworkName] = Field(min_length=1, max_length=4)
    programada_para: Annotated[str, StringConstraints(pattern=SCHEDULE_PATTERN)]

    @model_validator(mode="after")
    def _sin_repetidas(self) -> Self:
        if len(set(self.redes)) != len(self.redes):
            raise ValueError("Las redes no pueden repetirse.")
        return self


class ManualPostResponse(BaseModel):
    """Un ``Post`` por red (programado u omitido con su motivo) y la marca de simulador."""

    items: list[PostItem]
    simulado: bool
