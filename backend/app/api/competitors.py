"""Competidores (``/api/competitors``): registro manual y sugerencias de la IA como texto."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Query, Request, Response
from sqlalchemy.orm import Session

from app.analytics.runtime import IaConfigDep, ProviderDep
from app.api.health import get_clock
from app.competitors.service import CompetitorService, suggest_competitor_ideas
from app.core.clock import Clock
from app.planning.runtime import AuditKeyDep, SessionRefDep
from app.schemas.competitors import CompetitorIn, CompetitorItem, CompetitorPage
from app.storage.db import get_session

router = APIRouter(prefix="/api/competitors", tags=["competencia"])


def _service(
    db: Annotated[Session, Depends(get_session)],
    clock: Annotated[Clock, Depends(get_clock)],
    audit_key: AuditKeyDep,
    session_ref: SessionRefDep,
) -> CompetitorService:
    return CompetitorService(db, clock, audit_key=audit_key, session_ref=session_ref)


ServiceDep = Annotated[CompetitorService, Depends(_service)]


@router.get("", response_model=CompetitorPage, response_model_exclude_none=True)
def list_competitors(
    service: ServiceDep,
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 50,
) -> CompetitorPage:
    return service.list_competitors(page, page_size)


@router.post("", response_model=CompetitorItem, status_code=201, response_model_exclude_none=True)
def create_competitor(body: CompetitorIn, service: ServiceDep) -> CompetitorItem:
    return service.create(body)


@router.post("/suggestions")
def suggestions(
    request: Request,
    db: Annotated[Session, Depends(get_session)],
    clock: Annotated[Clock, Depends(get_clock)],
    provider: ProviderDep,
    ia_config: IaConfigDep,
) -> dict[str, Any]:
    """Sugerencias de la IA SOLO como texto: no se guarda nada ni se visita ningún sitio."""
    return suggest_competitor_ideas(
        db, request.app.state.session_factory, clock, provider, ia_config
    )


@router.put("/{competitor_id}", response_model=CompetitorItem, response_model_exclude_none=True)
def update_competitor(
    competitor_id: Annotated[int, Path(ge=1)], body: CompetitorIn, service: ServiceDep
) -> CompetitorItem:
    return service.update(competitor_id, body)


@router.delete("/{competitor_id}", status_code=204)
def delete_competitor(competitor_id: Annotated[int, Path(ge=1)], service: ServiceDep) -> Response:
    service.delete(competitor_id)
    return Response(status_code=204)
