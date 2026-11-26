"""``GET/PUT /api/priorities``: pesos comerciales por categoría (0..100)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.health import get_clock
from app.core.clock import Clock
from app.planning.runtime import AuditKeyDep, SessionRefDep
from app.schemas.priorities import PriorityPage, PriorityUpdate
from app.services.priority_service import PriorityService
from app.storage.db import get_session

router = APIRouter(prefix="/api/priorities", tags=["prioridades"])


def _service(
    db: Annotated[Session, Depends(get_session)],
    clock: Annotated[Clock, Depends(get_clock)],
    audit_key: AuditKeyDep,
    session_ref: SessionRefDep,
) -> PriorityService:
    return PriorityService(db, clock, audit_key=audit_key, session_ref=session_ref)


ServiceDep = Annotated[PriorityService, Depends(_service)]


@router.get("", response_model=PriorityPage)
def read_priorities(service: ServiceDep) -> PriorityPage:
    return service.current()


@router.put("", response_model=PriorityPage)
def update_priorities(body: PriorityUpdate, service: ServiceDep) -> PriorityPage:
    return service.update(body)
