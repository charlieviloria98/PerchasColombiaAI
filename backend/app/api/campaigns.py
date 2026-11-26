"""``/api/campaigns``: CRUD de campañas y de sus promociones (controlador fino)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response
from sqlalchemy.orm import Session

from app.api.health import get_clock
from app.core.clock import Clock
from app.planning.runtime import AuditKeyDep, RuntimeDep, SessionRefDep
from app.schemas.campaigns import (
    CampaignCreate,
    CampaignDetail,
    CampaignPage,
    CampaignUpdate,
    PromotionIn,
    PromotionOut,
)
from app.services.campaign_service import CampaignService
from app.storage.db import get_session

router = APIRouter(prefix="/api/campaigns", tags=["campanas"])

DbDep = Annotated[Session, Depends(get_session)]
ClockDep = Annotated[Clock, Depends(get_clock)]
CampaignId = Annotated[int, Path(ge=1)]


def _service(
    db: DbDep,
    clock: ClockDep,
    runtime: RuntimeDep,
    audit_key: AuditKeyDep,
    session_ref: SessionRefDep,
) -> CampaignService:
    return CampaignService(
        db, clock, folders=runtime.folders, audit_key=audit_key, session_ref=session_ref
    )


ServiceDep = Annotated[CampaignService, Depends(_service)]


@router.get("", response_model=CampaignPage)
def list_campaigns(
    service: ServiceDep,
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    estado: Annotated[str | None, Query(max_length=20)] = None,
) -> CampaignPage:
    return service.list_page(page=page, page_size=page_size, estado=estado)


@router.post("", response_model=CampaignDetail, status_code=201)
def create_campaign(body: CampaignCreate, service: ServiceDep) -> CampaignDetail:
    return service.create(body)


@router.get("/{campaign_id}", response_model=CampaignDetail)
def get_campaign(campaign_id: CampaignId, service: ServiceDep) -> CampaignDetail:
    return service.get(campaign_id)


@router.put("/{campaign_id}", response_model=CampaignDetail)
def update_campaign(
    campaign_id: CampaignId, body: CampaignUpdate, service: ServiceDep
) -> CampaignDetail:
    return service.update(campaign_id, body)


@router.delete("/{campaign_id}", status_code=204)
def delete_campaign(campaign_id: CampaignId, service: ServiceDep) -> Response:
    service.delete(campaign_id)
    return Response(status_code=204)


@router.get("/{campaign_id}/promotions", response_model=list[PromotionOut])
def list_promotions(campaign_id: CampaignId, service: ServiceDep) -> list[PromotionOut]:
    return service.list_promotions(campaign_id)


@router.post("/{campaign_id}/promotions", response_model=PromotionOut, status_code=201)
def create_promotion(
    campaign_id: CampaignId, body: PromotionIn, service: ServiceDep
) -> PromotionOut:
    return service.add_promotion(campaign_id, body)


@router.put("/{campaign_id}/promotions/{promotion_id}", response_model=PromotionOut)
def update_promotion(
    campaign_id: CampaignId,
    promotion_id: Annotated[int, Path(ge=1)],
    body: PromotionIn,
    service: ServiceDep,
) -> PromotionOut:
    return service.update_promotion(campaign_id, promotion_id, body)


@router.delete("/{campaign_id}/promotions/{promotion_id}", status_code=204)
def delete_promotion(
    campaign_id: CampaignId, promotion_id: Annotated[int, Path(ge=1)], service: ServiceDep
) -> Response:
    service.delete_promotion(campaign_id, promotion_id)
    return Response(status_code=204)
