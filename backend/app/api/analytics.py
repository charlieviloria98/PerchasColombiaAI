"""Dashboard, estadísticas, métricas, recomendaciones y propuestas de la IA (Fase 9)."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Path, Request
from pydantic import BaseModel, ConfigDict, StrictInt
from sqlalchemy.orm import Session

from app.analytics.aggregates import (
    GROUPINGS,
    GroupBy,
    comparison,
    group,
    load_facts,
    totals,
)
from app.analytics.dashboard import MAX_STATS_DAYS, DashboardService
from app.analytics.ingest import MetricsIngestService, record_manual_metrics
from app.analytics.periods import local_today, month_period, previous_period, week_period
from app.analytics.recommendations import RecommendationService
from app.analytics.runtime import IaConfigDep, ProviderDep, RuntimeDep
from app.api.health import get_clock
from app.core.clock import Clock
from app.core.errors import ValidationAppError
from app.core.real_mode import RealModeFn
from app.planning.runtime import AuditKeyDep, SessionRefDep
from app.schemas.analytics import (
    DashboardSummary,
    ManualMetricsIn,
    ManualMetricsOut,
    ProposalItem,
    ProposalPage,
    RecommendationsResponse,
    StatsResponse,
)
from app.storage.db import get_session

router = APIRouter(prefix="/api", tags=["analitica"])

DbDep = Annotated[Session, Depends(get_session)]
ClockDep = Annotated[Clock, Depends(get_clock)]

_MANUAL_FIELDS = {
    "alcance": "reach",
    "interacciones": "interactions",
    "guardados": "saves",
    "comentarios": "comments",
    "compartidos": "shares",
    "vistas": "views",
    "clics": "clicks",
}


def _real_mode(request: Request) -> RealModeFn:
    real_mode: RealModeFn = request.app.state.automation.config.real_mode
    return real_mode


@router.get("/dashboard/summary", response_model=DashboardSummary)
def dashboard_summary(request: Request, db: DbDep, clock: ClockDep) -> DashboardSummary:
    return DashboardService(db, clock, real_mode=_real_mode(request)).summary()


@router.get("/stats", response_model=StatsResponse, response_model_exclude_none=True)
def stats(
    request: Request,
    db: DbDep,
    clock: ClockDep,
    desde: date | None = None,
    hasta: date | None = None,
) -> StatsResponse:
    last = hasta or local_today(clock)
    first = desde or last - timedelta(days=29)
    if first > last or (last - first).days >= MAX_STATS_DAYS:
        raise ValidationAppError("El rango de fechas no es válido (máximo un año).")
    return DashboardService(db, clock, real_mode=_real_mode(request)).stats(first, last)


@router.get("/analytics/metrics")
def metrics(
    db: DbDep,
    clock: ClockDep,
    por: GroupBy = "red",
    periodo: Literal["semana", "mes"] = "semana",
    anterior: bool = False,
) -> dict[str, Any]:
    """Agregados por red, categoría, franja, foto/video o campaña, con la comparación."""
    if por not in GROUPINGS:
        raise ValidationAppError("Agrupación no válida.")
    today = local_today(clock)
    current = week_period(today) if periodo == "semana" else month_period(today)
    if anterior:
        current = previous_period(current)
    before = previous_period(current)
    facts = load_facts(db, current.start, current.end)
    prev_facts = load_facts(db, before.start, before.end)
    cur_total, prev_total = totals(facts), totals(prev_facts)
    return {
        "periodo": {
            "tipo": current.kind,
            "etiqueta": current.label,
            "inicio": current.first_day.isoformat(),
            "fin": current.last_day.isoformat(),
        },
        "por": por,
        "grupos": [g.to_dict() for g in group(facts, por)],
        "totales": cur_total.to_dict(),
        "anterior": {"etiqueta": before.label, "totales": prev_total.to_dict()},
        "comparacion": comparison(cur_total, prev_total),
        "simulado": bool(facts) and all(f.simulated for f in facts),
    }


@router.post("/analytics/metrics/manual", response_model=ManualMetricsOut)
def manual_metrics(
    body: ManualMetricsIn,
    db: DbDep,
    clock: ClockDep,
    audit_key: AuditKeyDep,
    session_ref: SessionRefDep,
) -> ManualMetricsOut:
    """Registro manual del dueño para TikTok y WhatsApp (asistidos)."""
    values: dict[str, int] = {
        english: value
        for spanish, english in _MANUAL_FIELDS.items()
        if (value := getattr(body, spanish)) is not None
    }
    saved = record_manual_metrics(
        db, clock, body.publicacion_id, values, audit_key=audit_key, session_ref=session_ref
    )
    return ManualMetricsOut(guardadas=saved)


class RefreshOut(BaseModel):
    leidas: int
    no_disponibles: int
    con_error: int
    omitidas_recientes: int


@router.post("/analytics/metrics/refresh", response_model=RefreshOut)
def refresh_metrics(request: Request, runtime: RuntimeDep) -> RefreshOut:
    summary = MetricsIngestService(
        request.app.state.session_factory, request.app.state.clock, runtime.metrics_source
    ).run()
    return RefreshOut(
        leidas=summary.stored,
        no_disponibles=summary.unavailable,
        con_error=summary.failed,
        omitidas_recientes=summary.skipped_recent,
    )


def _service(
    request: Request,
    db: DbDep,
    clock: ClockDep,
    provider: ProviderDep,
    ia_config: IaConfigDep,
    audit_key: AuditKeyDep,
    session_ref: SessionRefDep,
) -> RecommendationService:
    return RecommendationService(
        db,
        request.app.state.session_factory,
        clock,
        provider,
        ia_config,
        audit_key=audit_key,
        session_ref=session_ref,
    )


ServiceDep = Annotated[RecommendationService, Depends(_service)]


@router.get("/analytics/recommendations", response_model=RecommendationsResponse)
def latest_recommendations(service: ServiceDep) -> RecommendationsResponse:
    return service.latest()


@router.post("/analytics/recommendations/generate", response_model=RecommendationsResponse)
def generate_recommendations(service: ServiceDep) -> RecommendationsResponse:
    return service.generate()


@router.get("/analytics/proposals", response_model=ProposalPage)
def list_proposals(
    service: ServiceDep,
    estado: Literal["propuesta", "aceptada", "rechazada", "invalida"] | None = None,
) -> ProposalPage:
    return service.list_proposals(estado)


@router.post("/analytics/proposals/{proposal_id}/accept", response_model=ProposalItem)
def accept_proposal(proposal_id: Annotated[int, Path(ge=1)], service: ServiceDep) -> ProposalItem:
    return service.accept(proposal_id)


@router.post("/analytics/proposals/{proposal_id}/reject", response_model=ProposalItem)
def reject_proposal(proposal_id: Annotated[int, Path(ge=1)], service: ServiceDep) -> ProposalItem:
    return service.reject(proposal_id)


class AnalyticsConfig(BaseModel):
    muestra_minima: int


class AnalyticsConfigIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    muestra_minima: StrictInt


@router.get("/analytics/config", response_model=AnalyticsConfig)
def read_config(service: ServiceDep) -> AnalyticsConfig:
    return AnalyticsConfig(muestra_minima=service.min_sample())


@router.put("/analytics/config", response_model=AnalyticsConfig)
def update_config(body: AnalyticsConfigIn, service: ServiceDep) -> AnalyticsConfig:
    return AnalyticsConfig(muestra_minima=service.set_min_sample(body.muestra_minima))
