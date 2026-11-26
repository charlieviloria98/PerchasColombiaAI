"""Trabajo periódico de Google para el scheduler: Drive (cambios), documento maestro y Calendar.

No hay webhooks (no hay URL pública): se SONDEA. ``register_google_jobs`` añade un solo trabajo
al ``BackgroundScheduler`` existente (``max_instances=1``, ``coalesce=True``). Cada paso es
independiente: si uno falla, los demás se ejecutan y el error se registra sin tumbar el motor.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Final

from apscheduler.schedulers.base import BaseScheduler
from apscheduler.triggers.interval import IntervalTrigger

from app.integrations.google.runtime import GoogleRuntime
from app.services.calendar_sync import CalendarSyncService
from app.services.drive_sync import DriveSyncService
from app.services.master_doc_service import MasterDocService

logger = logging.getLogger(__name__)

JOB_ID: Final[str] = "google-poll"
DEFAULT_INTERVAL_MINUTES: Final[int] = 10


@dataclass
class PollSummary:
    drive: bool = False
    master_doc: bool = False
    calendar: bool = False


class GooglePoller:
    def __init__(self, runtime: GoogleRuntime) -> None:
        self._drive = DriveSyncService(runtime)
        self._master = MasterDocService(runtime)
        self._calendar = CalendarSyncService(runtime)

    def run_once(self) -> PollSummary:
        """Ejecuta los tres pasos. Nunca lanza (los servicios ya capturan sus errores)."""
        summary = PollSummary()
        steps: tuple[tuple[str, Any], ...] = (
            ("drive", self._drive.run_poll_job),
            ("master_doc", self._master.run_job),
            ("calendar", self._calendar.run_job),
        )
        for name, step in steps:
            try:
                setattr(summary, name, step() is not None)
            except Exception:
                logger.exception("Google: falló el paso %s del sondeo", name)
        return summary


def register_google_jobs(
    scheduler: BaseScheduler,
    runtime: GoogleRuntime,
    *,
    interval_minutes: int = DEFAULT_INTERVAL_MINUTES,
) -> GooglePoller:
    """Registra el sondeo periódico en el scheduler y devuelve el ``GooglePoller``."""
    poller = GooglePoller(runtime)
    scheduler.add_job(
        poller.run_once,
        IntervalTrigger(minutes=interval_minutes),
        id=JOB_ID,
        max_instances=1,
        coalesce=True,
        replace_existing=True,
    )
    return poller
