"""Informes semanales y mensuales (``/api/reports``) y exportación CSV."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query, Response
from sqlalchemy.orm import Session

from app.api.health import get_clock
from app.core.clock import Clock
from app.planning.runtime import AuditKeyDep
from app.reports.service import ReportService
from app.schemas.reports import GenerateReportIn, ReportDetail, ReportItem, ReportPage
from app.storage.db import get_session

router = APIRouter(prefix="/api/reports", tags=["informes"])


def _service(
    db: Annotated[Session, Depends(get_session)],
    clock: Annotated[Clock, Depends(get_clock)],
    audit_key: AuditKeyDep,
) -> ReportService:
    return ReportService(db, clock, audit_key=audit_key)


ServiceDep = Annotated[ReportService, Depends(_service)]


@router.get("", response_model=ReportPage)
def list_reports(
    service: ServiceDep,
    tipo: Literal["semanal", "mensual"] | None = None,
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ReportPage:
    return service.list_reports(tipo, page, page_size)


@router.post("/generate", response_model=ReportItem)
def generate_report(body: GenerateReportIn, service: ServiceDep) -> ReportItem:
    """Genera ahora el informe del último periodo terminado (el job lo hace solo)."""
    return service.generate(body.tipo, replace=body.regenerar)


@router.get("/{report_id}", response_model=ReportDetail)
def read_report(report_id: Annotated[int, Path(ge=1)], service: ServiceDep) -> ReportDetail:
    return service.get(report_id)


@router.get("/{report_id}/export.csv")
def export_report(report_id: Annotated[int, Path(ge=1)], service: ServiceDep) -> Response:
    filename, content = service.export_csv(report_id)
    return Response(
        content=content.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )
