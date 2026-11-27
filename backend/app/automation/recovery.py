"""Recuperación al arrancar (sección 12 del prompt, T-41, F2-07).

Tras un apagado (horas o días) el motor NO publica todo lo atrasado de golpe. Para cada trabajo
vencido, en este orden:

1. se liberan los bloqueos vencidos (``PROCESANDO`` huérfano -> ``REPROGRAMADO`` a verificar);
2. se comprueba con ``get_status`` si ya se publicó  -> PUBLICADO (nunca se republica);
3. se evalúa la vigencia (promoción o campaña caducada)  -> OMITIDO con motivo;
4. si está demasiado atrasado para tener sentido (> 48 h)  -> OMITIDO con motivo;
5. de los válidos, como máximo ``max_atrasados_al_arrancar`` (tope duro 1) por plataforma sale
   en seguida (el más reciente); el resto se reprograma a las siguientes franjas LIBRES
   respetando los límites diarios, o se omite si no hay hueco en 7 días.

Cada decisión queda en ``job_events`` (encadenado) y en la auditoría, con su motivo.

Aprobación del dueño (ADR-021): ANTES de todo lo anterior, lo que no tenga una aprobación válida
vuelve a ``PENDIENTE_APROBACION`` y, si ya pasó su hora, se omite ("sin aprobación del dueño").
La recuperación nunca aprueba ni publica nada sin aprobación; lo aprobado conserva su aprobación
aunque se reprograme dentro de las reglas anteriores (la huella incluye la franja, no la hora
técnica del reintento).
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.automation.approvals import ApprovalManager, effective_caption, effective_hashtags
from app.automation.config import ConfigReader
from app.automation.constants import (
    ACTOR_ENGINE,
    OVERDUE_GRACE,
    RECOVERY_HORIZON_DAYS,
    RECOVERY_START_DELAY,
    STALE_AFTER,
)
from app.automation.db import read_session, write_session
from app.automation.limits import LimitChecker
from app.automation.publishers import PublisherRegistry
from app.automation.queue import JobQueue, JobSnapshot, LockLostError, snapshot
from app.automation.revalidation import PublishContext, Revalidator, run_revalidators
from app.automation.slots import SlotCalendar
from app.core.audit import AuditService
from app.core.clock import Clock
from app.integrations.base import RemoteState, RemoteStatus
from app.models.enums import JobType, Platform
from app.models.enums import PublishStatus as S
from app.models.publishing import Job, Post, PostTarget

logger = logging.getLogger(__name__)

RECOVERY_WORKER = "recuperacion"


@dataclass(frozen=True)
class RecoveryDecision:
    job_id: str
    platform: Platform | None
    decision: str  # YA_PUBLICADA | OMITIR | PUBLICAR_AHORA | REPROGRAMAR
    reason: str
    new_run_at: datetime | None = None


@dataclass
class RecoverySummary:
    released_locks: int = 0
    overdue: int = 0
    unapproved: int = 0  # devueltas a pendiente de aprobación (ADR-021)
    expired_approvals: int = 0  # pendientes cuya hora llegó sin aprobar -> OMITIDO
    decisions: list[RecoveryDecision] = field(default_factory=list)

    def count(self, decision: str) -> int:
        return sum(1 for d in self.decisions if d.decision == decision)


@dataclass
class _Candidate:
    job: JobSnapshot
    ctx: PublishContext
    needs_verification: bool = False


class RecoveryService:
    def __init__(
        self,
        *,
        factory: sessionmaker[Session],
        clock: Clock,
        queue: JobQueue,
        config: ConfigReader,
        limits: LimitChecker,
        publishers: PublisherRegistry,
        revalidators: Sequence[Revalidator],
        audit_key_provider: Callable[[], bytes | None] = lambda: None,
        approvals: ApprovalManager | None = None,
    ) -> None:
        self._approvals = approvals or ApprovalManager(
            factory=factory,
            clock=clock,
            queue=queue,
            config=config,
            audit_key_provider=audit_key_provider,
        )
        self._factory = factory
        self._clock = clock
        self._queue = queue
        self._config = config
        self._limits = limits
        self._publishers = publishers
        self._revalidators = list(revalidators)
        self._audit_key = audit_key_provider

    # ================================================================== principal
    def run(self) -> RecoverySummary:
        now = self._clock.now()
        summary = RecoverySummary()
        summary.released_locks = len(self._queue.release_expired_locks())
        try:
            summary.unapproved = self._approvals.enforce()
            summary.expired_approvals = len(self._approvals.expire_overdue())
        except Exception:
            logger.exception("Recuperación: falló el barrido de aprobaciones")
        overdue = self._load_overdue(now)
        summary.overdue = len(overdue)

        candidates: list[_Candidate] = []
        for job, ctx, nv in overdue:
            decision = self._evaluate(job, ctx, nv, now)
            if isinstance(decision, RecoveryDecision):
                summary.decisions.append(decision)
            elif decision is not None:
                candidates.append(decision)
        summary.decisions.extend(self._assign(candidates, now))
        self._record_summary(summary)
        return summary

    # ================================================================== carga
    def _load_overdue(self, now: datetime) -> list[tuple[JobSnapshot, PublishContext, bool]]:
        found: list[tuple[JobSnapshot, PublishContext, bool]] = []
        with read_session(self._factory) as session:
            jobs = session.scalars(
                select(Job)
                .where(
                    Job.job_type == JobType.PUBLICAR,
                    Job.status.in_([S.PROGRAMADO, S.REPROGRAMADO]),
                    Job.run_at <= now,
                )
                .order_by(Job.run_at, Job.id)
            ).all()
            for job in jobs:
                snap = snapshot(job)
                needs_verification = bool(snap.engine.get("needs_verification"))
                if not (needs_verification or now - job.run_at >= OVERDUE_GRACE):
                    continue
                ctx = self._context(session, snap)
                if ctx is not None:
                    found.append((snap, ctx, needs_verification))
                else:
                    found.append((snap, _orphan_context(snap), needs_verification))
        return found

    @staticmethod
    def _context(session: Session, job: JobSnapshot) -> PublishContext | None:
        if job.post_target_id is None:
            return None
        target = session.get(PostTarget, job.post_target_id)
        post = session.get(Post, target.post_id) if target is not None else None
        if target is None or post is None:
            return None
        return PublishContext(
            job_id=job.id,
            post_id=post.id,
            target_id=target.id,
            platform=target.platform,
            caption=effective_caption(job.payload, post, target.platform),
            hashtags=effective_hashtags(post, target.platform),
            media_id=post.media_id,
            promotion_id=post.promotion_id,
            campaign_id=post.campaign_id,
            scheduled_for=target.scheduled_for,
        )

    # ================================================================== evaluación
    def _evaluate(
        self, job: JobSnapshot, ctx: PublishContext, needs_verification: bool, now: datetime
    ) -> RecoveryDecision | _Candidate | None:
        if ctx.target_id < 0:
            return self._terminal(
                job,
                ctx,
                S.OMITIDO,
                "OMITIR",
                "El trabajo no tiene un destino de publicación válido.",
            )
        # 1) ¿ya se publicó? (consulta al "remoto"; ante la duda NO se republica)
        status = self._remote_status(job, ctx)
        if status.state is RemoteState.PUBLICADO:
            return self._terminal(
                job,
                ctx,
                S.PUBLICADO,
                "YA_PUBLICADA",
                "La plataforma confirma que ya estaba publicada; no se vuelve a publicar.",
                external_id=status.external_id,
                simulated=status.simulated,
            )
        unknown = status.state is RemoteState.DESCONOCIDO
        overdue = now - job.run_at >= OVERDUE_GRACE
        if not overdue:
            return None  # solo se resolvía la verificación; el worker se encarga del resto
        # 2) vigencia (promoción o campaña caducadas, validadores)
        with read_session(self._factory) as session:
            verdict = run_revalidators(self._revalidators, session, ctx, now)
        if not verdict.ok:
            return self._terminal(job, ctx, S.OMITIDO, "OMITIR", verdict.reason)
        # 3) demasiado atrasada
        age = now - job.run_at
        if age > STALE_AFTER:
            hours = int(age.total_seconds() // 3600)
            return self._terminal(
                job,
                ctx,
                S.OMITIDO,
                "OMITIR",
                f"Estaba programada hace {hours} horas; ya no tiene sentido publicarla.",
            )
        return _Candidate(job, ctx, needs_verification=needs_verification or unknown)

    def _remote_status(self, job: JobSnapshot, ctx: PublishContext) -> RemoteStatus:
        try:
            publisher = self._publishers.resolve(ctx.platform)
            return publisher.get_status(job.idempotency_key, job.engine.get("external_id"))
        except Exception:
            logger.warning(
                "Recuperación: no se pudo consultar el estado remoto", extra={"job": job.id}
            )
            return RemoteStatus(RemoteState.DESCONOCIDO)

    # ================================================================== asignación
    def _assign(self, candidates: list[_Candidate], now: datetime) -> list[RecoveryDecision]:
        if not candidates:
            return []
        limits = self._config.limits()
        calendar = SlotCalendar(self._config.schedule())
        day_posts, day_platform, slot_taken = self._load_load(calendar, now)
        decisions: list[RecoveryDecision] = []

        by_platform: dict[Platform, list[_Candidate]] = defaultdict(list)
        for cand in candidates:
            by_platform[cand.ctx.platform].append(cand)

        immediate_ids: set[str] = set()
        for platform, items in by_platform.items():
            # El más reciente de cada plataforma sale ya (hasta el máximo permitido).
            for cand in sorted(items, key=lambda c: c.job.run_at, reverse=True)[
                : limits.max_atrasados_al_arrancar
            ]:
                if not self._limits.check(cand.ctx.target_id).allowed:
                    continue
                run_at = now + RECOVERY_START_DELAY
                decisions.append(
                    self._reschedule(
                        cand,
                        run_at,
                        "PUBLICAR_AHORA",
                        "Era la publicación atrasada más reciente de la plataforma; sale ahora. "
                        "Las demás se reparten en las siguientes franjas.",
                    )
                )
                immediate_ids.add(cand.job.id)
                today = calendar.local_day(now)
                day_posts[today].add(cand.ctx.post_id)
                day_platform[(platform, today)] += 1

        rest = sorted(
            (c for c in candidates if c.job.id not in immediate_ids), key=lambda c: c.job.run_at
        )
        horizon = now + timedelta(days=RECOVERY_HORIZON_DAYS)
        for cand in rest:
            slot = self._first_free_slot(
                cand,
                calendar,
                now,
                horizon,
                limits.max_por_red_dia,
                limits.max_contenidos_dia,
                day_posts,
                day_platform,
                slot_taken,
            )
            if slot is None:
                decisions.append(
                    self._decide_terminal_omit(
                        cand, "No hay una franja libre en los próximos 7 días; se omite."
                    )
                )
                continue
            day = calendar.local_day(slot)
            day_posts[day].add(cand.ctx.post_id)
            day_platform[(cand.ctx.platform, day)] += 1
            slot_taken.add((cand.ctx.platform, slot))
            decisions.append(
                self._reschedule(
                    cand,
                    slot,
                    "REPROGRAMAR",
                    "Atrasada: se reprograma a la siguiente franja libre respetando los límites.",
                )
            )
        return decisions

    @staticmethod
    def _first_free_slot(
        cand: _Candidate,
        calendar: SlotCalendar,
        now: datetime,
        horizon: datetime,
        max_per_platform: int,
        max_contents: int,
        day_posts: dict[date, set[int]],
        day_platform: dict[tuple[Platform, date], int],
        slot_taken: set[tuple[Platform, datetime]],
    ) -> datetime | None:
        for slot in calendar.iter_slots(now + RECOVERY_START_DELAY):
            if slot > horizon:
                return None
            day = calendar.local_day(slot)
            plat = cand.ctx.platform
            if (plat, slot) in slot_taken:
                continue
            if day_platform[(plat, day)] >= max_per_platform:
                continue
            posts = day_posts[day]
            if cand.ctx.post_id not in posts and len(posts) >= max_contents:
                continue
            return slot
        return None

    def _load_load(
        self, calendar: SlotCalendar, now: datetime
    ) -> tuple[
        dict[date, set[int]], dict[tuple[Platform, date], int], set[tuple[Platform, datetime]]
    ]:
        """Carga ya existente (publicado hoy y trabajos agendados) leída de la BD."""
        day_posts: dict[date, set[int]] = defaultdict(set)
        day_platform: dict[tuple[Platform, date], int] = defaultdict(int)
        slot_taken: set[tuple[Platform, datetime]] = set()
        start, end = calendar.day_bounds(now)
        with read_session(self._factory) as session:
            published = session.execute(
                select(PostTarget.platform, PostTarget.post_id, PostTarget.published_at).where(
                    PostTarget.status == S.PUBLICADO,
                    PostTarget.published_at >= start,
                    PostTarget.published_at < end,
                )
            ).all()
            for platform, post_id, at in published:
                assert at is not None  # noqa: S101 (filtrado por published_at >= start)
                day = calendar.local_day(at)
                day_posts[day].add(post_id)
                day_platform[(platform, day)] += 1
            queued = session.execute(
                select(PostTarget.platform, PostTarget.post_id, Job.run_at, Job.id)
                .join(Job, Job.post_target_id == PostTarget.id)
                .where(
                    Job.job_type == JobType.PUBLICAR,
                    Job.status.in_(
                        [S.PENDIENTE_APROBACION, S.PROGRAMADO, S.REPROGRAMADO, S.PROCESANDO]
                    ),
                    Job.run_at > now - OVERDUE_GRACE,
                )
            ).all()
            for platform, post_id, run_at, _job_id in queued:
                day = calendar.local_day(run_at)
                day_posts[day].add(post_id)
                day_platform[(platform, day)] += 1
                slot_taken.add((platform, run_at))
        return day_posts, day_platform, slot_taken

    # ================================================================== aplicar decisiones
    def _claim(self, job_id: str) -> JobSnapshot | None:
        return self._queue.claim_specific(job_id, RECOVERY_WORKER)

    def _terminal(
        self,
        job: JobSnapshot,
        ctx: PublishContext,
        to: S,
        decision: str,
        reason: str,
        *,
        external_id: str | None = None,
        simulated: bool = False,
    ) -> RecoveryDecision:
        claimed = self._claim(job.id)
        if claimed is not None:
            fields: dict[str, Any]
            if to is S.PUBLICADO:
                fields = {
                    "published_at": self._limits.stamp_now(),
                    "external_id": external_id,
                    "is_simulated": simulated,
                    "error_code": None,
                    "error_message": None,
                }
            else:
                fields = {"error_code": "omitido", "error_message": reason[:500]}
            try:
                self._queue.transition(
                    job.id,
                    to,
                    worker_id=RECOVERY_WORKER,
                    event_type="recovery.decision",
                    reason=reason,
                    detail={"decision": decision, "external_id": external_id},
                    attempts_delta=-1 if to is not S.PUBLICADO else 0,
                    engine={"needs_verification": None, "publish_in_flight": None},
                    target_fields=fields if ctx.target_id >= 0 else None,
                )
            except LockLostError:
                logger.warning("Recuperación: el trabajo cambió durante la decisión")
        return RecoveryDecision(job.id, _platform(ctx), decision, reason)

    def _decide_terminal_omit(self, cand: _Candidate, reason: str) -> RecoveryDecision:
        return self._terminal(cand.job, cand.ctx, S.OMITIDO, "OMITIR", reason)

    def _reschedule(
        self, cand: _Candidate, run_at: datetime, decision: str, reason: str
    ) -> RecoveryDecision:
        claimed = self._claim(cand.job.id)
        if claimed is not None:
            try:
                self._queue.transition(
                    cand.job.id,
                    S.REPROGRAMADO,
                    worker_id=RECOVERY_WORKER,
                    event_type="recovery.decision",
                    reason=reason,
                    detail={"decision": decision, "nuevo_run_at": run_at.isoformat()},
                    run_at=run_at,
                    attempts_delta=-1,
                    engine={"needs_verification": True} if cand.needs_verification else None,
                    target_fields={"error_message": reason[:500]},
                )
            except LockLostError:
                logger.warning("Recuperación: el trabajo cambió durante la decisión")
        return RecoveryDecision(cand.job.id, cand.ctx.platform, decision, reason, run_at)

    def _record_summary(self, summary: RecoverySummary) -> None:
        with write_session(self._factory) as session:
            AuditService(session, self._clock, self._audit_key()).record(
                actor=ACTOR_ENGINE,
                action="automation.recovery.summary",
                entity_type="automation",
                entity_id="recovery",
                payload={
                    "vencidas": summary.overdue,
                    "bloqueos_liberados": summary.released_locks,
                    "devueltas_a_aprobacion": summary.unapproved,
                    "aprobaciones_vencidas": summary.expired_approvals,
                    "ya_publicadas": summary.count("YA_PUBLICADA"),
                    "omitidas": summary.count("OMITIR"),
                    "publicar_ahora": summary.count("PUBLICAR_AHORA"),
                    "reprogramadas": summary.count("REPROGRAMAR"),
                },
            )


def _orphan_context(job: JobSnapshot) -> PublishContext:
    """Contexto mínimo para un trabajo sin destino (target_id < 0 => se omite)."""
    return PublishContext(
        job_id=job.id,
        post_id=-1,
        target_id=-1,
        platform=Platform.FACEBOOK,
        caption=None,
        hashtags=(),
        media_id=None,
        promotion_id=None,
        campaign_id=None,
        scheduled_for=None,
    )


def _platform(ctx: PublishContext) -> Platform | None:
    return None if ctx.target_id < 0 else ctx.platform
