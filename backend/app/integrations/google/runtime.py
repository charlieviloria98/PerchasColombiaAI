"""Dependencias compartidas de la integración con Google y su instalación en la app.

``install_google(app, secret_store=...)`` crea el ``GoogleRuntime`` y lo deja en
``app.state.google_runtime``. Los routers (``oauth_google``, ``drive``, ``master_document``) lo
leen de ahí. Cada operación abre su propio ``SafeHttpClient`` (los trabajos del scheduler corren
con ``asyncio.run`` y un bucle distinto en cada ejecución).
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fastapi import FastAPI, Request
from sqlalchemy.orm import Session, sessionmaker

from app.core.audit import AuditService
from app.core.clock import Clock
from app.core.errors import AppError
from app.core.http import SafeHttpClient
from app.core.secrets import SecretStore
from app.integrations.google.constants import GOOGLE_API_HOSTS, THUMBNAIL_HOSTS
from app.integrations.google.oauth import GoogleAuth, OAuthStateStore
from app.media.limits import MediaLimits

if TYPE_CHECKING:
    from app.core.config import Settings

HttpFactory = Callable[[], SafeHttpClient]


def default_http_factory() -> SafeHttpClient:
    """Cliente seguro con la lista blanca de hosts de la API de Google."""
    return SafeHttpClient(GOOGLE_API_HOSTS)


def default_thumb_http_factory() -> SafeHttpClient:
    """Cliente seguro SOLO para el host de miniaturas de Drive."""
    return SafeHttpClient(THUMBNAIL_HOSTS, max_response_bytes=4 * 1024 * 1024)


@dataclass
class GoogleRuntime:
    session_factory: sessionmaker[Session]
    clock: Clock
    secrets: SecretStore
    data_dir: Path
    port: int = 8765
    http_factory: HttpFactory = default_http_factory
    thumb_http_factory: HttpFactory = default_thumb_http_factory
    audit_key_provider: Callable[[], bytes | None] = lambda: None
    limits: MediaLimits = field(default_factory=MediaLimits)
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep
    thumbnail_ttl_seconds: int | None = None
    sync_lock: threading.Lock = field(default_factory=threading.Lock)
    #: Etapa 3 (modo servidor): URL pública; None = 127.0.0.1 (equipo del dueño).
    public_url: str | None = None
    auth: GoogleAuth = field(init=False)
    oauth_states: OAuthStateStore = field(init=False)

    def __post_init__(self) -> None:
        self.oauth_states = OAuthStateStore(self.clock)
        self.auth = GoogleAuth(
            secrets=self.secrets,
            clock=self.clock,
            session_factory=self.session_factory,
            audit_key_provider=self.audit_key_provider,
        )

    @property
    def redirect_uri(self) -> str:
        if self.public_url:
            return f"{self.public_url}/api/oauth/google/callback"
        return f"http://127.0.0.1:{self.port}/api/oauth/google/callback"

    @property
    def work_base(self) -> Path:
        return self.data_dir / "tmp" / "drive"

    @property
    def thumbnail_dir(self) -> Path:
        return self.data_dir / "cache" / "thumbnails"

    @asynccontextmanager
    async def open_http(self) -> AsyncIterator[SafeHttpClient]:
        client = self.http_factory()
        try:
            yield client
        finally:
            await client.aclose()

    @asynccontextmanager
    async def open_thumb_http(self) -> AsyncIterator[SafeHttpClient]:
        client = self.thumb_http_factory()
        try:
            yield client
        finally:
            await client.aclose()

    def audit(
        self,
        session: Session,
        *,
        actor: str,
        action: str,
        entity_type: str,
        entity_id: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> None:
        AuditService(session, self.clock, self.audit_key_provider()).record(
            actor=actor,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            payload=payload,
        )


class GoogleNotInstalledError(AppError):
    status_code = 503
    code = "google_no_instalado"
    message = "La integración con Google todavía no está activada en esta instalación."


def install_google(
    app: FastAPI,
    *,
    secret_store: SecretStore,
    settings: Settings | None = None,
    http_factory: HttpFactory | None = None,
    thumb_http_factory: HttpFactory | None = None,
    sleep: Callable[[float], Awaitable[None]] | None = None,
) -> GoogleRuntime:
    """Crea el runtime y lo guarda en ``app.state.google_runtime`` (llamar desde ``create_app``)."""
    cfg = settings or app.state.settings
    runtime = GoogleRuntime(
        session_factory=app.state.session_factory,
        clock=app.state.clock,
        secrets=secret_store,
        data_dir=cfg.data_dir,
        port=cfg.port,
        http_factory=http_factory or default_http_factory,
        thumb_http_factory=thumb_http_factory or default_thumb_http_factory,
        audit_key_provider=lambda: getattr(app.state, "audit_key", None),
        sleep=sleep or asyncio.sleep,
        public_url=cfg.public_base_url if cfg.is_server else None,
    )
    app.state.google_runtime = runtime
    return runtime


def get_google_runtime(request: Request) -> GoogleRuntime:
    """Dependencia de FastAPI."""
    runtime = getattr(request.app.state, "google_runtime", None)
    if not isinstance(runtime, GoogleRuntime):
        raise GoogleNotInstalledError()
    return runtime
