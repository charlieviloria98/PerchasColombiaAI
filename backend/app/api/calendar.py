"""``GET /api/calendar?desde&hasta``: publicaciones y fechas comerciales del rango."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.api.health import get_clock
from app.automation.engine import AutomationEngine
from app.core.clock import Clock
from app.core.config import TIMEZONE
from app.planning.runtime import AuditKeyDep
from app.schemas.calendar import (
    CalendarResponse,
    CommercialDateItem,
    ProposalItem,
    ProposalPage,
)
from app.services.commercial_calendar_service import PROPOSAL_NOTE, CommercialCalendarService
from app.storage.db import get_session

router = APIRouter(prefix="/api/calendar", tags=["calendario"])

DbDep = Annotated[Session, Depends(get_session)]
ClockDep = Annotated[Clock, Depends(get_clock)]


def _service(db: DbDep, clock: ClockDep, audit_key: AuditKeyDep) -> CommercialCalendarService:
    return CommercialCalendarService(db, clock, audit_key)


ServiceDep = Annotated[CommercialCalendarService, Depends(_service)]


def _today(clock: Clock) -> date:
    return clock.now().astimezone(ZoneInfo(TIMEZONE)).date()


@router.get("", response_model=CalendarResponse)
def read_calendar(
    request: Request,
    service: ServiceDep,
    clock: ClockDep,
    desde: Annotated[date | None, Query()] = None,
    hasta: Annotated[date | None, Query()] = None,
) -> CalendarResponse:
    start = desde or _today(clock).replace(day=1)
    end = hasta or (start + timedelta(days=41))
    engine: AutomationEngine = request.app.state.automation
    items, dates = service.view(start, end, real_mode=engine.config.real_mode())
    return CalendarResponse(
        items=items,
        fechas_comerciales=[
            CommercialDateItem(fecha=row.day.isoformat(), nombre=row.name) for row in dates
        ],
    )


@router.get("/propuestas", response_model=ProposalPage)
def read_proposals(
    service: ServiceDep,
    clock: ClockDep,
    desde: Annotated[date | None, Query()] = None,
    hasta: Annotated[date | None, Query()] = None,
) -> ProposalPage:
    """Borradores de campaña sugeridos. NUNCA crean descuentos ni ofertas."""
    start = desde or _today(clock)
    end = hasta or (start + timedelta(days=120))
    proposals = service.proposals(start, end)
    items = [
        ProposalItem(
            clave=p.key,
            nombre=p.name,
            fecha=p.day.isoformat(),
            publicar_desde=p.publish_from.isoformat(),
            anticipacion_dias=p.lead_days,
            categorias_sugeridas=list(p.categories),
            verificada=p.verified,
            nota=PROPOSAL_NOTE,
        )
        for p in proposals
    ]
    return ProposalPage(items=items, total=len(items))
