"""``POST /api/posts/manual``: publicación manual validada, adaptada y encolada."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.ai.validators import CopyValidator
from app.api.health import get_clock
from app.automation.engine import AutomationEngine
from app.core.clock import Clock
from app.planning.runtime import AuditKeyDep, RuntimeDep, SessionRefDep
from app.schemas.manual_posts import ManualPostCreate, ManualPostResponse
from app.services.manual_post_service import ManualPostService
from app.storage.db import get_session

router = APIRouter(prefix="/api/posts", tags=["publicacion-manual"])


@router.post("/manual", response_model=ManualPostResponse, status_code=201)
def create_manual_post(
    body: ManualPostCreate,
    request: Request,
    db: Annotated[Session, Depends(get_session)],
    clock: Annotated[Clock, Depends(get_clock)],
    runtime: RuntimeDep,
    audit_key: AuditKeyDep,
    session_ref: SessionRefDep,
) -> ManualPostResponse:
    engine: AutomationEngine = request.app.state.automation
    service = ManualPostService(
        db,
        clock,
        validator=CopyValidator(clock),
        adapter=runtime.adapter,
        enqueuer=engine.queue,
        limits=engine.config.limits,
        real_mode=engine.config.real_mode,
        media_source=runtime.media_source,
        facts_provider=runtime.facts_provider,
        audit_key=audit_key,
        session_ref=session_ref,
    )
    return service.create(body)
