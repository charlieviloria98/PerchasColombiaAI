"""Enchufe de la Fase 6 en ``create_app``: routers, planificador y puertos.

En ``main.py`` basta UNA llamada, después de crear ``app.state.automation`` y
``app.state.copy_service_factory`` y antes de ``register_error_handlers``::

    from app.planning.wiring import install_planning
    install_planning(app)

Los puertos (Drive, procesador multimedia, datos autorizados) se asignan después sobre
``app.state.planning`` y el planificador los lee en cada franja (no se copian al instalar).
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, FastAPI
from sqlalchemy.orm import Session

from app.ai.models import AuthorizedFacts
from app.api import budget, calendar, campaigns, manual_posts, priorities
from app.automation.engine import AutomationEngine
from app.media.results import AdaptationResult
from app.planning.empty_slot_notice import EmptySlotNotifier
from app.planning.planner import DeterministicContentPlanner
from app.planning.ports import CopyPort
from app.planning.runtime import PlanningRuntime


class _LiveSource:
    def __init__(self, runtime: PlanningRuntime) -> None:
        self._runtime = runtime

    def fetch(self, drive_file_id: str) -> Path | None:
        return self._runtime.media_source.fetch(drive_file_id)


class _LiveAdapter:
    def __init__(self, runtime: PlanningRuntime) -> None:
        self._runtime = runtime

    def adapt(
        self, source: Path, profile: str, *, original_name: str | None = None
    ) -> AdaptationResult:
        return self._runtime.adapter.adapt(source, profile, original_name=original_name)


def _route_prefix(route: object) -> str:
    """Ruta o prefijo de una entrada de ``app.router.routes`` (FastAPI envuelve los routers)."""
    inner = getattr(route, "original_router", None)
    if inner is not None:
        return str(getattr(inner, "prefix", ""))
    return str(getattr(route, "path", ""))


def _include_before_settings(app: FastAPI, router: APIRouter) -> None:
    """Registra ``router`` delante de la ruta genérica ``/api/settings/{clave}``."""
    before = len(app.router.routes)
    app.include_router(router)
    added = app.router.routes[before:]
    del app.router.routes[before:]
    position = next(
        (
            i
            for i, route in enumerate(app.router.routes)
            if _route_prefix(route).startswith("/api/settings")
        ),
        len(app.router.routes),
    )
    app.router.routes[position:position] = added


def build_planner(app: FastAPI, runtime: PlanningRuntime) -> DeterministicContentPlanner:
    engine: AutomationEngine = app.state.automation

    def copy_factory(session: Session) -> CopyPort:
        factory = app.state.copy_service_factory
        service: CopyPort = factory(session)
        return service

    def facts() -> AuthorizedFacts:
        return runtime.facts_provider()

    return DeterministicContentPlanner(
        factory=app.state.session_factory,
        clock=app.state.clock,
        adapter=_LiveAdapter(runtime),
        copy_factory=copy_factory,
        media_source=_LiveSource(runtime),
        facts_provider=facts,
        enqueuer=engine.queue,
        max_per_day=lambda: engine.config.limits().max_contenidos_dia,
        real_mode=engine.config.real_mode,
        audit_key_provider=lambda: getattr(app.state, "audit_key", None),
        on_empty_slot=EmptySlotNotifier(
            app.state.session_factory,
            app.state.clock,
            google_needs_reconnect=lambda: runtime.google_needs_reconnect(),
        ),
    )


def install_planning(
    app: FastAPI, runtime: PlanningRuntime | None = None, *, install_planner: bool = True
) -> PlanningRuntime:
    """Registra los routers de la Fase 6 y el ``DeterministicContentPlanner`` en el motor."""
    runtime = runtime or PlanningRuntime()
    app.state.planning = runtime
    _include_before_settings(app, budget.router)
    app.include_router(campaigns.router)
    app.include_router(priorities.router)
    app.include_router(calendar.router)
    app.include_router(manual_posts.router)
    if install_planner:
        engine: AutomationEngine = app.state.automation
        engine.planner = build_planner(app, runtime)
    return runtime
