"""Dependencias compartidas de Composio y su instalación en la app.

``install_composio(app, secret_store=...)`` crea el ``ComposioRuntime`` y lo deja en
``app.state.composio_runtime``. El router ``api/composio.py``, el publicador, las métricas y el
servicio de paquetes asistidos lo reciben de ahí. Cada operación abre su propio cliente HTTP
(el worker corre con ``asyncio.run`` y un bucle distinto en cada ejecución).
"""

from __future__ import annotations

import asyncio
import concurrent.futures
from collections.abc import AsyncIterator, Awaitable, Callable, Coroutine
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from fastapi import FastAPI, Request
from sqlalchemy.orm import Session, sessionmaker

from app.core.audit import AuditService
from app.core.clock import Clock
from app.core.errors import AppError
from app.core.http import SafeHttpClient
from app.core.real_mode import RealModeFn
from app.core.secrets import SecretStore
from app.integrations.composio import constants as c
from app.integrations.composio.accounts import ComposioSettingsStore
from app.integrations.composio.alerts import DbAccountAlerts
from app.integrations.composio.client import ComposioClient
from app.integrations.composio.ports import AccountAlertPort, PublishMediaPort
from app.integrations.composio.state import PubStateStore
from app.models.enums import Platform

if TYPE_CHECKING:
    from app.core.config import Settings


HttpFactory = Callable[[float], SafeHttpClient]
UploadHttpFactory = Callable[[], SafeHttpClient]


def default_http_factory(timeout: float) -> SafeHttpClient:
    """Cliente seguro SOLO para ``backend.composio.dev``."""
    return SafeHttpClient(
        c.COMPOSIO_HOSTS, timeout=timeout, max_response_bytes=c.MAX_RESPONSE_BYTES
    )


def default_upload_http_factory() -> SafeHttpClient:
    """Cliente aparte para subir a la URL prefirmada: sin la clave, sin redirecciones.

    Sin hosts exactos: solo sufijos de proveedores de almacenamiento conocidos.
    """
    return SafeHttpClient(
        (),
        allowed_host_suffixes=c.STORAGE_HOST_SUFFIXES,
        timeout=c.UPLOAD_TIMEOUT,
        max_redirects=0,
        max_response_bytes=65_536,
    )


def run_sync[T](coro: Coroutine[Any, Any, T]) -> T:
    """Ejecuta una corrutina desde código síncrono (el worker) aunque ya haya un bucle activo."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


@dataclass
class ComposioRuntime:
    session_factory: sessionmaker[Session]
    clock: Clock
    secrets: SecretStore
    http_factory: HttpFactory = default_http_factory
    upload_http_factory: UploadHttpFactory = default_upload_http_factory
    audit_key_provider: Callable[[], bytes | None] = lambda: None
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep
    #: ``modo_real`` actual (el publicador real se niega a actuar si es false: T-43).
    real_mode: RealModeFn = lambda _platform: False
    #: Pausa una red (``PauseController.pause(..., platform=..., automatic=True)``).
    pause_platform: Callable[[Platform, str], None] | None = None
    media: PublishMediaPort | None = None
    settings: ComposioSettingsStore = field(init=False)
    state: PubStateStore = field(init=False)
    alerts: AccountAlertPort = field(init=False)

    def __post_init__(self) -> None:
        self.settings = ComposioSettingsStore(self.session_factory)
        self.state = PubStateStore(self.session_factory)
        self.alerts = DbAccountAlerts(self)

    # -- clave -----------------------------------------------------------------------------
    def api_key(self) -> str | None:
        return self.secrets.get(c.SECRET_API_KEY)

    @property
    def configured(self) -> bool:
        return self.secrets.exists(c.SECRET_API_KEY)

    # -- cliente ---------------------------------------------------------------------------
    @asynccontextmanager
    async def open_client(
        self,
        timeout: float = c.READ_TIMEOUT,
        *,
        max_response_bytes: int = c.MAX_RESPONSE_BYTES,
        read_attempts: int = c.READ_ATTEMPTS,
    ) -> AsyncIterator[ComposioClient]:
        client = ComposioClient(
            self.http_factory(timeout),
            self.api_key,
            toolkit_version=self.settings.toolkit_version(),
            sleep=self.sleep,
            upload_http_factory=self.upload_http_factory,
            max_response_bytes=max_response_bytes,
            read_attempts=read_attempts,
        )
        try:
            yield client
        finally:
            await client.aclose()

    # -- auditoría ---------------------------------------------------------------------------
    def audit(
        self,
        *,
        actor: str,
        action: str,
        entity_type: str,
        entity_id: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> None:
        """Registra un evento y hace commit (solo identificadores: nunca argumentos ni la clave)."""
        with self.session_factory() as session:
            AuditService(session, self.clock, self.audit_key_provider()).record(
                actor=actor,
                action=action,
                entity_type=entity_type,
                entity_id=entity_id,
                payload=payload,
            )
            session.commit()


class ComposioNotInstalledError(AppError):
    status_code = 503
    code = "composio_no_instalado"
    message = "La integración con Composio todavía no está activada en esta instalación."


def install_composio(
    app: FastAPI,
    *,
    secret_store: SecretStore,
    settings: Settings | None = None,
    http_factory: HttpFactory | None = None,
    upload_http_factory: UploadHttpFactory | None = None,
    sleep: Callable[[float], Awaitable[None]] | None = None,
    real_mode: RealModeFn | None = None,
    pause_platform: Callable[[Platform, str], None] | None = None,
    media: PublishMediaPort | None = None,
) -> ComposioRuntime:
    """Crea el runtime y lo guarda en ``app.state.composio_runtime``."""
    del settings  # reservado: hoy no hay ajustes propios en Settings
    runtime = ComposioRuntime(
        session_factory=app.state.session_factory,
        clock=app.state.clock,
        secrets=secret_store,
        http_factory=http_factory or default_http_factory,
        upload_http_factory=upload_http_factory or default_upload_http_factory,
        audit_key_provider=lambda: getattr(app.state, "audit_key", None),
        sleep=sleep or asyncio.sleep,
        real_mode=real_mode or (lambda _platform: False),
        pause_platform=pause_platform,
        media=media,
    )
    app.state.composio_runtime = runtime
    return runtime


def get_composio_runtime(request: Request) -> ComposioRuntime:
    """Dependencia de FastAPI."""
    runtime = getattr(request.app.state, "composio_runtime", None)
    if not isinstance(runtime, ComposioRuntime):
        raise ComposioNotInstalledError()
    return runtime
