"""Trabajos periódicos de la Fase 9, expuestos como funciones para registrar en un scheduler.

* ``run_metrics_job``: lee las métricas de las publicaciones recientes (cada 6 horas).
* ``run_reports_job``: genera los informes semanal y mensual que falten (diario, es idempotente).
* ``run_notifications_job``: avisa de fallos, omisiones y cuentas caídas (cada 10 minutos).

Cada función recibe la aplicación, abre sus propias sesiones y NUNCA lanza: un fallo se registra
(sin secretos) y el siguiente disparo lo reintenta.
"""

from __future__ import annotations

import logging
from typing import Any, Final

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from fastapi import FastAPI

from app.analytics.ingest import IngestSummary, MetricsIngestService
from app.core.config import TIMEZONE
from app.reports.service import ReportService
from app.services.notification_events import emit, scan_events

logger = logging.getLogger(__name__)

METRICS_JOB_ID: Final[str] = "analytics-metricas"
REPORTS_JOB_ID: Final[str] = "analytics-informes"
NOTIFICATIONS_JOB_ID: Final[str] = "analytics-notificaciones"


def run_metrics_job(app: FastAPI) -> IngestSummary | None:
    try:
        source = app.state.analytics.metrics_source
        return MetricsIngestService(app.state.session_factory, app.state.clock, source).run()
    except Exception as exc:
        logger.error("Falló el job de métricas", extra={"tipo_error": type(exc).__name__})
        return None


def run_reports_job(app: FastAPI) -> int:
    try:
        with app.state.session_factory() as session:
            audit_key = getattr(app.state, "audit_key", None)
            created = ReportService(
                session, app.state.clock, audit_key=audit_key
            ).generate_missing()
            for item in created:
                if item.tipo == "semanal":
                    emit(
                        session,
                        app.state.clock,
                        "resumen_semanal",
                        entity_type="reports",
                        entity_id=str(item.id),
                    )
            session.commit()
            return len(created)
    except Exception as exc:
        logger.error("Falló el job de informes", extra={"tipo_error": type(exc).__name__})
        return 0


def run_notifications_job(app: FastAPI) -> int:
    try:
        with app.state.session_factory() as session:
            created = scan_events(session, app.state.clock)
            session.commit()
            return created
    except Exception as exc:
        logger.error("Falló el job de notificaciones", extra={"tipo_error": type(exc).__name__})
        return 0


def register_analytics_jobs(scheduler: Any, app: FastAPI) -> list[str]:
    """Registra los tres trabajos en un ``BackgroundScheduler`` de APScheduler existente."""
    common: dict[str, Any] = {
        "max_instances": 1,
        "coalesce": True,
        "replace_existing": True,
        "misfire_grace_time": 600,
    }
    scheduler.add_job(
        run_metrics_job,
        CronTrigger(hour="*/6", minute=15, timezone=TIMEZONE),
        args=[app],
        id=METRICS_JOB_ID,
        **common,
    )
    scheduler.add_job(
        run_reports_job,
        CronTrigger(hour=6, minute=10, timezone=TIMEZONE),
        args=[app],
        id=REPORTS_JOB_ID,
        **common,
    )
    scheduler.add_job(
        run_notifications_job,
        IntervalTrigger(minutes=10),
        args=[app],
        id=NOTIFICATIONS_JOB_ID,
        **common,
    )
    return [METRICS_JOB_ID, REPORTS_JOB_ID, NOTIFICATIONS_JOB_ID]


def start_scheduler(app: FastAPI) -> BackgroundScheduler:
    """Planificador propio de la analítica (independiente del de publicaciones)."""
    scheduler = BackgroundScheduler(timezone=TIMEZONE)
    register_analytics_jobs(scheduler, app)
    scheduler.start()
    # Al arrancar se ponen al día los informes y avisos que hubieran quedado pendientes.
    scheduler.add_job(
        run_reports_job, args=[app], id="analytics-informes-arranque", replace_existing=True
    )
    return scheduler
