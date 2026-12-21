"""Punto de entrada: ``create_app()`` (sin efectos al importar) y arranque con uvicorn."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from dataclasses import replace

import uvicorn
from fastapi import FastAPI
from starlette.concurrency import run_in_threadpool

from app import __version__
from app.ai.factory import (
    SwitchingTextProvider,
    build_copy_revalidator,
    build_copy_service_factory,
    load_ia_config,
)
from app.ai.models import AuthorizedFacts
from app.api import admin_accounts as admin_accounts_api
from app.api import ai_credentials as ai_credentials_api
from app.api import ai_settings as ai_settings_api
from app.api import auth as auth_api
from app.api import automation as automation_api
from app.api import backups as backups_api
from app.api import bootstrap, csrf, health, root
from app.api import music as music_api
from app.api import real_mode as real_mode_api
from app.api import settings as settings_api
from app.auth.accounts import AccountsService
from app.auth.google_login import LoginFlowStore
from app.automation.engine import AutomationEngine
from app.automation.events import verify_job_events_chain
from app.automation.revalidation import PromotionCampaignRevalidator
from app.core.acl import acl_problem_message, check_directory_acl, warn_unknown_trustees
from app.core.audit import verify_chain
from app.core.audit_key import get_or_create_audit_key
from app.core.bootstrap_delivery import BootstrapSink, FileBootstrapSink
from app.core.clock import Clock, SystemClock
from app.core.config import Settings, get_settings
from app.core.errors import register_error_handlers
from app.core.keyring_guard import ensure_secure_keyring_backend
from app.core.logging import setup_logging, teardown_logging
from app.core.netbind import bind_exclusive_socket
from app.core.secrets import KeyringSecretStore, SecretStore
from app.core.security import SecurityMiddleware, generate_csrf_token
from app.core.session import BootstrapTokenStore, SessionStore
from app.integrations.base import PublisherPort
from app.models.enums import Platform
from app.schemas.settings import IaConfig
from app.storage.db import create_db_engine, create_session_factory
from app.storage.migrate import upgrade_to_head
from app.tenancy.build import build_tenant_host
from app.tenancy.context import TenantContext
from app.tenancy.secrets import keyring_store_for_client
from app.wiring.install import Wiring, WiringOptions

logger = logging.getLogger(__name__)

KEEP_ALIVE_SECONDS = 5
MAX_CONCURRENCY = 64
MAX_HEADER_BYTES = 16_384
GRACEFUL_SHUTDOWN_SECONDS = 10


def create_app(
    settings: Settings | None = None,
    clock: Clock | None = None,
    bootstrap_sink: BootstrapSink | None = None,
    secret_store: SecretStore | None = None,
    start_automation: bool = False,
    integrations: WiringOptions | None = None,
    tenant: TenantContext | None = None,
) -> FastAPI:
    """Fábrica de la aplicación. Importar este módulo no tiene efectos secundarios.

    ``bootstrap_sink`` recibe el token de arranque cuando el servicio está listo (en
    producción, ``FileBootstrapSink``; en pruebas, una función que lo captura).
    Con ``secret_store`` la auditoría se encadena con HMAC (``k_audit``) y la cadena se
    verifica al arrancar (F1-11); si está rota se avisa y la automatización queda en pausa.
    La cadena de ``job_events`` (mismo ``k_audit``, M-05) se verifica igual. Con
    ``start_automation=True`` (producción) se recupera lo vencido y arranca el scheduler.
    Con ``integrations`` (producción: ``WiringOptions()``) se conectan Google, Composio, el
    planificador, las aprobaciones, la analítica y el código de confirmación (``app.wiring``);
    requiere ``secret_store``. Sin él la aplicación queda como antes (módulos sin conectar).
    Con ``tenant`` (Etapa 2) la app es la instancia de UN cliente: usa las sesiones, la clave
    CSRF, el código de confirmación y las cuentas de la plataforma, solo sirve a ese cliente y
    no toca el registro (logging) ni cierra las sesiones de la plataforma al detenerse.
    """
    settings = settings or get_settings()
    settings.ensure_dirs()
    engine = create_db_engine(settings.db_path)
    app_clock = clock or SystemClock()
    csrf_key = tenant.csrf_key if tenant is not None else generate_csrf_token()
    sessions = tenant.sessions if tenant is not None else SessionStore(csrf_key, app_clock)
    if tenant is not None and integrations is not None:
        integrations = replace(integrations, shared_confirmation=tenant.confirmation)
    # M-1: en el servidor los fallos se cuentan por IP de cliente (un tercero no quema el token).
    bootstrap_store = BootstrapTokenStore(app_clock, per_client=settings.is_server)
    if integrations is not None and secret_store is None:
        raise ValueError("Las integraciones necesitan un almacén de secretos (secret_store).")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if tenant is None:
            setup_logging(settings.logs_dir)
        logger.info("Iniciando Perchas Colombia AI", extra={"version": __version__})
        if tenant is None and settings.is_server and settings.origin_secret_value is None:
            # M-2: válido para un solo contenedor sin Vercel; detrás de Vercel debe definirse.
            logger.warning(
                "PERCHAS_ORIGIN_SECRET no está definida: el motor acepta peticiones directas "
                "a su dominio, sin pasar por Vercel. Si el panel está en Vercel, defínala en "
                "Railway y en Vercel (y active PERCHAS_REQUIERE_ORIGEN_VERCEL=true)."
            )
        upgrade_to_head(engine)
        if secret_store is not None:
            app.state.audit_key = get_or_create_audit_key(secret_store)
            with app.state.session_factory() as db:
                verification = verify_chain(db, app.state.audit_key)
            app.state.audit_chain_ok = verification.ok
            if not verification.ok:
                app.state.automation_paused = True
                logger.critical(
                    "Cadena de auditoría rota: automatización en pausa",
                    extra={"evento_id": verification.broken_event_id},
                )
            with app.state.session_factory() as db:
                job_verification = verify_job_events_chain(db, app.state.audit_key)
            app.state.job_events_chain_ok = job_verification.ok
            if not job_verification.ok:
                app.state.automation_paused = True
                logger.critical(
                    "Cadena de job_events rota: automatización en pausa",
                    extra={"evento_id": job_verification.broken_event_id},
                )
        if tenant is None and app.state.accounts.superadmin_email is not None:
            # REDXORIA: la cuenta del superadministrador existe sin usar la consola del servidor.
            seeded = await run_in_threadpool(app.state.accounts.ensure_superadmin)
            if seeded == "conflicto":
                logger.critical(
                    "El correo del administrador de REDXORIA ya es de un usuario cliente; "
                    "no se le dio rol de administrador"
                )
            else:
                logger.info("Administrador de REDXORIA", extra={"estado": seeded})
        wiring: Wiring | None = getattr(app.state, "wiring", None)
        if wiring is not None:
            await run_in_threadpool(wiring.on_startup)  # P-17: reglas de prioridad, limpieza
        # El token de arranque se emite cuando todo está listo: su reloj de 120 s empieza aquí.
        token = bootstrap_store.issue()
        if bootstrap_sink is not None:
            bootstrap_sink(token)
        if start_automation:
            await run_in_threadpool(app.state.automation.start)
            if wiring is not None:
                await run_in_threadpool(wiring.start_jobs)  # P-12 / P-26
        try:
            yield
        finally:
            if wiring is not None:
                await run_in_threadpool(wiring.stop_jobs)
            await run_in_threadpool(app.state.automation.shutdown)
            logger.info("Deteniendo Perchas Colombia AI")
            if tenant is None:
                sessions.revoke_all()
            if isinstance(bootstrap_sink, FileBootstrapSink):
                with suppress(OSError):
                    bootstrap_sink.remove()
            engine.dispose()
            if tenant is None:
                teardown_logging()

    app = FastAPI(
        title="Perchas Colombia AI",
        version=__version__,
        debug=False,
        lifespan=lifespan,
        docs_url=None,  # la UI de Swagger carga recursos de CDN, bloqueados por la CSP
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = create_session_factory(engine)
    app.state.clock = app_clock
    app.state.csrf_token = csrf_key  # clave del proceso; el token CSRF real va ligado a la sesión
    app.state.sessions = sessions
    app.state.bootstrap = bootstrap_store
    app.state.audit_key = None
    app.state.secret_store = secret_store
    app.state.audit_chain_ok = True
    app.state.automation_paused = False
    app.state.job_events_chain_ok = True
    # Login multicliente (Etapa 1): usuarios y clientes, flujos de Google y su cliente HTTP.
    app.state.accounts = AccountsService(
        app.state.session_factory,
        app_clock,
        lambda: getattr(app.state, "audit_key", None),
        superadmin_email=settings.superadmin_email,  # REDXORIA: None en local (como siempre)
    )
    app.state.login_flows = LoginFlowStore(app_clock)
    app.state.login_http_factory = auth_api.default_login_http
    if tenant is not None:
        # Solo sirve a su cliente; las cuentas son las de la plataforma (p. ej. al restaurar).
        served = frozenset({tenant.client_id})
        app.state.client_id = tenant.client_id
        app.state.operational_client_ids = lambda: served
        app.state.accounts = tenant.accounts
    wiring: Wiring | None = None
    real_publishers: dict[Platform, PublisherPort] | None = None
    if integrations is not None and secret_store is not None:
        wiring = Wiring(app, secret_store, integrations)
        real_publishers = wiring.install_early()  # P-21: Composio ANTES del motor
        app.state.wiring = wiring

    def base_facts() -> AuthorizedFacts:
        """Datos autorizados del documento aprobado (I-01): los mismos que usa el planificador."""
        planning = getattr(app.state, "planning", None)
        return planning.facts_provider() if planning is not None else AuthorizedFacts()

    app.state.automation = AutomationEngine(
        factory=app.state.session_factory,
        clock=app_clock,
        data_dir=settings.db_dir,
        external_pause=lambda: bool(getattr(app.state, "automation_paused", True)),
        audit_key_provider=lambda: getattr(app.state, "audit_key", None),
        real_publishers=real_publishers,
        revalidators=[
            PromotionCampaignRevalidator(),
            build_copy_revalidator(app_clock, base_facts),
        ],
    )

    def ia_config() -> IaConfig:
        return load_ia_config(app.state.session_factory, app_clock)

    # Motor de IA (Fase 5): Claude si modo_real y hay clave; si no, SIMULADO.
    app.state.text_provider = SwitchingTextProvider(
        secret_store, ia_config, lambda: app.state.automation.config.real_mode(None)
    )

    def pause_automation_for_ia(reason: str) -> None:
        """Pausa por rechazos seguidos de la IA; si no se puede persistir, pausa de seguridad."""
        try:
            app.state.automation.pause.pause(reason=reason, actor="ia", automatic=True)
        except Exception:
            app.state.automation_paused = True  # fallo seguro: ``external_pause`` detiene todo
            raise

    app.state.copy_service_factory = build_copy_service_factory(
        app.state.text_provider, app_clock, ia_config, pause_automation_for_ia
    )

    register_error_handlers(app)
    root.install_panel_fallback(app)  # 404 de GET fuera de /api => ruta del panel
    # Sin CORSMiddleware a propósito: el panel se sirve desde el mismo origen.
    app.add_middleware(
        SecurityMiddleware,
        allowed_hosts=settings.allowed_hosts,
        allowed_origins=settings.allowed_origins,
        csrf_token=csrf_key,
        sessions=sessions,
        multipart_allowlist=(backups_api.IMPORT_PATH, music_api.UPLOAD_PATH),
        path_body_limits={
            backups_api.IMPORT_PATH: backups_api.IMPORT_BODY_LIMIT,
            music_api.UPLOAD_PATH: music_api.UPLOAD_BODY_LIMIT,
        },
        origin_secret=settings.origin_secret_value,
    )
    app.include_router(health.router)
    app.include_router(csrf.router)
    app.include_router(ai_credentials_api.router)
    app.include_router(ai_settings_api.router)  # ANTES del generico /api/settings/{clave}
    app.include_router(settings_api.router)
    app.include_router(automation_api.router)
    app.include_router(real_mode_api.router)
    if wiring is not None:
        wiring.install_late()  # ANTES de bootstrap y root (la ruta comodín del panel va al final)
    app.include_router(auth_api.router)
    app.include_router(admin_accounts_api.router)
    app.include_router(bootstrap.router)
    app.include_router(root.router)
    return app


def run() -> None:
    """Levanta uvicorn en 127.0.0.1:<puerto>. El host NO es configurable."""
    settings = get_settings()  # rechaza otra interfaz y secretos en la configuración
    if settings.is_server:
        # Etapa 3 (ADR-028): hosting Linux/Docker detrás del proxy HTTPS de la plataforma.
        from app.server.run import run_server

        run_server(settings)
        return
    ensure_secure_keyring_backend()  # F1-07: solo el Administrador de credenciales de Windows
    settings.ensure_dirs()
    report = check_directory_acl(settings.data_dir)  # F1-12 / T-16
    if report.broad:
        raise SystemExit(acl_problem_message(report, settings.data_dir))
    warn_unknown_trustees(report, settings.data_dir)  # B-09
    platform_store = KeyringSecretStore()
    app = create_app(
        settings,
        bootstrap_sink=FileBootstrapSink(settings.bootstrap_token_path),
        secret_store=platform_store,
        start_automation=True,
        integrations=WiringOptions(),
    )
    # Etapa 2: cada cliente distinto de Perchas tiene su propia instancia, base y secretos.
    host = build_tenant_host(
        app,
        settings=settings,
        secret_store_for=lambda client_id: keyring_store_for_client(client_id, platform_store),
        integrations=WiringOptions(),
    )
    sock = bind_exclusive_socket(settings.host, settings.port)  # F1-06
    config = uvicorn.Config(
        host,
        host=settings.host,
        port=settings.port,
        log_config=None,
        access_log=False,  # el log de acceso propio no incluye la query string (T-11)
        proxy_headers=False,
        server_header=False,
        timeout_keep_alive=KEEP_ALIVE_SECONDS,
        timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_SECONDS,
        limit_concurrency=MAX_CONCURRENCY,
        h11_max_incomplete_event_size=MAX_HEADER_BYTES,
    )
    uvicorn.Server(config).run(sockets=[sock])


if __name__ == "__main__":
    run()
