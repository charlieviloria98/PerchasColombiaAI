"""Integración: conecta en ``create_app`` los módulos ya construidos (P-12, P-16, P-17, P-21, P-26,
P-30, P-32).

Orden de instalación (por dependencias):

1. ``install_early`` (ANTES de crear el ``AutomationEngine``): servicio de códigos de
   confirmación, almacén de copias adaptadas, ``install_composio`` y ``install_google``. Devuelve
   los publicadores reales (``build_composio_publishers``) que el motor recibe como
   ``real_publishers``; con ``modo_real=false`` el motor nunca los invoca (T-43).
2. ``install_late`` (DESPUÉS de crear el motor y la IA): routers de Google, Composio, códigos y
   reglas de prioridad; ``install_planning`` (con todos sus puertos reales), ``install_approvals``
   (paquetes asistidos, copias adaptadas y verificador de códigos) e ``install_analytics``.
3. Ciclo de vida: ``on_startup`` (reglas de prioridad, mantenimiento) y ``start_jobs`` /
   ``stop_jobs`` (sondeo de Google, mantenimiento y analítica) con apagado limpio.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger
from fastapi import FastAPI

from app.analytics.runtime import AnalyticsRuntime
from app.analytics.simulator import SimulatedMetricsSource
from app.analytics.wiring import install_analytics
from app.api import composio as composio_api
from app.api import confirmation as confirmation_api
from app.api import drive as drive_api
from app.api import master_document as master_document_api
from app.api import music as music_api
from app.api import oauth_google as oauth_google_api
from app.api import priority_rules as priority_rules_api
from app.approvals.runtime import ApprovalRuntime
from app.approvals.wiring import install_approvals
from app.automation.engine import AutomationEngine
from app.confirmation.service import CodeSink, ConfirmationService, console_sink
from app.core.http import SafeHttpClient
from app.core.secrets import SecretStore
from app.fuentes.runtime import FuentesRuntime, install_fuentes, register_fuentes_jobs
from app.integrations.base import PublisherPort
from app.integrations.composio.metrics import ComposioMetricsSource
from app.integrations.composio.publisher import build_composio_publishers
from app.integrations.composio.runtime import ComposioRuntime, install_composio
from app.integrations.google.runtime import GoogleRuntime, install_google
from app.media.adapter import MediaAdapter
from app.media.music import MusicProcessor
from app.media.toolpin import IntegrityEvent, add_integrity_listener
from app.media.workdir import WorkDir, sweep_orphans
from app.models.enums import NotificationLevel, Platform
from app.music.library import MusicLibrary
from app.music.mixing import BackgroundMusic
from app.planning.ports import MediaAdapterPort
from app.planning.runtime import PlanningRuntime
from app.planning.wiring import install_planning
from app.services.assisted_approvals_adapter import ApprovalsAssistedAdapter, job_is_approved
from app.services.assisted_package_service import AssistedPackageService
from app.services.campaign_service import CampaignService
from app.services.drive_poller import register_google_jobs
from app.services.google_reauth_notice import (
    google_needs_reconnect,
    notify_if_google_needs_reconnect,
)
from app.services.notification_service import create_notification_once
from app.services.priority_adjustment import PriorityAdjuster
from app.wiring.adapters import (
    ComposioMetricsAdapter,
    DriveMediaSource,
    ModeAwareMetricsSource,
    RegisteringAdapter,
    SyncCampaignFolders,
    db_facts_provider,
)
from app.wiring.assisted import AssistedPublisher
from app.wiring.media_store import DEFAULT_TTL, AdaptedMediaStore

logger = logging.getLogger(__name__)

MAINTENANCE_JOB_ID = "integracion-mantenimiento"
FFMPEG_CHANGED_TITLE = (
    "FFmpeg cambió: vuelva a ejecutar install.ps1 para registrar la nueva versión"
)
MAINTENANCE_MINUTES = 30
SOURCES_MAX_AGE = timedelta(hours=2)


@dataclass
class WiringOptions:
    """Puntos de sustitución (pruebas) y opciones de la integración."""

    google_http: Callable[[], SafeHttpClient] | None = None
    google_thumb_http: Callable[[], SafeHttpClient] | None = None
    composio_http: Callable[[float], SafeHttpClient] | None = None
    composio_upload_http: Callable[[], SafeHttpClient] | None = None
    sleep: Callable[[float], Awaitable[None]] | None = None
    #: Entrega del código de confirmación (por omisión, la consola del lanzador).
    code_sink: CodeSink = console_sink
    #: Sustituye al ``MediaAdapter`` real (pruebas sin FFmpeg).
    media_adapter: MediaAdapterPort | None = None
    media_ttl: timedelta = DEFAULT_TTL
    #: ``False`` no arranca los schedulers propios (el sondeo de Google, mantenimiento, analítica).
    start_jobs: bool = True
    #: Etapa 2: la instancia de un cliente usa el código de confirmación de la plataforma.
    shared_confirmation: ConfirmationService | None = None


class Wiring:
    def __init__(
        self, app: FastAPI, secret_store: SecretStore, options: WiringOptions | None = None
    ) -> None:
        self.app = app
        self.secret_store = secret_store
        self.options = options or WiringOptions()
        self.confirmation: ConfirmationService
        self.media_store: AdaptedMediaStore
        self.composio: ComposioRuntime
        self.google: GoogleRuntime
        self.package_service: AssistedPackageService
        self.fuentes: FuentesRuntime | None = None
        self.scheduler: BackgroundScheduler | None = None
        self._remove_integrity_listener: Callable[[], None] | None = None
        self._sources: WorkDir | None = None

    # ------------------------------------------------------------------ 1. antes del motor
    def install_early(self) -> dict[Platform, PublisherPort]:
        app = self.app
        opts = self.options
        settings = app.state.settings
        self.confirmation = opts.shared_confirmation or ConfirmationService(
            app.state.clock,
            opts.code_sink,
            session_factory=app.state.session_factory,
            audit_key_provider=lambda: getattr(app.state, "audit_key", None),
        )
        app.state.confirmation = self.confirmation
        self._remove_integrity_listener = add_integrity_listener(self._on_ffmpeg_integrity)
        self.media_store = AdaptedMediaStore(
            settings.data_dir / "adaptadas",
            app.state.clock,
            app.state.session_factory,
            ttl=opts.media_ttl,
        )
        app.state.media_store = self.media_store

        def real_mode(platform: Platform | None) -> bool:
            engine: AutomationEngine = app.state.automation
            return engine.config.real_mode(platform)

        def pause_platform(platform: Platform, reason: str) -> None:
            engine: AutomationEngine = app.state.automation
            engine.pause.pause(reason=reason, platform=platform, actor="sistema", automatic=True)

        self.composio = install_composio(
            app,
            secret_store=self.secret_store,
            http_factory=opts.composio_http,
            upload_http_factory=opts.composio_upload_http,
            sleep=opts.sleep,
            real_mode=real_mode,
            pause_platform=pause_platform,
            media=self.media_store,
        )
        self.google = install_google(
            app,
            secret_store=self.secret_store,
            settings=settings,
            http_factory=opts.google_http,
            thumb_http_factory=opts.google_thumb_http,
            sleep=opts.sleep,
        )
        self.package_service = AssistedPackageService(
            self.google, is_approved=job_is_approved(app.state.session_factory)
        )
        publishers: dict[Platform, PublisherPort] = dict(build_composio_publishers(self.composio))
        # WhatsApp y TikTok son asistidos: en modo real el motor cierra el trabajo cuando el
        # paquete ya está en Drive (nunca publica fuera de Drive).
        assisted = AssistedPublisher(self.package_service, app.state.session_factory)
        publishers[Platform.WHATSAPP] = assisted
        publishers[Platform.TIKTOK] = assisted
        return publishers

    # ------------------------------------------------------------------ 2. después del motor
    def install_late(self) -> None:
        app = self.app
        opts = self.options
        settings = app.state.settings
        factory = app.state.session_factory
        for module in (oauth_google_api, drive_api, master_document_api, composio_api):
            app.include_router(module.router)
        app.include_router(oauth_google_api.admin_router)
        app.include_router(confirmation_api.router)
        app.include_router(priority_rules_api.router)

        # P-16: el planificador con todos sus puertos reales.
        self._sources = WorkDir(settings.tmp_dir / "fuentes")
        adapted_dir = WorkDir(self.media_store.root)
        inner: MediaAdapterPort = opts.media_adapter or MediaAdapter(
            adapted_dir, allowed_input_roots=[self._sources.root, adapted_dir.root]
        )
        facts = db_facts_provider(factory)
        install_planning(
            app,
            PlanningRuntime(
                folders=SyncCampaignFolders(self.google),
                media_source=DriveMediaSource(self.google, self._sources),
                adapter=RegisteringAdapter(inner, self.media_store),
                facts_provider=facts,
                google_needs_reconnect=lambda: google_needs_reconnect(self.google.auth),
            ),
        )

        # Música de fondo: biblioteca de canciones del cliente y mezcla con FFmpeg.
        music_processor = MusicProcessor()
        music_library = MusicLibrary(settings.data_dir / "musica", music_processor, app.state.clock)
        music_library.sweep_partials()
        app.state.music_library = music_library
        app.include_router(music_api.router)

        # P-30 / P-32: aprobaciones con paquetes asistidos y copias adaptadas reales.
        install_approvals(
            app,
            ApprovalRuntime(
                media=self.media_store,
                packages=ApprovalsAssistedAdapter(self.package_service, factory),
                confirmation=self.confirmation,
                music=BackgroundMusic(self.media_store, music_library, music_processor),
            ),
        )

        # ADR-025: Fuentes autorizadas (lectura diaria vía ScrapeCreators en Composio).
        self.fuentes = install_fuentes(
            app,
            FuentesRuntime(
                google=self.google,
                composio=self.composio,
                adapter=app.state.planning.adapter,
                media_store=self.media_store,
                workdir=WorkDir(settings.tmp_dir / "fuentes" / "autorizadas"),
            ),
        )

        # P-26: analítica con métricas de Composio (solo en modo real) y restauración con código.
        def real_mode(platform: Platform | None) -> bool:
            engine: AutomationEngine = app.state.automation
            return engine.config.real_mode(platform)

        install_analytics(
            app,
            AnalyticsRuntime(
                metrics_source=ModeAwareMetricsSource(
                    real_mode,
                    ComposioMetricsAdapter(ComposioMetricsSource(self.composio)),
                    SimulatedMetricsSource(),
                ),
                confirmation_verifier=self.confirmation.verifier_for("restaurar_respaldo"),
                confirmation_session_verifier=lambda code, ref: self.confirmation.verify(
                    code, "restaurar_respaldo", session_ref=ref
                ),
            ),
        )

    # ------------------------------------------------------------------ 3. ciclo de vida
    def on_startup(self) -> None:
        """Sincrónico: reglas de prioridad y limpieza (P-17). Nunca impide arrancar."""
        self.run_maintenance()

    def start_jobs(self) -> None:
        if not self.options.start_jobs or self.scheduler is not None:
            return
        scheduler = BackgroundScheduler(timezone="America/Bogota")
        register_google_jobs(scheduler, self.google)  # P-12: Drive, documento maestro, Calendar
        scheduler.add_job(
            self.run_maintenance,
            IntervalTrigger(minutes=MAINTENANCE_MINUTES),
            id=MAINTENANCE_JOB_ID,
            max_instances=1,
            coalesce=True,
            replace_existing=True,
        )
        if self.fuentes is not None:
            register_fuentes_jobs(scheduler, self.fuentes)  # ADR-025
        scheduler.start()
        self.scheduler = scheduler
        analytics: AnalyticsRuntime = self.app.state.analytics
        analytics.start_jobs(self.app)  # P-26

    def _on_ffmpeg_integrity(self, event: IntegrityEvent) -> None:
        """P-02: un fallo de integridad de FFmpeg/FFprobe avisa con una notificación CRÍTICA."""
        try:
            with self.app.state.session_factory() as session:
                create_notification_once(
                    session,
                    self.app.state.clock,
                    level=NotificationLevel.CRITICA,
                    title=FFMPEG_CHANGED_TITLE,
                    message=(
                        f"{event.tool} no superó la verificación ({event.reason}). Mientras no se "
                        "registre la nueva versión no se adaptan videos ni imágenes."
                    ),
                    entity_type="ffmpeg",
                    entity_id=event.tool,
                )
                session.commit()
        except Exception:
            logger.exception("No se pudo crear el aviso de integridad de FFmpeg")

    def stop_jobs(self) -> None:
        remove = self._remove_integrity_listener
        if remove is not None:
            remove()
            self._remove_integrity_listener = None
        analytics: AnalyticsRuntime | None = getattr(self.app.state, "analytics", None)
        if analytics is not None:
            analytics.stop_jobs()
        scheduler, self.scheduler = self.scheduler, None
        if scheduler is not None and scheduler.running:
            scheduler.shutdown(wait=True)

    def run_maintenance(self) -> None:
        """Reglas de prioridad, campañas vencidas y archivos temporales. Cada paso aislado."""
        steps: tuple[tuple[str, Callable[[], Any]], ...] = (
            ("reglas de prioridad", self._ensure_rules),
            ("campañas vencidas", self._finalize_campaigns),
            ("copias adaptadas caducadas", self.media_store.sweep),
            ("paquetes asistidos obsoletos", self.package_service.retire_all_stale_if_connected),
            ("temporales", self._sweep_temp),
            ("aviso de reconexión de Google", self._notify_google_reauth),
        )
        for name, step in steps:
            try:
                step()
            except Exception:
                logger.exception("Mantenimiento: falló el paso «%s»", name)

    def _notify_google_reauth(self) -> None:
        app = self.app
        notify_if_google_needs_reconnect(
            self.google.auth, app.state.session_factory, app.state.clock
        )

    def _ensure_rules(self) -> None:
        app = self.app
        with app.state.session_factory() as session:
            PriorityAdjuster(
                session, app.state.clock, audit_key=getattr(app.state, "audit_key", None)
            ).ensure_rules()

    def _finalize_campaigns(self) -> None:
        app = self.app
        with app.state.session_factory() as session:
            CampaignService(
                session, app.state.clock, audit_key=getattr(app.state, "audit_key", None)
            ).finalize_expired()

    def _sweep_temp(self) -> None:
        # Los temporales se miden con el reloj real: es el de las fechas de los archivos.
        if self._sources is not None:
            sweep_orphans(self._sources.root, max_age=SOURCES_MAX_AGE)
        sweep_orphans(self.media_store.root, max_age=timedelta(hours=24))
        if self.fuentes is not None:
            sweep_orphans(self.fuentes.workdir.root, max_age=SOURCES_MAX_AGE)
        sweep_orphans(Path(self.google.work_base), max_age=SOURCES_MAX_AGE)
