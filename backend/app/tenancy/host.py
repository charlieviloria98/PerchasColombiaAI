"""Anfitrión multicliente (Etapa 2): una instancia completa de la app por cliente.

La instancia de la **plataforma** (la de siempre) sirve el panel, el inicio de sesión, la
administración de clientes, el código de confirmación y los datos de Perchas (cliente 1).
Cada **otro cliente** tiene su propia instancia de ``create_app`` con su propia carpeta de
datos (``<datos>/clientes/<id>``), su propia base, sus propios secretos, su motor de
automatización y sus tareas. Así los datos quedan separados por construcción: una consulta
de un cliente nunca puede tocar la base de otro.

Reparto de cada petición HTTP:

- Rutas de la plataforma (todo lo que no es ``/api``, ``/api/auth/``, ``/api/admin/``,
  ``/api/confirmation/``, ``/api/health`` y ``/api/csrf``) → plataforma.
- Resto de ``/api`` → instancia del cliente activo de la sesión (cookie). Sin sesión, o
  viendo a Perchas → plataforma (que valida y rechaza como siempre).
- La vuelta de Google al conectar Drive llega SIN cookie (es ``SameSite=Strict``): se envía a
  la instancia que emitió ese ``state``.

El anfitrión no decide permisos: cada instancia valida de nuevo Host, sesión, CSRF, rol y
cliente con su propio ``SecurityMiddleware`` (comparten el almacén de sesiones).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Final
from urllib.parse import parse_qs

from fastapi import FastAPI
from starlette.types import Receive, Scope, Send

from app.core.session import SESSION_COOKIE_NAME, SessionStore
from app.models.accounts import CLIENTE_PERCHAS_ID

logger = logging.getLogger(__name__)

PLATFORM_PREFIXES: Final[tuple[str, ...]] = ("/api/auth/", "/api/admin/", "/api/confirmation/")
PLATFORM_EXACT: Final[frozenset[str]] = frozenset({"/api/health", "/api/csrf"})
GOOGLE_CALLBACK_PATH: Final[str] = "/api/oauth/google/callback"
#: Tras un fallo al arrancar una instancia, no se reintenta antes de este tiempo.
RETRY_AFTER_SECONDS: Final[float] = 60.0
#: Tiempo máximo para que una instancia termine de arrancar (migraciones incluidas).
STARTUP_TIMEOUT_SECONDS: Final[float] = 180.0


def is_tenant_path(path: str) -> bool:
    """True si la ruta trabaja con los datos del cliente activo (va a su instancia)."""
    if not (path == "/api" or path.startswith("/api/")):
        return False
    if path in PLATFORM_EXACT:
        return False
    return not any(path.startswith(p) for p in PLATFORM_PREFIXES)


def _cookie(scope: Scope, name: str) -> str | None:
    headers: list[tuple[bytes, bytes]] = scope.get("headers") or []
    for key, value in headers:
        if key.lower() != b"cookie":
            continue
        for part in value.decode("latin-1").split(";"):
            k, sep, v = part.strip().partition("=")
            if sep and k == name:
                return v
    return None


def _query_param(scope: Scope, name: str) -> str | None:
    raw = scope.get("query_string") or b""
    values = parse_qs(raw.decode("latin-1"), keep_blank_values=False).get(name)
    return values[0] if values else None


@dataclass
class _Tenant:
    app: FastAPI
    ready: asyncio.Event = field(default_factory=asyncio.Event)
    stop: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task[None] | None = None
    error: BaseException | None = None


class TenantHost:
    """Aplicación ASGI que aloja la plataforma y una instancia por cliente."""

    def __init__(
        self,
        platform: FastAPI,
        factory: Callable[[int], FastAPI],
        *,
        sessions: SessionStore,
        client_ids: Callable[[], list[int]],
        platform_client_id: int = CLIENTE_PERCHAS_ID,
        startup_timeout: float = STARTUP_TIMEOUT_SECONDS,
        purger: Callable[[int], None] | None = None,
    ) -> None:
        self.platform = platform
        self._factory = factory
        self._sessions = sessions
        self._client_ids = client_ids
        self._platform_client_id = platform_client_id
        self._startup_timeout = startup_timeout
        self._tenants: dict[int, _Tenant] = {}
        self._stopping: dict[int, asyncio.Task[None]] = {}
        self._purger = purger
        #: Clientes que se están borrando: su instancia no puede volver a arrancar.
        self._deleting: set[int] = set()
        self._background: set[asyncio.Task[Any]] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._failed_at: dict[int, float] = {}
        self._lock = asyncio.Lock()
        self._platform_lifespan: contextlib.AsyncExitStack | None = None
        platform.state.tenant_host = self
        accounts = getattr(platform.state, "accounts", None)
        if accounts is not None:
            accounts.serves_all_clients = True

    # ------------------------------------------------------------------ ASGI
    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self._lifespan(receive, send)
            return
        target = await self._route(scope) if scope["type"] == "http" else self.platform
        await target(scope, receive, send)

    async def _route(self, scope: Scope) -> Any:
        path: str = scope.get("path", "")
        if not is_tenant_path(path):
            return self.platform
        client_id = self._client_from_session(scope)
        if client_id is None and path == GOOGLE_CALLBACK_PATH:
            client_id = self._client_from_google_state(_query_param(scope, "state"))
        if client_id is None or client_id == self._platform_client_id:
            return self.platform
        tenant = await self.get(client_id)
        # Sin instancia (cliente inexistente o que no arrancó): la plataforma responde y su
        # autorización rechaza con «cliente en preparación».
        return tenant.app if tenant is not None else self.platform

    def _client_from_session(self, scope: Scope) -> int | None:
        found = self._sessions.identity_of(_cookie(scope, SESSION_COOKIE_NAME))
        return None if found is None else found[1]

    def _client_from_google_state(self, state: str | None) -> int | None:
        if not state:
            return None
        for client_id, tenant in self._tenants.items():
            runtime = getattr(tenant.app.state, "google_runtime", None)
            states = getattr(runtime, "oauth_states", None)
            if states is not None and states.owns(state):
                return client_id
        return None

    # ------------------------------------------------------------------ instancias
    def running_client_ids(self) -> list[int]:
        return sorted(cid for cid, t in self._tenants.items() if t.ready.is_set() and not t.error)

    async def get(self, client_id: int) -> _Tenant | None:
        """Instancia lista de ese cliente; la arranca si hace falta (y si el cliente existe)."""
        tenant = self._tenants.get(client_id)
        if tenant is not None and tenant.ready.is_set() and tenant.error is None:
            return tenant
        async with self._lock:
            tenant = self._tenants.get(client_id)
            if tenant is None:
                failed = self._failed_at.get(client_id)
                if failed is not None and time.monotonic() - failed < RETRY_AFTER_SECONDS:
                    return None
                if client_id in self._deleting or client_id not in self._client_ids():
                    return None
                previous = self._stopping.get(client_id)
                if previous is not None:
                    # Reactivado tras suspenderlo: no abrir su base mientras la anterior cierra.
                    await asyncio.wait({previous})
                tenant = self._start(client_id)
                if tenant is None:
                    return None
        try:
            await asyncio.wait_for(tenant.ready.wait(), timeout=self._startup_timeout)
        except TimeoutError:
            logger.error(
                "La instancia del cliente no arrancó a tiempo", extra={"cliente": client_id}
            )
            return None
        if tenant.error is not None:
            async with self._lock:
                if self._tenants.get(client_id) is tenant:
                    del self._tenants[client_id]
                    self._failed_at[client_id] = time.monotonic()
            return None
        return tenant

    def _start(self, client_id: int) -> _Tenant | None:
        try:
            app = self._factory(client_id)
        except Exception:
            logger.exception(
                "No se pudo crear la instancia del cliente", extra={"cliente": client_id}
            )
            self._failed_at[client_id] = time.monotonic()
            return None
        tenant = _Tenant(app)
        tenant.task = asyncio.create_task(self._run(client_id, tenant))
        self._tenants[client_id] = tenant
        return tenant

    async def _run(self, client_id: int, tenant: _Tenant) -> None:
        try:
            async with tenant.app.router.lifespan_context(tenant.app):
                tenant.ready.set()
                logger.info("Instancia de cliente en marcha", extra={"cliente": client_id})
                await tenant.stop.wait()
        except Exception as exc:
            tenant.error = exc
            logger.exception("La instancia del cliente falló", extra={"cliente": client_id})
        finally:
            tenant.ready.set()

    def request_stop(self, client_id: int) -> None:
        """Detiene la instancia de un cliente (p. ej. al suspenderlo). Seguro desde otro hilo."""
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        loop.call_soon_threadsafe(self._stop_one, client_id)

    def request_start(self, client_id: int) -> None:
        """Arranca la instancia de un cliente (p. ej. al reactivarlo). Seguro desde otro hilo."""
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        loop.call_soon_threadsafe(self._start_soon, client_id)

    def _start_soon(self, client_id: int) -> None:
        if client_id == self._platform_client_id:
            return
        task: asyncio.Task[Any] = asyncio.ensure_future(self.get(client_id))
        self._background.add(task)
        task.add_done_callback(self._background.discard)

    def _stop_one(self, client_id: int) -> None:
        if client_id == self._platform_client_id:
            return
        tenant = self._tenants.pop(client_id, None)
        if tenant is None:
            return
        tenant.stop.set()
        if tenant.task is not None:
            task = tenant.task
            self._stopping[client_id] = task
            task.add_done_callback(
                lambda _t: (
                    self._stopping.pop(client_id, None)
                    if self._stopping.get(client_id) is task
                    else None
                )
            )
        logger.info("Instancia de cliente detenida", extra={"cliente": client_id})

    def is_deleting(self, client_id: int) -> bool:
        """True mientras se borran los datos de ese cliente (no se puede reactivar)."""
        return client_id in self._deleting

    async def delete_client_storage(self, client_id: int) -> None:
        """Detiene la instancia del cliente, espera a que cierre su base y borra sus datos.

        Lanza ``PurgeError`` si algo no se pudo borrar (se puede reintentar).
        """
        from app.tenancy.purge import PurgeError  # import diferido: evita ciclos

        if client_id == self._platform_client_id or self._purger is None:
            raise PurgeError("Este cliente no se puede borrar desde aquí.")
        if client_id in self._deleting:
            raise PurgeError("Ya se está borrando este cliente.")
        self._deleting.add(client_id)
        try:
            async with self._lock:
                self._stop_one(client_id)
                previous = self._stopping.get(client_id)
            if previous is not None:
                await asyncio.wait({previous})
            self._failed_at.pop(client_id, None)
            await asyncio.to_thread(self._purger, client_id)
        finally:
            self._deleting.discard(client_id)

    async def stop_all(self) -> None:
        for tenant in self._tenants.values():
            tenant.stop.set()
        tasks = [t.task for t in self._tenants.values() if t.task is not None]
        tasks += list(self._stopping.values())
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._tenants.clear()

    # ------------------------------------------------------------------ ciclo de vida
    async def _lifespan(self, receive: Receive, send: Send) -> None:
        message = await receive()
        if message["type"] != "lifespan.startup":
            return
        stack = contextlib.AsyncExitStack()
        try:
            await stack.enter_async_context(self.platform.router.lifespan_context(self.platform))
        except Exception as exc:
            logger.exception("La plataforma no pudo arrancar")
            await stack.aclose()
            await send({"type": "lifespan.startup.failed", "message": str(exc)})
            return
        self._platform_lifespan = stack
        self._loop = asyncio.get_running_loop()
        # Arranca de una vez a todos los clientes (su automatización corre aunque nadie mire).
        # En paralelo: una instancia lenta o colgada no retrasa a las demás.
        await asyncio.gather(
            *(self.get(cid) for cid in self._client_ids() if cid != self._platform_client_id)
        )
        await send({"type": "lifespan.startup.complete"})
        message = await receive()
        try:
            await self.stop_all()
        finally:
            await stack.aclose()
            self._platform_lifespan = None
        await send({"type": "lifespan.shutdown.complete"})
