"""Endpoints de la Fase 2: motor, estado del sistema, errores, horarios y publicaciones."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request, Response
from sqlalchemy.orm import Session

from app.automation.db import write_session
from app.automation.engine import AutomationEngine
from app.confirmation.guard import require_code
from app.core.errors import ValidationAppError
from app.core.session import SessionStore
from app.models.audit import ErrorLog
from app.schemas.automation import (
    AutomationStatus,
    ErrorPage,
    PauseRequest,
    PostPage,
    ScheduleResponse,
    ScheduleUpdate,
    SystemStatus,
)
from app.services.automation_service import AutomationService
from app.services.errors_service import ErrorsService
from app.services.posts_service import PostsService
from app.services.settings_service import SettingsService
from app.storage.db import get_session

router = APIRouter(prefix="/api", tags=["automatizacion"])

MIN_SEPARATION_MINUTES = 60


def get_engine(request: Request) -> AutomationEngine:
    engine: AutomationEngine = request.app.state.automation
    return engine


def _session_ref(request: Request) -> str | None:
    session_id: str | None = getattr(request.state, "session_id", None)
    return SessionStore.public_id(session_id) if session_id else None


def get_automation_service(
    request: Request, engine: Annotated[AutomationEngine, Depends(get_engine)]
) -> AutomationService:
    state = request.app.state
    return AutomationService(
        engine,
        chain_ok=lambda: bool(
            getattr(state, "audit_chain_ok", False) and getattr(state, "job_events_chain_ok", False)
        ),
        external_pause=lambda: bool(getattr(state, "automation_paused", True)),
    )


ServiceDep = Annotated[AutomationService, Depends(get_automation_service)]
DbDep = Annotated[Session, Depends(get_session)]
EngineDep = Annotated[AutomationEngine, Depends(get_engine)]


# ------------------------------------------------------------------ automatización
@router.get("/automation", response_model=AutomationStatus, response_model_exclude_none=True)
def automation_status(service: ServiceDep) -> AutomationStatus:
    return service.status()


@router.post("/automation/pause", response_model=AutomationStatus, response_model_exclude_none=True)
def automation_pause(body: PauseRequest, request: Request, service: ServiceDep) -> AutomationStatus:
    service.pause(
        confirmed=body.confirmacion, platform=body.plataforma, session_ref=_session_ref(request)
    )
    return service.status()


@router.post(
    "/automation/resume", response_model=AutomationStatus, response_model_exclude_none=True
)
def automation_resume(
    body: PauseRequest, request: Request, service: ServiceDep
) -> AutomationStatus:
    require_code(request, "reanudar_automatizacion", body.codigo)  # F7-04 / P-05
    service.resume(
        confirmed=body.confirmacion, platform=body.plataforma, session_ref=_session_ref(request)
    )
    return service.status()


@router.get("/system/status", response_model=SystemStatus, response_model_exclude_none=True)
def system_status(service: ServiceDep) -> SystemStatus:
    return service.system_status()


# ------------------------------------------------------------------ errores
@router.get("/errors", response_model=ErrorPage)
def list_errors(
    db: DbDep,
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ErrorPage:
    return ErrorsService(db).list(page=page, page_size=page_size)


@router.post("/errors/{error_id}/retry", status_code=204)
def retry_error(
    error_id: Annotated[int, Path(ge=1)],
    request: Request,
    db: DbDep,
    service: ServiceDep,
    engine: EngineDep,
) -> Response:
    row = ErrorsService(db).get_row(error_id)
    ctx = row.context if isinstance(row.context, dict) else {}
    job_id = ctx.get("job_id")
    if not ctx.get("reintentable") or not isinstance(job_id, str):
        from app.core.errors import ConflictError

        raise ConflictError("Este error no se puede reintentar.")
    ref = _session_ref(request)
    service.retry_job(job_id, session_ref=ref)
    _mark_reviewed(engine, error_id)
    service.audit(action="errors.retry", entity_id=str(error_id), session_ref=ref)
    return Response(status_code=204)


@router.post("/errors/{error_id}/reviewed", status_code=204)
def mark_error_reviewed(
    error_id: Annotated[int, Path(ge=1)],
    request: Request,
    db: DbDep,
    service: ServiceDep,
    engine: EngineDep,
) -> Response:
    ErrorsService(db).get_row(error_id)
    _mark_reviewed(engine, error_id)
    service.audit(
        action="errors.reviewed", entity_id=str(error_id), session_ref=_session_ref(request)
    )
    return Response(status_code=204)


def _mark_reviewed(engine: AutomationEngine, error_id: int) -> None:
    with write_session(engine.factory) as session:
        row = session.get(ErrorLog, error_id)
        if row is not None:
            row.resolved = True


# ------------------------------------------------------------------ horarios
def _minutes(hhmm: str) -> int:
    return int(hhmm[:2]) * 60 + int(hhmm[3:])


def _schedule_response(engine: AutomationEngine) -> ScheduleResponse:
    config = engine.config.schedule()
    return ScheduleResponse(
        manana=config.horas[0], tarde=config.horas[-1], zona_horaria=config.zona_horaria
    )


@router.get("/schedule", response_model=ScheduleResponse)
def read_schedule(engine: EngineDep) -> ScheduleResponse:
    return _schedule_response(engine)


@router.put("/schedule", response_model=ScheduleResponse)
def update_schedule(body: ScheduleUpdate, request: Request, engine: EngineDep) -> ScheduleResponse:
    if _minutes(body.manana) >= _minutes(body.tarde):
        raise ValidationAppError("La hora de la mañana debe ser anterior a la de la tarde.")
    if _minutes(body.tarde) - _minutes(body.manana) < MIN_SEPARATION_MINUTES:
        raise ValidationAppError("Entre la mañana y la tarde debe haber al menos 60 minutos.")
    require_code(request, "cambiar_horarios", body.codigo)  # F7-04
    zone = engine.config.schedule().zona_horaria
    with write_session(engine.factory) as session:
        SettingsService(session, engine.clock, engine._audit_key()).set(
            "horarios",
            {"horas": [body.manana, body.tarde], "zona_horaria": zone},
            actor="panel",
            session_ref=_session_ref(request),
        )
    engine.reload_schedule()
    return _schedule_response(engine)


# ------------------------------------------------------------------ publicaciones
@router.get("/posts", response_model=PostPage, response_model_exclude_none=True)
def list_posts(
    db: DbDep,
    engine: EngineDep,
    q: Annotated[str | None, Query(max_length=100)] = None,
    red: Annotated[str | None, Query(max_length=20)] = None,
    estado: Annotated[str | None, Query(max_length=20)] = None,
    orden: Annotated[str, Query(max_length=30)] = "fecha:desc",
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> PostPage:
    return PostsService(db, real_mode=engine.config.real_mode).list(
        q=q, red=red, estado=estado, orden=orden, page=page, page_size=page_size
    )
