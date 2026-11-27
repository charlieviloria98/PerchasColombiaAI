"""Enchufe de la Fase 9 en ``create_app``: routers, puerto de métricas y jobs.

En ``main.py`` basta UNA llamada, después de ``install_planning(app)`` (o, si no se usa, después
de crear ``app.state.automation`` y ``app.state.text_provider``) y antes de
``register_error_handlers``::

    from app.analytics.wiring import install_analytics
    install_analytics(app)

Jobs periódicos (métricas cada 6 h, informes a diario, avisos cada 10 min), dos opciones:

* en el ``lifespan``, junto a ``app.state.automation.start``:
  ``app.state.analytics.start_jobs(app)`` y, al apagar, ``app.state.analytics.stop_jobs()``; o
* sobre un ``BackgroundScheduler`` existente: ``register_analytics_jobs(scheduler, app)``.

Puertos que se asignan después sobre ``app.state.analytics`` (se leen en cada uso):
``metrics_source`` (``ComposioMetricsSource`` de la Fase 8) y ``confirmation_verifier`` (F7-04).
"""

from __future__ import annotations

from fastapi import FastAPI

from app.analytics.jobs import register_analytics_jobs
from app.analytics.runtime import AnalyticsRuntime
from app.api import analytics, backups, competitors, notifications, reports
from app.planning.wiring import _include_before_settings

__all__ = ["AnalyticsRuntime", "install_analytics", "register_analytics_jobs"]


def install_analytics(app: FastAPI, runtime: AnalyticsRuntime | None = None) -> AnalyticsRuntime:
    """Registra los routers de la Fase 9 y deja ``app.state.analytics``."""
    runtime = runtime or AnalyticsRuntime()
    app.state.analytics = runtime
    # /api/settings/notifications debe ir ANTES de la ruta genérica /api/settings/{clave}.
    _include_before_settings(app, notifications.settings_router)
    app.include_router(notifications.router)
    app.include_router(analytics.router)
    app.include_router(reports.router)
    app.include_router(competitors.router)
    app.include_router(backups.router)
    return runtime
