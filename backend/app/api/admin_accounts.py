"""``/api/admin/*``: clientes y usuarios de la plataforma (solo administrador).

El middleware ya rechaza a quien no es administrador (``app.core.authz``); aquí se vuelve a
comprobar (defensa en profundidad). Agregar o quitar un ADMINISTRADOR exige el código de
confirmación (acción ``gestionar_administradores``).
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app.auth.accounts import SUPERADMIN_ONLY_MESSAGE, AccountsService, ClientView, UserView
from app.confirmation.guard import require_code
from app.core.errors import ConflictError, ForbiddenError, NotFoundError
from app.core.session import ROLE_ADMIN, ROLE_CLIENT, Identity, SessionStore
from app.models.accounts import MAX_MOTIVO_SUSPENSION

router = APIRouter(prefix="/api/admin", tags=["administracion"])


def _admin(request: Request) -> Identity:
    identity: Identity | None = getattr(request.state, "identity", None)
    if identity is None or not identity.is_admin:
        raise ForbiddenError("Esta acción solo la puede hacer el administrador de la plataforma.")
    # REDXORIA: además del rol, el correo debe ser el del superadministrador (si está fijado).
    if not _service(request).identity_is_superadmin(identity):
        raise ForbiddenError("Esta acción solo la puede hacer el administrador de la plataforma.")
    return identity


def _actor(identity: Identity) -> str:
    return f"usuario:{identity.user_id}" if identity.user_id is not None else "acceso-local"


def _service(request: Request) -> AccountsService:
    service: AccountsService = request.app.state.accounts
    return service


def _sessions(request: Request) -> SessionStore:
    sessions: SessionStore = request.app.state.sessions
    return sessions


class UsuarioOut(BaseModel):
    id: int
    correo: str
    nombre: str | None
    rol: str
    activo: bool
    ultimo_acceso: str | None

    @classmethod
    def of(cls, view: UserView) -> UsuarioOut:
        return cls(
            id=view.id,
            correo=view.correo,
            nombre=view.nombre,
            rol=view.rol,
            activo=view.activo,
            ultimo_acceso=view.ultimo_acceso,
        )


class ClienteOut(BaseModel):
    id: int
    nombre: str
    estado: str
    operativo: bool
    usuarios: list[UsuarioOut]
    #: Motivo de la suspensión (``None`` si está activo o no se dejó motivo).
    motivo: str | None = None

    @classmethod
    def of(cls, view: ClientView) -> ClienteOut:
        return cls(
            id=view.id,
            nombre=view.nombre,
            estado=view.estado,
            operativo=view.operativo,
            usuarios=[UsuarioOut.of(u) for u in view.usuarios],
            motivo=view.motivo,
        )


class ClientesOut(BaseModel):
    clientes: list[ClienteOut]
    administradores: list[UsuarioOut]


class ClienteIn(BaseModel):
    nombre: str = Field(min_length=1, max_length=120)


class EstadoClienteIn(BaseModel):
    estado: Literal["activo", "suspendido"]
    #: Solo al suspender (lo verá la persona). Al reactivar se ignora y se borra el anterior.
    motivo: str | None = Field(default=None, max_length=MAX_MOTIVO_SUSPENSION)


class UsuarioIn(BaseModel):
    correo: str = Field(min_length=3, max_length=254)
    nombre: str | None = Field(default=None, max_length=120)
    codigo: str | None = Field(default=None, max_length=12)


class UsuarioEstadoIn(BaseModel):
    activo: bool
    codigo: str | None = Field(default=None, max_length=12)


class CodigoIn(BaseModel):
    codigo: str | None = Field(default=None, max_length=12)


class BorrarClienteIn(BaseModel):
    #: Nombre del cliente escrito a mano: evita borrar otro por un clic equivocado.
    nombre: str = Field(min_length=1, max_length=120)
    codigo: str | None = Field(default=None, max_length=12)


@router.get("/clientes", response_model=ClientesOut)
def list_clients(request: Request) -> ClientesOut:
    _admin(request)
    service = _service(request)
    return ClientesOut(
        clientes=[ClienteOut.of(c) for c in service.list_clients()],
        administradores=[UsuarioOut.of(u) for u in service.list_admins()],
    )


@router.post("/clientes", response_model=ClienteOut, status_code=201)
def create_client(body: ClienteIn, request: Request) -> ClienteOut:
    identity = _admin(request)
    return ClienteOut.of(_service(request).create_client(body.nombre, actor=_actor(identity)))


@router.patch("/clientes/{cliente_id}", response_model=ClienteOut)
def set_client_state(cliente_id: int, body: EstadoClienteIn, request: Request) -> ClienteOut:
    identity = _admin(request)
    service = _service(request)
    host = getattr(request.app.state, "tenant_host", None)
    if host is not None and host.is_deleting(cliente_id):
        raise ConflictError("Este cliente se está borrando; no se puede cambiar su estado.")
    service.set_client_state(cliente_id, body.estado, actor=_actor(identity), motivo=body.motivo)
    if body.estado == "suspendido":
        _sessions(request).revoke_client(cliente_id)
    # Etapa 2: un cliente suspendido no sigue publicando (su instancia se detiene ya) y al
    # reactivarlo su motor vuelve a arrancar.
    if host is not None:
        if body.estado == "suspendido":
            host.request_stop(cliente_id)
        else:
            host.request_start(cliente_id)
    found = next((c for c in service.list_clients() if c.id == cliente_id), None)
    if found is None:
        raise NotFoundError("No existe ese cliente.")
    return ClienteOut.of(found)


@router.delete("/clientes/{cliente_id}", status_code=204)
async def delete_client(cliente_id: int, body: BorrarClienteIn, request: Request) -> Response:
    """Borra un negocio cliente con TODOS sus datos en la plataforma. No se puede deshacer.

    Exige: que esté suspendido, su nombre exacto y el código de confirmación. Orden: detener su
    instancia, borrar secretos y carpeta (base, respaldos, medios) y, solo si todo eso salió
    bien, su registro y los accesos de sus personas (si algo falla, sigue suspendido y se puede
    reintentar).
    """
    identity = _admin(request)
    service = _service(request)
    await run_in_threadpool(service.check_client_deletable, cliente_id, body.nombre)
    host = getattr(request.app.state, "tenant_host", None)
    if host is None:  # antes de pedir el código: así no se gasta en vano
        raise ConflictError("Para borrar un cliente, abra Perchas con su lanzador habitual.")
    await run_in_threadpool(require_code, request, "borrar_cliente", body.codigo)
    _sessions(request).revoke_client(cliente_id)
    from app.tenancy.purge import PurgeError  # import diferido: la API no depende de tenancy

    try:
        await host.delete_client_storage(cliente_id)
    except PurgeError as exc:
        raise ConflictError(
            f"{exc} El cliente sigue suspendido; cierre lo que tenga abierto e intente de nuevo."
        ) from exc
    await run_in_threadpool(service.delete_client, cliente_id, actor=_actor(identity))
    return Response(status_code=204)


@router.post("/clientes/{cliente_id}/usuarios", response_model=UsuarioOut, status_code=201)
def add_client_user(cliente_id: int, body: UsuarioIn, request: Request) -> UsuarioOut:
    identity = _admin(request)
    view = _service(request).add_user(
        body.correo,
        rol=ROLE_CLIENT,
        cliente_id=cliente_id,
        nombre=body.nombre,
        actor=_actor(identity),
    )
    return UsuarioOut.of(view)


@router.post("/administradores", response_model=UsuarioOut, status_code=201)
def add_admin(body: UsuarioIn, request: Request) -> UsuarioOut:
    identity = _admin(request)
    service = _service(request)
    if service.superadmin_email is not None:
        # REDXORIA: un solo administrador. Se rechaza ANTES de pedir el código (no se gasta).
        if not service.admin_email_allowed(body.correo):
            raise ForbiddenError(SUPERADMIN_ONLY_MESSAGE)
        raise ConflictError("El administrador de REDXORIA ya existe; no hace falta agregarlo.")
    require_code(request, "gestionar_administradores", body.codigo)
    view = _service(request).add_user(
        body.correo, rol=ROLE_ADMIN, cliente_id=None, nombre=body.nombre, actor=_actor(identity)
    )
    return UsuarioOut.of(view)


def _require_code_if_admin(request: Request, user_id: int, code: str | None) -> None:
    target = _service(request).user(user_id)
    if target is None:
        raise NotFoundError("No existe ese usuario.")
    if target.rol == ROLE_ADMIN:
        require_code(request, "gestionar_administradores", code)


@router.patch("/usuarios/{usuario_id}", response_model=UsuarioOut)
def set_user_active(usuario_id: int, body: UsuarioEstadoIn, request: Request) -> UsuarioOut:
    identity = _admin(request)
    _require_code_if_admin(request, usuario_id, body.codigo)
    view = _service(request).set_user_active(usuario_id, body.activo, actor=_actor(identity))
    if not body.activo:
        _sessions(request).revoke_user(usuario_id)
    return UsuarioOut.of(view)


@router.delete("/usuarios/{usuario_id}", status_code=204)
def delete_user(usuario_id: int, request: Request, body: CodigoIn | None = None) -> Response:
    identity = _admin(request)
    _require_code_if_admin(request, usuario_id, body.codigo if body else None)
    _service(request).delete_user(usuario_id, actor=_actor(identity))
    _sessions(request).revoke_user(usuario_id)
    return Response(status_code=204)
