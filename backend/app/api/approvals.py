"""``/api/approvals``: aprobación del dueño para cada publicación (ADR-021).

Todas las rutas exigen sesión; las mutaciones, además, Origin y CSRF (lo aplica el
``SecurityMiddleware`` a todo ``/api``). Las rutas fijas van ANTES de ``/{id}``.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.health import get_clock
from app.approvals.runtime import AuditKeyDep, RuntimeDep, SessionRefDep
from app.automation.engine import AutomationEngine
from app.core.clock import Clock
from app.schemas.approvals import (
    ApprovalConfig,
    ApprovalCount,
    ApprovalItem,
    ApprovalPage,
    ApproveBody,
    ApproveResponse,
    BatchBody,
    BatchResponse,
    DisableBody,
    MusicBody,
    MusicResponse,
    RejectBody,
    RejectResponse,
    TextBody,
    TextResponse,
)
from app.services.approval_music_service import ApprovalMusicService, MusicChoice
from app.services.approval_service import ApprovalService
from app.storage.db import get_session

router = APIRouter(prefix="/api/approvals", tags=["aprobaciones"])


def get_service(
    request: Request,
    db: Annotated[Session, Depends(get_session)],
    clock: Annotated[Clock, Depends(get_clock)],
    runtime: RuntimeDep,
    audit_key: AuditKeyDep,
    session_ref: SessionRefDep,
) -> ApprovalService:
    engine: AutomationEngine = request.app.state.automation
    planning = getattr(request.app.state, "planning", None)
    return ApprovalService(
        db,
        manager=engine.approvals,
        clock=clock,
        runtime=runtime,
        planning_facts=planning.facts_provider if planning is not None else None,
        real_mode=engine.config.real_mode,
        audit_key=audit_key,
        session_ref=session_ref,
    )


ServiceDep = Annotated[ApprovalService, Depends(get_service)]


@router.get("", response_model=ApprovalPage)
def list_pending(
    service: ServiceDep,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 50,
) -> ApprovalPage:
    return service.list_pending(page, page_size)


@router.get("/count", response_model=ApprovalCount)
def count_pending(service: ServiceDep) -> ApprovalCount:
    return ApprovalCount(pendientes=service.count())


@router.get("/config", response_model=ApprovalConfig)
def read_config(service: ServiceDep) -> ApprovalConfig:
    return service.config()


@router.post("/activar", response_model=ApprovalConfig)
def enable(service: ServiceDep) -> ApprovalConfig:
    return service.enable()


@router.post("/desactivar", response_model=ApprovalConfig)
def disable(body: DisableBody, service: ServiceDep) -> ApprovalConfig:
    return service.disable(body.codigo)


@router.post("/approve-batch", response_model=BatchResponse)
def approve_batch(body: BatchBody, service: ServiceDep) -> BatchResponse:
    return service.approve_batch(list(body.items))


@router.get("/{approval_id}", response_model=ApprovalItem)
def read_one(approval_id: str, service: ServiceDep) -> ApprovalItem:
    return service.get(approval_id)


@router.get("/{approval_id}/archivo")
def preview_file(approval_id: str, service: ServiceDep) -> FileResponse:
    path, media_type = service.adapted_file(approval_id)
    return FileResponse(path, media_type=media_type, headers={"Cache-Control": "no-store"})


@router.post("/{approval_id}/approve", response_model=ApproveResponse)
def approve(approval_id: str, body: ApproveBody, service: ServiceDep) -> ApproveResponse:
    return service.approve(approval_id, body.huella)


@router.post("/{approval_id}/reject", response_model=RejectResponse)
def reject(approval_id: str, body: RejectBody, service: ServiceDep) -> RejectResponse:
    return service.reject(approval_id, body.motivo)


@router.put("/{approval_id}/text", response_model=TextResponse)
def edit_text(approval_id: str, body: TextBody, service: ServiceDep) -> TextResponse:
    return service.edit_text(approval_id, body.texto)


@router.put("/{approval_id}/musica", response_model=MusicResponse)
def set_music(
    approval_id: str,
    body: MusicBody,
    request: Request,
    service: ServiceDep,
    db: Annotated[Session, Depends(get_session)],
    runtime: RuntimeDep,
    session_ref: SessionRefDep,
) -> MusicResponse:
    """Pone, cambia o quita la canción de fondo del video de esa red (nunca aprueba)."""
    engine: AutomationEngine = request.app.state.automation
    message = ApprovalMusicService(
        db,
        manager=engine.approvals,
        runtime=runtime,
        session_ref=session_ref,
    ).apply(
        approval_id,
        MusicChoice(
            cancion_id=body.cancion_id, volumen=body.volumen, conservar_audio=body.conservar_audio
        ),
    )
    return MusicResponse(item=service.get(approval_id), mensaje=message)
