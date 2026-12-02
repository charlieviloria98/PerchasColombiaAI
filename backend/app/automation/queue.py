"""Cola persistente sobre la tabla ``jobs``.

* ``enqueue`` es idempotente por ``idempotency_key`` (UNIQUE en la BD).
* ``claim_next`` reclama con una actualización condicional (compare-and-swap) dentro de una
  transacción ``BEGIN IMMEDIATE``: dos workers nunca obtienen el mismo trabajo.
* Todo cambio de estado pasa por ``transition`` (máquina de estados + ``job_events`` encadenados +
  auditoría, en UNA transacción junto con el espejo en ``post_targets``).
* Aprobación del dueño (ADR-021): un trabajo de publicación nace en ``PENDIENTE_APROBACION``
  (si el setting ``aprobacion_por_publicacion`` está activo, que es lo predeterminado) y solo
  ``approve`` (``automation/approvals.py``) lo pasa a ``PROGRAMADO``.
* Un trabajo ``PROCESANDO`` con el bloqueo vencido NUNCA se republica a ciegas:
  ``release_expired_locks`` lo devuelve a ``REPROGRAMADO`` conservando ``needs_verification``,
  y el worker consulta el estado remoto antes de intentar nada.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.automation.constants import ACTOR_ENGINE, DEFAULT_MAX_ATTEMPTS, LOCK_LEASE
from app.automation.db import read_session, write_session
from app.automation.events import append_job_event
from app.automation.state_machine import ACTIVE, CLAIMABLE, QUEUED, assert_transition
from app.core.audit import AuditService
from app.core.clock import Clock
from app.core.errors import AppError, ConflictError, NotFoundError, ValidationAppError
from app.models.enums import JobType, NotificationLevel, Platform
from app.models.enums import PublishStatus as S
from app.models.publishing import Job, PostTarget
from app.services.notification_service import create_notification_once

_TARGET_FIELDS = frozenset(
    {"published_at", "external_id", "is_simulated", "error_code", "error_message", "scheduled_for"}
)


def _is_published(target: PostTarget) -> bool:
    """El destino ya se publicó (no se fía del espejo de estado: lo sobrescribe el reclamo)."""
    return target.published_at is not None or bool(target.external_id)


class LockLostError(AppError):
    """Este worker ya no es dueño del trabajo (otro lo reclamó o cambió de estado)."""

    status_code = 409
    code = "bloqueo_perdido"
    message = "El trabajo ya no pertenece a este proceso."


@dataclass(frozen=True)
class QueueStats:
    queued: int
    overdue: int
    next_run_at: datetime | None


def make_idempotency_key(post_id: int, platform: Platform | str, slot: str) -> str:
    """``sha256(post_id + plataforma + franja)`` (T-40)."""
    plat = platform.value if isinstance(platform, Platform) else str(platform)
    return hashlib.sha256(f"{post_id}|{plat}|{slot}".encode()).hexdigest()


@dataclass(frozen=True)
class JobSnapshot:
    """Copia inmutable de un trabajo (no ligada a ninguna sesión)."""

    id: str
    job_type: JobType
    status: S
    idempotency_key: str
    run_at: datetime
    attempts: int
    max_attempts: int
    post_target_id: int | None
    payload: dict[str, Any]
    locked_by: str | None
    locked_until: datetime | None
    last_error: str | None

    @property
    def engine(self) -> dict[str, Any]:
        raw = self.payload.get("engine")
        return dict(raw) if isinstance(raw, dict) else {}


def snapshot(job: Job) -> JobSnapshot:
    return JobSnapshot(
        id=job.id,
        job_type=job.job_type,
        status=job.status,
        idempotency_key=job.idempotency_key,
        run_at=job.run_at,
        attempts=job.attempts,
        max_attempts=job.max_attempts,
        post_target_id=job.post_target_id,
        payload=dict(job.payload or {}),
        locked_by=job.locked_by,
        locked_until=job.locked_until,
        last_error=job.last_error,
    )


def merge_payload(payload: Mapping[str, Any] | None, updates: Mapping[str, Any]) -> dict[str, Any]:
    """Mezcla claves de primer nivel del payload (``None`` borra la clave)."""
    new_payload: dict[str, Any] = dict(payload or {})
    for key, value in updates.items():
        if value is None:
            new_payload.pop(key, None)
        else:
            new_payload[key] = value
    return new_payload


def _merge_engine(payload: Mapping[str, Any] | None, updates: Mapping[str, Any]) -> dict[str, Any]:
    new_payload: dict[str, Any] = dict(payload or {})
    engine = dict(new_payload.get("engine") or {})
    for key, value in updates.items():
        if value is None:
            engine.pop(key, None)
        else:
            engine[key] = value
    new_payload["engine"] = engine
    return new_payload


class JobQueue:
    """Operaciones atómicas sobre la cola. Seguro entre hilos."""

    def __init__(
        self,
        factory: sessionmaker[Session],
        clock: Clock,
        audit_key_provider: Callable[[], bytes | None] = lambda: None,
        approval_required: Callable[[], bool] = lambda: True,
    ) -> None:
        self._factory = factory
        self._clock = clock
        self._audit_key = audit_key_provider
        # ADR-021: por defecto (y ante cualquier duda) la publicación exige aprobación.
        self._approval_required = approval_required

    # ------------------------------------------------------------------ encolar
    def enqueue(
        self,
        *,
        idempotency_key: str,
        run_at: datetime,
        job_type: JobType = JobType.PUBLICAR,
        post_target_id: int | None = None,
        payload: dict[str, Any] | None = None,
        max_attempts: int = DEFAULT_MAX_ATTEMPTS,
        pending: bool = False,
        actor: str = ACTOR_ENGINE,
        force_approval: bool = False,
    ) -> tuple[JobSnapshot, bool]:
        """Encola un trabajo. Si la clave ya existe devuelve el existente (``created=False``)."""
        if not idempotency_key or len(idempotency_key) > 200:
            raise ValidationAppError("La clave de idempotencia no es válida.")
        if max_attempts < 1:
            raise ValidationAppError("El número máximo de intentos debe ser al menos 1.")
        if run_at.tzinfo is None:
            raise ValidationAppError("La hora de ejecución debe tener zona horaria.")
        with write_session(self._factory) as session:
            existing = session.scalars(
                select(Job).where(Job.idempotency_key == idempotency_key)
            ).first()
            if existing is not None:
                return snapshot(existing), False
            if job_type is JobType.PUBLICAR and post_target_id is not None:
                # A-01: un destino tiene como máximo UN trabajo de publicación activo y nunca
                # se vuelve a encolar si ya está publicado (aunque la franja sea otra).
                other = self._job_for_target(session, post_target_id)
                if other is not None:
                    return snapshot(other), False
                target = session.get(PostTarget, post_target_id)
                if target is not None and _is_published(target):
                    raise ConflictError("El destino de publicación ya fue publicado.")
            # ``force_approval`` (ADR-025): las piezas de fuentes ajenas SIEMPRE esperan al dueño,
            # aunque la aprobación global esté desactivada.
            needs_approval = job_type is JobType.PUBLICAR and (
                force_approval or self._approval_required()
            )
            if needs_approval:
                status = S.PENDIENTE_APROBACION
            else:
                status = S.PENDIENTE if pending else S.PROGRAMADO
            if job_type is JobType.PUBLICAR:
                # Franja que el dueño aprueba: los reintentos técnicos mueven ``run_at`` pero
                # no esta marca (la huella de la aprobación incluye la hora de la franja).
                payload = {
                    **(payload or {}),
                    "franja_programada": run_at.astimezone(UTC).isoformat(),
                }
            job = Job(
                job_type=job_type,
                status=status,
                idempotency_key=idempotency_key,
                run_at=run_at,
                max_attempts=max_attempts,
                post_target_id=post_target_id,
                payload=_merge_engine(payload, {}),
            )
            session.add(job)
            try:
                session.flush()
            except IntegrityError:  # otro proceso la creó entre la consulta y el alta
                session.rollback()
                raise
            key = self._audit_key()
            append_job_event(
                session,
                job_id=job.id,
                event_type="job.created",
                clock=self._clock,
                hmac_key=key,
                to_status=status,
                detail={"run_at": run_at.isoformat(), "motivo": "encolado"},
            )
            AuditService(session, self._clock, key).record(
                actor=actor,
                action="automation.job.enqueued",
                entity_type="job",
                entity_id=job.id,
                payload={"estado": status.value, "run_at": run_at.isoformat()},
            )
            if post_target_id is not None:
                target = session.get(PostTarget, post_target_id)
                if target is not None and not _is_published(target):
                    target.status = status
                    target.scheduled_for = run_at
            if needs_approval:
                self._notify_pending(session, job)
            return snapshot(job), True

    def _notify_pending(self, session: Session, job: Job) -> None:
        """Avisa al dueño (una sola notificación por publicación, aunque tenga varias redes)."""
        post_id: int | None = None
        if job.post_target_id is not None:
            target = session.get(PostTarget, job.post_target_id)
            post_id = target.post_id if target is not None else None
        entity_id = f"post-{post_id}" if post_id is not None else f"job-{job.id}"
        create_notification_once(
            session,
            self._clock,
            level=NotificationLevel.INFO,
            title="Hay una publicación por aprobar",
            message=(
                "Hay una publicación esperando su aprobación. Revísela en «Por aprobar»: si "
                "no la aprueba antes de la hora programada, no se publicará."
            ),
            entity_type="aprobacion",
            entity_id=entity_id,
        )

    @staticmethod
    def _job_for_target(session: Session, post_target_id: int) -> Job | None:
        """Trabajo de publicación activo del destino o, si no hay, el que lo publicó."""
        stmt = select(Job).where(
            Job.post_target_id == post_target_id, Job.job_type == JobType.PUBLICAR
        )
        active = session.scalars(stmt.where(Job.status.in_(ACTIVE))).first()
        if active is not None:
            return active
        return session.scalars(stmt.where(Job.status == S.PUBLICADO)).first()

    # ------------------------------------------------------------------ reclamar
    def claim_next(
        self,
        worker_id: str,
        *,
        job_types: Sequence[JobType] = (JobType.PUBLICAR,),
        lease: timedelta = LOCK_LEASE,
        skip_platforms: frozenset[Platform] = frozenset(),
        candidates: int = 10,
    ) -> JobSnapshot | None:
        """Reclama el siguiente trabajo listo (``run_at <= ahora``) con bloqueo atómico."""
        now = self._clock.now()
        with write_session(self._factory) as session:
            stmt = (
                select(Job.id)
                .outerjoin(PostTarget, PostTarget.id == Job.post_target_id)
                .where(
                    Job.status.in_(CLAIMABLE),
                    Job.run_at <= now,
                    Job.job_type.in_(list(job_types)),
                    (Job.locked_until.is_(None)) | (Job.locked_until <= now),
                )
                .order_by(Job.run_at, Job.id)
                .limit(candidates)
            )
            if skip_platforms:
                stmt = stmt.where(
                    PostTarget.platform.is_(None) | PostTarget.platform.not_in(list(skip_platforms))
                )
            for job_id in session.scalars(stmt).all():
                if self._cas_claim(session, job_id, worker_id, now, lease):
                    job = session.get(Job, job_id, populate_existing=True)
                    assert job is not None  # noqa: S101 (recién actualizado)
                    self._append_claim_event(session, job, worker_id)
                    return snapshot(job)
        return None

    def _cas_claim(
        self, session: Session, job_id: str, worker_id: str, now: datetime, lease: timedelta
    ) -> bool:
        """Compare-and-swap: solo uno de dos reclamos concurrentes obtiene ``rowcount == 1``."""
        result = session.execute(
            update(Job)
            .where(
                Job.id == job_id,
                Job.status.in_(CLAIMABLE),
                Job.run_at <= now,
                (Job.locked_until.is_(None)) | (Job.locked_until <= now),
            )
            .values(
                status=S.PROCESANDO,
                locked_by=worker_id,
                locked_until=now + lease,
                attempts=Job.attempts + 1,
                updated_at=now,
            )
            .execution_options(synchronize_session=False)
        )
        return bool(getattr(result, "rowcount", 0) == 1)

    def claim_specific(
        self, job_id: str, worker_id: str, *, lease: timedelta = LOCK_LEASE
    ) -> JobSnapshot | None:
        """Reclama un trabajo concreto con el mismo compare-and-swap (usado en pruebas)."""
        now = self._clock.now()
        with write_session(self._factory) as session:
            if not self._cas_claim(session, job_id, worker_id, now, lease):
                return None
            job = session.get(Job, job_id, populate_existing=True)
            assert job is not None  # noqa: S101
            self._append_claim_event(session, job, worker_id)
            return snapshot(job)

    def _append_claim_event(self, session: Session, job: Job, worker_id: str) -> None:
        key = self._audit_key()
        append_job_event(
            session,
            job_id=job.id,
            event_type="job.claimed",
            clock=self._clock,
            hmac_key=key,
            to_status=S.PROCESANDO,
            detail={"worker": worker_id, "intento": job.attempts},
        )
        AuditService(session, self._clock, key).record(
            actor=ACTOR_ENGINE,
            action="automation.job.claimed",
            entity_type="job",
            entity_id=job.id,
            payload={"worker": worker_id, "intento": job.attempts},
        )
        if job.post_target_id is not None:
            target = session.get(PostTarget, job.post_target_id)
            # A-01: un destino ya publicado conserva PUBLICADO (el worker lo detecta y omite).
            if target is not None and not _is_published(target):
                target.status = S.PROCESANDO
                target.attempts = job.attempts

    # ------------------------------------------------------------------ transiciones
    def transition(
        self,
        job_id: str,
        to: S,
        *,
        event_type: str,
        reason: str,
        worker_id: str | None = None,
        detail: dict[str, Any] | None = None,
        run_at: datetime | None = None,
        attempts_delta: int = 0,
        engine: Mapping[str, Any] | None = None,
        target_fields: Mapping[str, Any] | None = None,
        last_error: str | None = None,
        actor: str = ACTOR_ENGINE,
        payload_merge: Mapping[str, Any] | None = None,
    ) -> JobSnapshot:
        """Cambia el estado validando la máquina de estados; escribe evento + auditoría."""
        with write_session(self._factory) as session:
            return self.transition_in(
                session,
                job_id,
                to,
                event_type=event_type,
                reason=reason,
                worker_id=worker_id,
                detail=detail,
                run_at=run_at,
                attempts_delta=attempts_delta,
                engine=engine,
                target_fields=target_fields,
                last_error=last_error,
                actor=actor,
                payload_merge=payload_merge,
            )

    def transition_in(
        self,
        session: Session,
        job_id: str,
        to: S,
        *,
        event_type: str,
        reason: str,
        worker_id: str | None = None,
        detail: dict[str, Any] | None = None,
        run_at: datetime | None = None,
        attempts_delta: int = 0,
        engine: Mapping[str, Any] | None = None,
        target_fields: Mapping[str, Any] | None = None,
        last_error: str | None = None,
        actor: str = ACTOR_ENGINE,
        payload_merge: Mapping[str, Any] | None = None,
    ) -> JobSnapshot:
        """Igual que ``transition`` pero dentro de una sesión de escritura ya abierta.

        Permite que otras operaciones (aprobar, rechazar, editar) cambien el estado y guarden sus
        propios datos en UNA sola transacción (``write_session``), sin transacciones anidadas.
        """
        bad = set(target_fields or {}) - _TARGET_FIELDS
        if bad:
            raise ValidationAppError("Campos de destino no permitidos: " + ", ".join(sorted(bad)))
        job = session.get(Job, job_id, populate_existing=True)
        if job is None:
            raise NotFoundError("No se encontró el trabajo.")
        if worker_id is not None and (job.status is not S.PROCESANDO or job.locked_by != worker_id):
            raise LockLostError
        previous = job.status
        assert_transition(previous, to)
        job.status = to
        if run_at is not None:
            job.run_at = run_at
        if attempts_delta:
            job.attempts = max(0, job.attempts + attempts_delta)
        if previous is S.PROCESANDO or to is S.PROCESANDO:
            job.locked_by = None
            job.locked_until = None
        if payload_merge:
            job.payload = merge_payload(job.payload, payload_merge)
        if engine:
            job.payload = _merge_engine(job.payload, engine)
        if last_error is not None:
            job.last_error = last_error[:2000]
        elif to in (S.PUBLICADO, S.PROGRAMADO):
            job.last_error = None
        key = self._audit_key()
        body = {"motivo": reason, **(detail or {})}
        append_job_event(
            session,
            job_id=job.id,
            event_type=event_type,
            clock=self._clock,
            hmac_key=key,
            from_status=previous,
            to_status=to,
            detail=body,
        )
        AuditService(session, self._clock, key).record(
            actor=actor,
            action="automation.job.transition",
            entity_type="job",
            entity_id=job.id,
            payload={"de": previous.value, "a": to.value, "evento": event_type, **body},
        )
        if job.post_target_id is not None:
            target = session.get(PostTarget, job.post_target_id)
            if target is not None and (to is S.PUBLICADO or not _is_published(target)):
                target.status = to
                target.attempts = job.attempts
                if to is S.REPROGRAMADO:
                    target.scheduled_for = job.run_at
                for name, value in (target_fields or {}).items():
                    setattr(target, name, value)
        return snapshot(job)

    def record_state(
        self,
        job_id: str,
        worker_id: str,
        *,
        event_type: str,
        detail: dict[str, Any] | None = None,
        engine: Mapping[str, Any] | None = None,
        extend_lock: timedelta | None = None,
    ) -> JobSnapshot:
        """Guarda estado interno (container_id, publicación iniciada...) sin cambiar el estado."""
        now = self._clock.now()
        with write_session(self._factory) as session:
            job = session.get(Job, job_id, populate_existing=True)
            if job is None:
                raise NotFoundError("No se encontró el trabajo.")
            if job.status is not S.PROCESANDO or job.locked_by != worker_id:
                raise LockLostError
            if engine:
                job.payload = _merge_engine(job.payload, engine)
            if extend_lock is not None:
                job.locked_until = now + extend_lock
            append_job_event(
                session,
                job_id=job.id,
                event_type=event_type,
                clock=self._clock,
                hmac_key=self._audit_key(),
                from_status=S.PROCESANDO,
                to_status=S.PROCESANDO,
                detail=detail,
            )
            return snapshot(job)

    def note(self, job_id: str, *, event_type: str, detail: dict[str, Any]) -> None:
        """Evento informativo sin cambio de estado (p. ej. decisión de recuperación)."""
        with write_session(self._factory) as session:
            job = session.get(Job, job_id)
            if job is None:
                raise NotFoundError("No se encontró el trabajo.")
            key = self._audit_key()
            append_job_event(
                session,
                job_id=job.id,
                event_type=event_type,
                clock=self._clock,
                hmac_key=key,
                from_status=job.status,
                to_status=job.status,
                detail=detail,
            )
            AuditService(session, self._clock, key).record(
                actor=ACTOR_ENGINE,
                action=f"automation.{event_type}",
                entity_type="job",
                entity_id=job.id,
                payload=detail,
            )

    # ------------------------------------------------------------------ bloqueos vencidos
    def release_expired_locks(self) -> list[JobSnapshot]:
        """``PROCESANDO`` con el bloqueo vencido vuelve a ``REPROGRAMADO`` (a verificar)."""
        now = self._clock.now()
        released: list[JobSnapshot] = []
        with read_session(self._factory) as session:
            ids = list(
                session.scalars(
                    select(Job.id).where(
                        Job.status == S.PROCESANDO,
                        (Job.locked_until.is_(None)) | (Job.locked_until < now),
                    )
                )
            )
        for job_id in ids:
            try:
                released.append(
                    self.transition(
                        job_id,
                        S.REPROGRAMADO,
                        event_type="lock.expired",
                        reason="bloqueo_vencido: se comprobará el estado antes de reintentar",
                        run_at=now,
                        engine={"needs_verification": True},
                    )
                )
            except (LockLostError, AppError):
                continue  # otro proceso lo resolvió entre la consulta y la transición
        return released

    # ------------------------------------------------------------------ consultas
    def stats(self, overdue_grace: timedelta) -> QueueStats:
        """Conteos para el panel: en cola, vencidas y próxima ejecución."""
        now = self._clock.now()
        with read_session(self._factory) as session:
            base = (Job.job_type == JobType.PUBLICAR,)
            queued = session.scalar(
                select(func.count()).select_from(Job).where(*base, Job.status.in_(QUEUED))
            )
            overdue = session.scalar(
                select(func.count())
                .select_from(Job)
                .where(
                    *base,
                    Job.status.in_([S.PENDIENTE, S.PROGRAMADO, S.REPROGRAMADO]),
                    Job.run_at < now - overdue_grace,
                )
            )
            upcoming = session.scalar(
                select(func.min(Job.run_at)).where(
                    *base, Job.status.in_([S.PROGRAMADO, S.REPROGRAMADO]), Job.run_at >= now
                )
            )
        return QueueStats(int(queued or 0), int(overdue or 0), upcoming)

    def get(self, job_id: str) -> JobSnapshot:
        with read_session(self._factory) as session:
            job = session.get(Job, job_id)
            if job is None:
                raise NotFoundError("No se encontró el trabajo.")
            return snapshot(job)

    def get_by_key(self, idempotency_key: str) -> JobSnapshot | None:
        with read_session(self._factory) as session:
            job = session.scalars(select(Job).where(Job.idempotency_key == idempotency_key)).first()
            return snapshot(job) if job else None
