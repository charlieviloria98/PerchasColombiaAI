"""Formas de ``/api/reports`` (Contrato API)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict


class ReportItem(BaseModel):
    id: int
    tipo: Literal["semanal", "mensual"]
    periodo: str
    creado_en: str


class ReportPage(BaseModel):
    items: list[ReportItem]
    total: int
    page: int
    page_size: int


class ReportDetail(ReportItem):
    contenido: dict[str, Any]


class GenerateReportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tipo: Literal["semanal", "mensual"]
    regenerar: bool = False
