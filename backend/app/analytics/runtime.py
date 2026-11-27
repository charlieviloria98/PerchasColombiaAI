"""Estado compartido de la Fase 9 (``app.state.analytics``) y dependencias de los routers."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Annotated, Any

from fastapi import Depends, Request

from app.ai.factory import load_ia_config
from app.ai.ports import TextProvider
from app.analytics.ports import MetricsSource
from app.analytics.simulator import SimulatedMetricsSource
from app.automation.engine import AutomationEngine
from app.backups.service import BackupContext, BackupService
from app.schemas.settings import IaConfig


@dataclass
class AnalyticsRuntime:
    """Puertos enchufables de la Fase 9.

    * ``metrics_source``: por omisión el SIMULADOR; la Fase 8 asigna ``ComposioMetricsSource``.
    * ``confirmation_verifier``: código de 4 dígitos de F7-04; ``None`` hasta que exista.
    * ``scheduler``: planificador propio de los jobs de analítica (ver ``start_jobs``).
    """

    metrics_source: MetricsSource = field(default_factory=SimulatedMetricsSource)
    confirmation_verifier: Callable[[str | None], bool] | None = None
    confirmation_session_verifier: Callable[[str | None, str | None], bool] | None = None
    scheduler: Any = None

    def start_jobs(self, app: Any) -> None:
        from app.analytics.jobs import start_scheduler

        if self.scheduler is None:
            self.scheduler = start_scheduler(app)

    def stop_jobs(self) -> None:
        scheduler, self.scheduler = self.scheduler, None
        if scheduler is not None and scheduler.running:
            scheduler.shutdown(wait=True)


def get_runtime(request: Request) -> AnalyticsRuntime:
    runtime: AnalyticsRuntime = request.app.state.analytics
    return runtime


def get_provider(request: Request) -> TextProvider:
    provider: TextProvider = request.app.state.text_provider
    return provider


def get_ia_config(request: Request) -> Callable[[], IaConfig]:
    app = request.app

    def load() -> IaConfig:
        return load_ia_config(app.state.session_factory, app.state.clock)

    return load


def build_backup_service(request: Request, session_ref: str | None) -> BackupService:
    app = request.app
    settings = app.state.settings
    runtime: AnalyticsRuntime = app.state.analytics
    automation: AutomationEngine | None = getattr(app.state, "automation", None)

    def emergency() -> None:
        app.state.automation_paused = True

    ctx = BackupContext(
        factory=app.state.session_factory,
        clock=app.state.clock,
        db_path=settings.db_path,
        tmp_dir=settings.tmp_dir,
        backups_dir=settings.backups_dir,
        protected_dirs=(settings.logs_dir, settings.run_dir),
        automation=automation,
        audit_key=getattr(app.state, "audit_key", None),
        session_ref=session_ref,
        confirmation_verifier=runtime.confirmation_verifier,
        confirmation_session_verifier=runtime.confirmation_session_verifier,
        dispose_pool=app.state.engine.dispose,
        emergency_pause=emergency,
    )
    return BackupService(ctx)


RuntimeDep = Annotated[AnalyticsRuntime, Depends(get_runtime)]
ProviderDep = Annotated[TextProvider, Depends(get_provider)]
IaConfigDep = Annotated[Callable[[], IaConfig], Depends(get_ia_config)]
