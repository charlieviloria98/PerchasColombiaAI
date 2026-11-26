"""Esquemas de ``/api/priorities``: ``Page<{categoria, peso: 0..100}>`` y el PUT ``{items}``."""

from __future__ import annotations

from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StringConstraints, model_validator


class PriorityItem(BaseModel):
    categoria: str
    peso: int = Field(ge=0, le=100)


class PriorityPage(BaseModel):
    items: list[PriorityItem]
    total: int
    page: int = 1
    page_size: int


class PriorityIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    categoria: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
    ]
    peso: StrictInt = Field(ge=0, le=100)


class PriorityUpdate(BaseModel):
    """``PUT /api/priorities``: ``{items: [{categoria, peso}]}``."""

    model_config = ConfigDict(extra="forbid")

    items: list[PriorityIn] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def _sin_repetidas(self) -> Self:
        names = [i.categoria.lower() for i in self.items]
        if len(set(names)) != len(names):
            raise ValueError("Una categoría no puede aparecer dos veces.")
        return self
