"""Motor de automatización: composición de la cola, el worker, la recuperación y el scheduler.

``AutomationEngine`` es la raíz de composición. El scheduler (APScheduler, America/Bogota) hace
tres cosas: un ``tick`` frecuente que ejecuta la cola, un disparo por cada franja de ``horarios``
que llama al ``ContentPlanner`` (nulo hasta la Fase 6) y el apagado limpio con el servidor.

Aprobación del dueño (ADR-021): mientras ``aprobacion_por_publicacion`` esté activa, el disparo de
una franja planifica la franja SIGUIENTE (con anticipación) para que el dueño tenga tiempo de
aprobar; cada ``tick`` omite lo que llegó a su hora sin aprobar y devuelve a pendiente lo que
perdió su aprobación. Con el ajuste desactivado se conserva el comportamiento anterior.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy.orm import Session, sessionmaker

from app.automation.approvals import ApprovalManager
from app.automation.breaker import CircuitBreaker
from app.automation.config import ConfigReader
from app.automation.constants import (
    ACTOR_ENGINE,
    CLOCK_BACKWARD_TOLERANCE,
    CLOCK_JUMP_THRESHOLD,
    KEY_HEARTBEAT,
    OVERDUE_GRACE,
    SENTINEL_NAME,
    SLOT_MISFIRE_GRACE_SECONDS,
    WORKER_TICK_SECONDS,
)
from app.automation.db import read_session, write_session
from app.automation.limits import LimitChecker
from app.automation.pause import PauseController, PauseDecision, parse_iso
from app.automation.planner import ContentPlanner, NullContentPlanner
from app.automation.publishers import PublisherRegistry
from app.automation.queue import JobQueue, QueueStats, make_idempotency_key
from app.automation.recovery import RecoveryService, RecoverySummary
from app.automation.retry import Jitter, system_jitter
from app.automation.revalidation import PromotionCampaignRevalidator, Revalidator
from app.automation.slots import SlotCalendar
from app.automation.worker import PublishWorker, WorkResult
from app.core.clock import Clock
from app.core.errors import ConflictError
from app.integrations.base import PublisherPort
from app.integrations.simulator import SimulatorPublisher
from app.models.config_models import Setting
from app.models.enums import NotificationLevel, Platform
from app.services.error_log_service import record_error
from app.services.notification_service import create_notification

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EngineStatus:
    scheduler_running: bool
    pause: PauseDecision
    last_tick_at: datetime | None
    last_error: str | None
    stats: QueueStats | None
    real_mode: bool  # ALGUNA red en real (cinta SIMULADOR)
    real_networks: tuple[str, ...] = ()


class AutomationEngine:
    def __init__(
        self,
        *,
        factory: sessionmaker[Session],
        clock: Clock,
        data_dir: Path | None = None,
        external_pause: Callable[[], bool] | None = None,
        audit_key_provider: Callable[[], bytes | None] = lambda: None,
        simulator: PublisherPort | None = None,
        real_publishers: Mapping[Platform, PublisherPort] | None = None,
        planner: ContentPlanner | None = None,
        revalidators: Sequence[Revalidator] | None = None,
        jitter: Jitter = system_jitter,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.factory = factory
        self.clock = clock
        self._audit_key = audit_key_provider
        self._monotonic = monotonic
        self.config = ConfigReader(factory, clock, audit_key_provider)
        self.queue = JobQueue(
            factory, clock, audit_key_provider, approval_required=self.config.approval_required
        )
        self.approvals = ApprovalManager(
            factory=factory,
            clock=clock,
            queue=self.queue,
            config=self.config,
            audit_key_provider=audit_key_provider,
        )
        sentinel = data_dir / SENTINEL_NAME if data_dir is not None else None
        self.pause = PauseController(
            factory,
            clock,
            sentinel_path=sentinel,
            external_pause=external_pause,
            audit_key_provider=audit_key_provider,
        )
        self.breaker = CircuitBreaker(factory, clock, self.pause, audit_key_provider)
        self.limits = LimitChecker(factory, clock, self.config)
        self.simulator: PublisherPort = simulator or SimulatorPublisher(clock)
        self.publishers = PublisherRegistry(self.simulator, self.config.real_mode, real_publishers)
        self.planner: ContentPlanner = planner or NullContentPlanner()
        self.revalidators: list[Revalidator] = list(
            revalidators if revalidators is not None else [PromotionCampaignRevalidator()]
        )
        self.worker = PublishWorker(
            factory=factory,
            clock=clock,
            queue=self.queue,
            pause=self.pause,
            limits=self.limits,
            breaker=self.breaker,
            publishers=self.publishers,
            revalidators=self.revalidators,
            config=self.config,
            approvals=self.approvals,
            jitter=jitter,
        )
        self.recovery = RecoveryService(
            factory=factory,
            clock=clock,
            queue=self.queue,
            config=self.config,
            limits=self.limits,
            publishers=self.publishers,
            revalidators=self.revalidators,
            audit_key_provider=audit_key_provider,
            approvals=self.approvals,
        )
        self._scheduler: BackgroundScheduler | None = None
        self._last_tick: tuple[datetime, float] | None = None
        self.last_tick_at: datetime | None = None
        self.last_error: str | None = None
        self.last_recovery: RecoverySummary | None = None
        self._backward_alarmed = False

    # ================================================================== ciclo de vida
    def start(self, *, run_scheduler: bool = True) -> RecoverySummary:
        """Recupera lo vencido y arranca el scheduler (apagado limpio con ``shutdown``)."""
        self._check_backward_clock()
        summary = self.recovery.run()
        self.last_recovery = summary
        self._save_heartbeat(self.clock.now())
        if run_scheduler:
            self._start_scheduler()
            self.plan_ahead()
        return summary

    def shutdown(self) -> None:
        scheduler, self._scheduler = self._scheduler, None
        if scheduler is not None and scheduler.running:
            scheduler.shutdown(wait=True)

    @property
    def scheduler_running(self) -> bool:
        scheduler = self._scheduler
        return bool(scheduler is not None and scheduler.running)

    def _start_scheduler(self) -> None:
        calendar = SlotCalendar(self.config.schedule())
        scheduler = BackgroundScheduler(timezone=calendar.config.tz)
        scheduler.add_job(
            self.tick,
            IntervalTrigger(seconds=WORKER_TICK_SECONDS),
            id="tick",
            max_instances=1,
            coalesce=True,
            replace_existing=True,
        )
        self._scheduler = scheduler
        self._add_slot_jobs(calendar)
        scheduler.start()

    def _add_slot_jobs(self, calendar: SlotCalendar) -> None:
        scheduler = self._scheduler
        if scheduler is None:
            return
        for slot_time in calendar.config.times():
            scheduler.add_job(
                self.slot_tick,
                CronTrigger(
                    hour=slot_time.hour, minute=slot_time.minute, timezone=calendar.config.tz
                ),
                id=f"slot-{slot_time:%H:%M}",
                max_instances=1,
                coalesce=True,
                misfire_grace_time=SLOT_MISFIRE_GRACE_SECONDS,
                replace_existing=True,
            )

    def reload_schedule(self) -> None:
        """Vuelve a leer ``horarios`` y reprograma los disparos de franja (tras PUT /schedule)."""
        scheduler = self._scheduler
        if scheduler is None:
            return
        for job in scheduler.get_jobs():
            if str(job.id).startswith("slot-"):
                scheduler.remove_job(job.id)
        self._add_slot_jobs(SlotCalendar(self.config.schedule()))

    def scheduled_slot_ids(self) -> list[str]:
        scheduler = self._scheduler
        if scheduler is None:
            return []
        return sorted(str(j.id) for j in scheduler.get_jobs() if str(j.id).startswith("slot-"))

    # ================================================================== ticks
    def tick(self) -> list[WorkResult]:
        """Latido: detecta saltos de reloj y ejecuta la cola. Nunca lanza."""
        now = self.clock.now()
        try:
            self._detect_clock_jump(now)
            self._save_heartbeat(now)
            self._sweep_approvals()
            results = self.worker.run_pending()
            self.last_tick_at = now
            self.last_error = None
            return results
        except Exception as exc:
            logger.exception("Falló un ciclo del motor")
            self.last_error = type(exc).__name__
            return []

    def _sweep_approvals(self) -> None:
        """ADR-021: devuelve a pendiente lo que perdió su aprobación y omite lo vencido sin aprobar.

        Un fallo aquí nunca frena la cola: el worker tiene su propia puerta de aprobación.
        """
        for sweep in (self.approvals.enforce, self.approvals.expire_overdue):
            try:
                sweep()
            except Exception:
                logger.exception("Falló el barrido de aprobaciones")

    def current_slot(self, now: datetime) -> datetime | None:
        """Franja vigente (la última ``<= now`` dentro de la tolerancia del disparo)."""
        calendar = SlotCalendar(self.config.schedule())
        today = calendar.local_day(now)
        best: datetime | None = None
        for slot in calendar.slots_on(today):
            if slot <= now and now - slot <= timedelta(seconds=SLOT_MISFIRE_GRACE_SECONDS):
                best = slot
        return best

    def slot_tick(self, slot: datetime | None = None) -> int:
        """Disparo de una franja: pide al planificador y encola con clave idempotente.

        Con la aprobación del dueño activa (ADR-021) planifica la franja SIGUIENTE a la que
        disparó, para que el dueño pueda aprobar antes de su hora.
        """
        now = self.clock.now()
        try:
            slot = slot or self.current_slot(now)
            if slot is None:
                return 0
            if self.pause.check(None).paused:
                logger.info("Franja omitida: el motor está en pausa")
                return 0
            if self.config.approval_required():
                slot = SlotCalendar(self.config.schedule()).next_slot_after(slot)
            return self._plan_slot(slot)
        except Exception:
            logger.exception("Falló la planificación de la franja")
            self.last_error = "PlanificacionFallida"
            return 0

    def plan_ahead(self) -> int:
        """Al arrancar: planifica la próxima franja (solo con la aprobación activa).

        Sin esto, tras un arranque a media tarde la franja siguiente no tendría nada por aprobar
        hasta el próximo disparo. Es idempotente: el planificador devuelve lo ya planificado.
        """
        try:
            if not self.config.approval_required() or self.pause.check(None).paused:
                return 0
            now = self.clock.now()
            return self._plan_slot(SlotCalendar(self.config.schedule()).next_slot_after(now))
        except Exception:
            logger.exception("Falló la planificación anticipada")
            self.last_error = "PlanificacionFallida"
            return 0

    def _plan_slot(self, slot: datetime) -> int:
        enqueued = 0
        for item in self.planner.plan_for_slot(slot):
            key = make_idempotency_key(item.post_id, item.platform, SlotCalendar.slot_key(slot))
            try:
                _, created = self.queue.enqueue(
                    idempotency_key=key, run_at=slot, post_target_id=item.post_target_id
                )
            except ConflictError:  # destino ya publicado: no se vuelve a encolar (A-01)
                continue
            enqueued += 1 if created else 0
        return enqueued

    # ================================================================== reloj
    def _save_heartbeat(self, now: datetime) -> None:
        with write_session(self.factory) as session:
            row = session.get(Setting, KEY_HEARTBEAT)
            # M-01: marca de agua monotónica (el reloj retrocedido no la baja nunca).
            previous = (
                parse_iso(row.value.get("watermark"))
                if row and isinstance(row.value, dict)
                else None
            )
            value = {"at": now.isoformat(), "watermark": max(now, previous or now).isoformat()}
            if row is None:
                session.add(Setting(key=KEY_HEARTBEAT, value=value, description="Último latido"))
            else:
                row.value = value

    def _check_backward_clock(self) -> None:
        """Al arrancar: si el reloj está ANTES del último latido, algo cambió el reloj."""
        try:
            with read_session(self.factory) as session:
                row = session.get(Setting, KEY_HEARTBEAT)
                saved = (
                    parse_iso(row.value.get("at")) if row and isinstance(row.value, dict) else None
                )
        except Exception:
            return
        now = self.clock.now()
        if saved is not None and saved - now > CLOCK_BACKWARD_TOLERANCE:
            self._clock_alarm(
                f"el reloj del equipo está {int((saved - now).total_seconds() // 60)} minutos "
                "atrasado respecto al último latido guardado"
            )

    def _watermark(self) -> datetime | None:
        try:
            with read_session(self.factory) as session:
                row = session.get(Setting, KEY_HEARTBEAT)
                if row is not None and isinstance(row.value, dict):
                    return parse_iso(row.value.get("watermark"))
        except Exception:
            return None
        return None

    def _detect_clock_jump(self, now: datetime) -> None:
        mark = self._watermark()
        if mark is not None and mark - now > CLOCK_BACKWARD_TOLERANCE:
            # M-01: retroceso acumulado respecto a la marca de agua, aunque cada salto sea
            # menor que el umbral. Se avisa una sola vez por episodio.
            if not self._backward_alarmed:
                self._backward_alarmed = True
                minutes = int((mark - now).total_seconds() // 60)
                self._clock_alarm(f"el reloj del equipo retrocedió {minutes} minutos")
        else:
            self._backward_alarmed = False
        mono = self._monotonic()
        previous = self._last_tick
        self._last_tick = (now, mono)
        if previous is None:
            return
        drift = (now - previous[0]) - timedelta(seconds=mono - previous[1])
        if abs(drift) > CLOCK_JUMP_THRESHOLD:
            hours = int(abs(drift).total_seconds() // 3600)
            self._clock_alarm(f"el reloj del equipo saltó unas {hours} horas de golpe")

    def _clock_alarm(self, what: str) -> None:
        """Salto de reloj (T-41, F2-03): pausa global automática y notificación."""
        with write_session(self.factory) as session:
            self.pause.apply_pause(
                session,
                reason=f"salto de reloj: {what}",
                actor=ACTOR_ENGINE,
                automatic=True,
            )
            create_notification(
                session,
                self.clock,
                level=NotificationLevel.CRITICA,
                title="Automatización en pausa por un cambio de reloj",
                message=(
                    f"Se pausó la publicación porque {what}. Revise la fecha y hora de Windows y "
                    "reanude desde el panel cuando estén correctas."
                ),
                entity_type="automation",
                entity_id="reloj",
            )
            record_error(
                session,
                self.clock,
                source="motor",
                code="salto_de_reloj",
                que_paso=f"El motor se pausó porque {what}.",
                que_hacer="Revise la fecha y la hora de Windows y reanude la automatización.",
                gravedad="alta",
            )

    # ================================================================== estado
    def status(self) -> EngineStatus:
        try:
            stats: QueueStats | None = self.queue.stats(OVERDUE_GRACE)
        except Exception:
            stats = None
        state = self.config.real_state()
        real_nets = tuple(n for n, entry in state.items() if entry["activo"])
        return EngineStatus(
            scheduler_running=self.scheduler_running,
            pause=self.pause.check(None),
            last_tick_at=self.last_tick_at,
            last_error=self.last_error if stats is not None else "BaseDeDatosNoDisponible",
            stats=stats,
            real_mode=bool(real_nets),
            real_networks=real_nets,
        )
