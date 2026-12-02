"""``/api/fuentes/*``: fuentes autorizadas (ADR-025). Sesión, Origin y CSRF los exige el middleware.

El alta y subir el presupuesto piden el código F7-04. Ninguna respuesta incluye URL de CDN, texto
de origen ni miniaturas remotas (la CSP es ``img-src 'self'``).
"""

from __future__ import annotations

from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.confirmation.guard import require_code
from app.core.clock import to_local
from app.core.errors import ConflictError, NotFoundError
from app.core.session import SessionStore
from app.fuentes import constants as k
from app.fuentes.handles import display_account
from app.fuentes.provider import OK
from app.fuentes.repository import FuentesRepository, load_config
from app.fuentes.runner import next_daily_run
from app.fuentes.runtime import FuentesRuntime, get_fuentes_runtime
from app.fuentes.service import (
    PreconditionError,
    RegisterRequest,
    TooManyReadsError,
)
from app.models.fuentes import FuenteAutorizada
from app.schemas.fuentes import (
    ConexionOut,
    ConfigIn,
    ContadoresOut,
    FuenteIn,
    FuenteOut,
    FuentePatch,
    FuentesOut,
    LeerAhoraOut,
    PresupuestoOut,
    PublicacionesOut,
    PublicacionOut,
)

router = APIRouter(prefix="/api/fuentes", tags=["fuentes"])
RuntimeDep = Annotated[FuentesRuntime, Depends(get_fuentes_runtime)]
PAGE_SIZE = 20


def _session_ref(request: Request) -> str | None:
    session_id: str | None = getattr(request.state, "session_id", None)
    return SessionStore.public_id(session_id) if session_id else None


def _view(row: FuenteAutorizada, counters: dict[str, int]) -> FuenteOut:
    return FuenteOut(
        id=row.id,
        red=row.red.lower(),  # type: ignore[arg-type]
        cuenta=display_account(row.red, row.identificador),
        etiqueta=row.etiqueta,
        estado=row.estado,
        motivo_pausa=row.motivo_pausa,
        permiso_otorgado_por=row.permiso_otorgado_por,
        permiso_confirmado_en=row.permiso_confirmado_en,
        categoria=row.categoria,
        redes_destino=[n.lower() for n in row.redes_destino],  # type: ignore[misc]
        ultima_lectura_en=row.ultima_lectura_en,
        ultimo_error=row.ultimo_error_codigo,
        contadores=ContadoresOut(**counters),
    )


def _one(runtime: FuentesRuntime, fuente_id: int) -> FuenteOut:
    with runtime.app.state.session_factory() as session:
        repo = FuentesRepository(session)
        row = repo.get(fuente_id)
        if row is None or row.estado == k.SOURCE_DELETED:
            raise NotFoundError("La fuente no existe.")
        return _view(row, repo.counters(row.id))


def _budget(runtime: FuentesRuntime) -> PresupuestoOut:
    status = runtime.budget.status()
    return PresupuestoOut(
        mes=status.mes,
        gastado_usd=status.gastado_usd,
        limite_usd=status.limite_usd,
        pausado=status.pausado,
    )


# ------------------------------------------------------------------------------ lectura
@router.get("", response_model=FuentesOut)
def list_sources(runtime: RuntimeDep) -> FuentesOut:
    with runtime.app.state.session_factory() as session:
        repo = FuentesRepository(session)
        items = [_view(row, repo.counters(row.id)) for row in repo.list_visible()]
        config = load_config(session)
    state = runtime.status.get()
    hour, minute = (int(p) for p in config.hora_lectura.split(":"))
    return FuentesOut(
        items=items,
        conexion=ConexionOut(estado=state.estado, mensaje=state.mensaje),
        presupuesto=_budget(runtime),
        proxima_lectura=next_daily_run(runtime.app.state.clock.now(), hour, minute),
        lectura_en_curso=runtime.runner.running,
    )


@router.get("/conexion", response_model=ConexionOut)
def connection(runtime: RuntimeDep) -> ConexionOut:
    """Una consulta real como máximo cada 30 s (lecturas gratuitas de Composio)."""
    state = runtime.status.get(force=True)
    return ConexionOut(estado=state.estado, mensaje=state.mensaje)


@router.put("/config", response_model=PresupuestoOut)
def put_config(body: ConfigIn, request: Request, runtime: RuntimeDep) -> PresupuestoOut:
    current = runtime.service.get_config().presupuesto_mensual_usd
    if body.presupuesto_mensual_usd > current:  # solo subir exige código (F7-04)
        require_code(request, k.ACTION_RAISE_BUDGET, body.codigo)
    runtime.service.set_budget(body.presupuesto_mensual_usd, session_ref=_session_ref(request))
    return _budget(runtime)


# ------------------------------------------------------------------------------ altas y cambios
@router.post("", response_model=FuenteOut, status_code=201)
def register_source(body: FuenteIn, request: Request, runtime: RuntimeDep) -> FuenteOut:
    data = RegisterRequest(
        red=body.red,
        cuenta=body.cuenta,
        permiso_otorgado_por=body.permiso_otorgado_por,
        categoria=body.categoria,
        redes_destino=body.redes_destino,
        importar_desde_dias=body.importar_desde_dias,
        etiqueta=body.etiqueta,
        declaracion_version=body.declaracion_version,
    )
    runtime.service.precheck(data)  # 422/409 antes de gastar el código
    require_code(request, k.ACTION_REGISTER, body.codigo)
    fuente_id = runtime.service.register(data, session_ref=_session_ref(request))
    return _one(runtime, fuente_id)


@router.patch("/{fuente_id}", response_model=FuenteOut)
def patch_source(
    fuente_id: int, body: FuentePatch, request: Request, runtime: RuntimeDep
) -> FuenteOut:
    runtime.service.update(
        fuente_id,
        estado=body.estado,
        categoria=body.categoria,
        redes_destino=body.redes_destino,
        session_ref=_session_ref(request),
    )
    return _one(runtime, fuente_id)


@router.delete("/{fuente_id}")
def delete_source(
    fuente_id: int,
    request: Request,
    runtime: RuntimeDep,
    retirar_pendientes: Annotated[bool, Query()] = True,
) -> dict[str, int | bool]:
    rejected = runtime.service.remove(
        fuente_id, retirar_pendientes=retirar_pendientes, session_ref=_session_ref(request)
    )
    return {"ok": True, "pendientes_rechazadas": rejected}


# ------------------------------------------------------------------------------ «Leer ahora»
@router.post("/{fuente_id}/leer-ahora", response_model=LeerAhoraOut, status_code=202)
def read_now(fuente_id: int, runtime: RuntimeDep) -> LeerAhoraOut:
    now = runtime.app.state.clock.now()
    with runtime.app.state.session_factory() as session:
        repo = FuentesRepository(session)
        row = repo.get(fuente_id)
        if row is None or row.estado == k.SOURCE_DELETED:
            raise NotFoundError("La fuente no existe.")
        last_read = row.ultima_lectura_en
        day_start = to_local(now).replace(hour=0, minute=0, second=0, microsecond=0)
        manual_today = repo.manual_reads_since(day_start)
    if runtime.runner.running:
        raise ConflictError("Ya hay una lectura en curso.")
    state = runtime.status.get()
    if state.estado != OK:
        raise PreconditionError(state.mensaje)
    if runtime.budget.status().pausado:
        raise PreconditionError("El presupuesto de lecturas del mes está en pausa.")
    if last_read is not None and now - last_read < timedelta(hours=k.MANUAL_MIN_HOURS):
        raise TooManyReadsError("Esta fuente se leyó hace menos de 6 horas.")
    if manual_today >= k.MANUAL_MAX_PER_DAY:
        raise TooManyReadsError("Se alcanzó el máximo de lecturas manuales de hoy.")
    if not runtime.launch_manual(fuente_id):
        raise ConflictError("Ya hay una lectura de esta fuente programada.")
    return LeerAhoraOut()


@router.get("/{fuente_id}/publicaciones", response_model=PublicacionesOut)
def publications(
    fuente_id: int, runtime: RuntimeDep, page: Annotated[int, Query(ge=1)] = 1
) -> PublicacionesOut:
    with runtime.app.state.session_factory() as session:
        repo = FuentesRepository(session)
        row = repo.get(fuente_id)
        if row is None or row.estado == k.SOURCE_DELETED:
            raise NotFoundError("La fuente no existe.")
        pubs = repo.publications_of(fuente_id, offset=(page - 1) * PAGE_SIZE, limit=PAGE_SIZE)
        items = [
            PublicacionOut(
                id=p.id,
                fecha_origen=p.publicada_en_origen,
                tipo=p.tipo,
                estado=p.estado,
                motivo=p.motivo,
                post_id=p.post_id,
                estado_trabajo=repo.job_status_for_post(p.post_id) if p.post_id else None,
            )
            for p in pubs
        ]
        total = repo.count_publications(fuente_id)
    return PublicacionesOut(items=items, page=page, total=total)
