"""Montaje del módulo en la app: ``FuentesRuntime``, ``install_fuentes`` y los jobs.

``install_fuentes(app, runtime)`` construye los componentes con lo que ya existe en ``app.state``
(motor, fábrica de sesiones, reloj, servicio de IA, planificador) y deja el runtime en
``app.state.fuentes_runtime``. ``register_fuentes_jobs(scheduler, runtime)`` programa la lectura
diaria; con ``start_jobs=False`` no se programa nada.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from fastapi import FastAPI, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.clock import to_local
from app.core.errors import AppError
from app.core.http import SafeHttpClient
from app.fuentes import constants as k
from app.fuentes.budget import ReadBudget
from app.fuentes.copywriter import CopyWriter
from app.fuentes.downloader import MediaDownloader, default_http_factory
from app.fuentes.drive_store import SourceDriveStore
from app.fuentes.pipeline import MediaValidator, PiecePipeline
from app.fuentes.provider import ScrapeCreatorsReader
from app.fuentes.repository import FuentesRepository, load_config
from app.fuentes.runner import FuentesRunner
from app.fuentes.service import FuenteService
from app.fuentes.status import ConnectionStatus
from app.integrations.composio.runtime import ComposioRuntime, run_sync
from app.integrations.google.runtime import GoogleRuntime
from app.media.inspector import MediaInspector
from app.media.workdir import WorkDir
from app.models.fuentes import FuenteLectura
from app.planning.ports import MediaAdapterPort
from app.wiring.media_store import AdaptedMediaStore

logger = logging.getLogger(__name__)

MISFIRE_GRACE_SECONDS = 6 * 3600
CATCH_UP_MINUTES = 5


class FuentesNotInstalledError(AppError):
    status_code = 503
    code = "fuentes_no_instaladas"
    message = "El módulo de fuentes autorizadas no está activado en esta instalación."


@dataclass
class FuentesRuntime:
    google: GoogleRuntime
    composio: ComposioRuntime
    adapter: MediaAdapterPort
    media_store: AdaptedMediaStore
    workdir: WorkDir
    #: Sustituciones de prueba (sin red ni FFmpeg).
    http_factory: Callable[[], SafeHttpClient] = default_http_factory
    validator: MediaValidator | None = None
    launcher: Callable[[int], None] | None = None
    scheduler: BackgroundScheduler | None = None
    reader: ScrapeCreatorsReader = field(init=False)
    drive: SourceDriveStore = field(init=False)
    status: ConnectionStatus = field(init=False)
    budget: ReadBudget = field(init=False)
    service: FuenteService = field(init=False)
    pipeline: PiecePipeline = field(init=False)
    runner: FuentesRunner = field(init=False)
    app: FastAPI = field(init=False)
    _manual_seq: int = field(default=0, init=False)
    _manual_pending: set[int] = field(default_factory=set, init=False)
    _pending_lock: threading.Lock = field(default_factory=threading.Lock, init=False)

    # ------------------------------------------------------------------ montaje
    def bind(self, app: FastAPI) -> None:
        self.app = app
        factory = app.state.session_factory
        clock = app.state.clock
        engine = app.state.automation
        self.reader = ScrapeCreatorsReader(self.composio)
        self.drive = SourceDriveStore(self.google)
        self.status = ConnectionStatus(
            self.reader.discover, self.drive.drive_ready, clock, run_sync
        )
        self.budget = ReadBudget(factory, clock)
        audit_key = lambda: getattr(app.state, "audit_key", None)  # noqa: E731
        self.service = FuenteService(factory, clock, lambda: engine.approvals, audit_key)
        copywriter = CopyWriter(
            lambda session: app.state.copy_service_factory(session),
            lambda: app.state.planning.facts_provider(),
        )
        self.pipeline = PiecePipeline(
            factory=factory,
            clock=clock,
            downloader=MediaDownloader(self.workdir, self.http_factory),
            validator=self.validator or MediaInspector(allowed_roots=[self.workdir.root]),
            adapter=lambda: self.adapter,
            media_store=self.media_store,
            drive_store=self.drive,
            copywriter=copywriter,
            queue=lambda: engine.queue,
            schedule=engine.config.schedule,
            limits=engine.config.limits,
            real_mode=engine.config.real_mode,
            audit_key_provider=audit_key,
        )
        self.runner = FuentesRunner(
            factory=factory,
            clock=clock,
            reader=self.reader,
            status=self.status,
            budget=self.budget,
            pipeline=self.pipeline,
            service=self.service,
            run=run_sync,
            automation_paused=lambda: (
                bool(getattr(app.state, "automation_paused", False))
                or engine.pause.check(None).paused
            ),
        )

    # ------------------------------------------------------------------ «Leer ahora»
    def launch_manual(self, fuente_id: int) -> bool:
        """Programa una lectura manual (``DateTrigger``) o, sin scheduler, la lanza en un hilo."""
        with self._pending_lock:  # alta atómica: dos POST a la vez no programan dos lecturas
            if fuente_id in self._manual_pending:
                return False
            self._manual_pending.add(fuente_id)
        try:
            return self._schedule_manual(fuente_id)
        except BaseException:
            # Si el alta falla se libera la marca; si no, la fuente daría 409 hasta reiniciar.
            self.manual_done(fuente_id)
            raise

    def _schedule_manual(self, fuente_id: int) -> bool:
        if self.launcher is not None:
            self.launcher(fuente_id)
            return True
        scheduler = self.scheduler
        if scheduler is not None and scheduler.running:
            self._manual_seq += 1
            scheduler.add_job(
                self._run_manual,
                DateTrigger(run_date=self.app.state.clock.now() + timedelta(seconds=1)),
                args=[fuente_id],
                id=f"{k.JOB_NOW_PREFIX}{fuente_id}-{self._manual_seq}",
                max_instances=1,
                misfire_grace_time=MISFIRE_GRACE_SECONDS,
                replace_existing=True,
            )
            return True
        threading.Thread(target=self._run_manual, args=(fuente_id,), daemon=True).start()
        return True

    def _run_manual(self, fuente_id: int) -> None:
        try:
            self.runner.run_manual(fuente_id)
        finally:
            self.manual_done(fuente_id)

    def manual_done(self, fuente_id: int) -> None:
        with self._pending_lock:
            self._manual_pending.discard(fuente_id)

    def manual_pending(self, fuente_id: int) -> bool:
        """¿Hay ya una lectura manual de esta fuente programada o en marcha?"""
        with self._pending_lock:
            if fuente_id in self._manual_pending:
                return True
        scheduler = self.scheduler
        prefix = f"{k.JOB_NOW_PREFIX}{fuente_id}-"
        return scheduler is not None and any(j.id.startswith(prefix) for j in scheduler.get_jobs())

    def read_today(self, session: Session) -> bool:
        """¿Ya hubo una lectura programada hoy (hora de Bogotá)?"""
        local = to_local(self.app.state.clock.now())
        start = local.replace(hour=0, minute=0, second=0, microsecond=0)
        count = session.scalar(
            select(func.count())
            .select_from(FuenteLectura)
            .where(FuenteLectura.origen == k.READ_PROGRAMMED, FuenteLectura.iniciada_en >= start)
        )
        return bool(count)


def install_fuentes(app: FastAPI, runtime: FuentesRuntime) -> FuentesRuntime:
    """Construye el runtime y registra el router de ``/api/fuentes``."""
    from app.api import fuentes as fuentes_api

    runtime.bind(app)
    app.state.fuentes_runtime = runtime
    app.include_router(fuentes_api.router)
    return runtime


def get_fuentes_runtime(request: Request) -> FuentesRuntime:
    runtime = getattr(request.app.state, "fuentes_runtime", None)
    if not isinstance(runtime, FuentesRuntime):
        raise FuentesNotInstalledError()
    return runtime


def register_fuentes_jobs(scheduler: BackgroundScheduler, runtime: FuentesRuntime) -> None:
    """Lectura diaria (06:30 Bogotá, con jitter) y, al arrancar, una lectura a los 5 min si hoy
    todavía no hubo ninguna."""
    runtime.scheduler = scheduler
    with runtime.app.state.session_factory() as session:
        config = load_config(session)
        has_sources = bool(FuentesRepository(session).active_sources())
        done_today = runtime.read_today(session)
    hour, minute = (int(part) for part in config.hora_lectura.split(":"))
    scheduler.add_job(
        runtime.runner.run_daily,
        CronTrigger(hour=hour, minute=minute, jitter=600, timezone="America/Bogota"),
        id=k.JOB_DAILY_ID,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=MISFIRE_GRACE_SECONDS,
        replace_existing=True,
    )
    if has_sources and not done_today:
        scheduler.add_job(
            runtime.runner.run_daily,
            DateTrigger(
                run_date=runtime.app.state.clock.now() + timedelta(minutes=CATCH_UP_MINUTES)
            ),
            id=f"{k.JOB_DAILY_ID}-arranque",
            max_instances=1,
            misfire_grace_time=MISFIRE_GRACE_SECONDS,
            replace_existing=True,
        )
