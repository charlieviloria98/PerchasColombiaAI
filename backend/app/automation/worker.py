"""Worker de publicación: un solo worker por proceso, seguro ante reinicios y respuestas ambiguas.

Flujo de ``process`` (cada paso confirmado en la BD antes del siguiente):

0. aprobación del dueño (ADR-021): sin aprobación válida (o si la huella cambió) el trabajo vuelve
   a PENDIENTE_APROBACION y NO se publica; se vuelve a comprobar justo antes de publicar
1. pausa (global, de plataforma, centinela, fallo seguro)  ->  libera el trabajo
2. revalidación (promoción/campaña vigentes, otros validadores)  ->  OMITIDO con motivo
3. si hay duda de una publicación previa (``needs_verification``): consulta ``get_status``
   ANTES de intentar nada; si ya está publicada -> PUBLICADO, sin republicar
4. límites duros contando en la BD  ->  aplaza (REPROGRAMADO) u omite
5. ``create_container`` y guarda ``container_id`` ANTES de publicar
6. verificación final justo antes de publicar: pausa, límites, disyuntor
7. guarda ``publish_started`` y publica; el resultado se clasifica (transitorio, permanente,
   rate limit, ambiguo) y ante AMBIGUO se consulta el estado remoto antes de reintentar.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.automation.approvals import ApprovalManager, effective_caption, effective_hashtags
from app.automation.breaker import CircuitBreaker
from app.automation.config import ConfigReader
from app.automation.constants import (
    LOCK_LEASE,
    MAX_RATE_LIMIT_HITS,
    MAX_RESCHEDULES,
    MAX_VERIFY_ATTEMPTS,
    PAUSE_RECHECK,
)
from app.automation.db import read_session, write_session
from app.automation.limits import LimitChecker, LimitDecision, LimitVerdict
from app.automation.pause import PauseController
from app.automation.publishers import PublisherRegistry
from app.automation.queue import JobQueue, JobSnapshot, LockLostError
from app.automation.retry import (
    ErrorClass,
    Jitter,
    backoff_delay,
    classify,
    rate_limit_delay,
    system_jitter,
)
from app.automation.revalidation import PublishContext, Revalidator, run_revalidators
from app.core.clock import Clock, to_local
from app.core.logging import redact_text
from app.integrations.base import (
    PublisherPort,
    PublisherUnavailableError,
    PublishRequest,
    RateLimitedError,
    RemoteState,
    RemoteStatus,
)
from app.models.enums import Platform
from app.models.enums import PublishStatus as S
from app.models.publishing import Job, Post, PostTarget
from app.services.error_log_service import Gravedad, record_error

logger = logging.getLogger(__name__)

_CLEAR_VERIFICATION: dict[str, Any] = {"needs_verification": None, "publish_in_flight": None}


@dataclass(frozen=True)
class WorkResult:
    job_id: str
    outcome: str  # PUBLICADO, REPROGRAMADO, FALLIDO, OMITIDO, LIBERADO, BLOQUEO_PERDIDO
    reason: str = ""


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:] if text else text


class PublishWorker:
    def __init__(
        self,
        *,
        factory: sessionmaker[Session],
        clock: Clock,
        queue: JobQueue,
        pause: PauseController,
        limits: LimitChecker,
        breaker: CircuitBreaker,
        publishers: PublisherRegistry,
        revalidators: Sequence[Revalidator],
        config: ConfigReader,
        approvals: ApprovalManager | None = None,
        worker_id: str = "worker-1",
        lease: timedelta = LOCK_LEASE,
        jitter: Jitter = system_jitter,
    ) -> None:
        self._factory = factory
        self._clock = clock
        self._queue = queue
        self._pause = pause
        self._limits = limits
        self._breaker = breaker
        self._publishers = publishers
        self._revalidators = list(revalidators)
        self._config = config
        # ADR-021: sin un gestor explícito, igualmente se EXIGE la aprobación (valor seguro).
        self._approvals = approvals or ApprovalManager(
            factory=factory, clock=clock, queue=queue, config=config
        )
        self.worker_id = worker_id
        self._lease = lease
        self._jitter = jitter
        self._busy = threading.Lock()  # un solo worker por proceso

    # ================================================================== bucle
    def run_pending(self, max_jobs: int = 10) -> list[WorkResult]:
        """Procesa hasta ``max_jobs`` trabajos listos (una sola pasada a la vez)."""
        if not self._busy.acquire(blocking=False):
            return []
        results: list[WorkResult] = []
        try:
            self._queue.release_expired_locks()
            for _ in range(max_jobs):
                if self._pause.check(None).paused:
                    break  # global: ni siquiera se reclaman trabajos
                claim = self._queue.claim_next(
                    self.worker_id,
                    lease=self._lease,
                    skip_platforms=self._pause.paused_platforms(),
                )
                if claim is None:
                    break
                results.append(self.process(claim))
        finally:
            self._busy.release()
        return results

    def process(self, claim: JobSnapshot) -> WorkResult:
        """Procesa un trabajo ya reclamado. Nunca lanza ``Exception`` (salvo cortes simulados)."""
        try:
            return self._process(claim)
        except LockLostError:
            logger.warning("El trabajo cambió de dueño durante el proceso", extra={"job": claim.id})
            return WorkResult(claim.id, "BLOQUEO_PERDIDO", "otro proceso tomó el trabajo")
        except Exception as exc:
            logger.exception("Error interno procesando un trabajo", extra={"job": claim.id})
            return self._internal_failure(claim, exc)

    # ================================================================== flujo
    def _process(self, claim: JobSnapshot) -> WorkResult:
        ctx = self._load_context(claim)
        if ctx is None:
            return self._skip(
                claim, "El destino de publicación ya no existe.", "job.skipped.no_target"
            )
        try:
            return self._run(claim, ctx)
        except PublisherUnavailableError as exc:
            return self._fail(
                claim,
                ctx,
                code="red_no_conectada",
                reason=str(exc),
                engine=dict(_CLEAR_VERIFICATION),
                que_paso=f"{ctx.platform.value} no está conectada para publicar.",
                que_hacer=(
                    "Conecte la cuenta desde la pantalla de Redes y use «Reintentar». Mientras "
                    "tanto, el sistema permanece en modo simulador."
                ),
                gravedad="alta",
            )

    def _run(self, claim: JobSnapshot, ctx: PublishContext) -> WorkResult:
        job = claim
        platform = ctx.platform
        if self._target_already_published(ctx.target_id):
            by_other = self._published_by_other_job(job.id, ctx.target_id)
            if by_other is not None:
                return self._skip(
                    job, f"ya publicado por el trabajo {by_other}", "job.skipped.already_published"
                )
            return self._finish_published(
                job, ctx, self._target_external_id(ctx.target_id), simulated=None, how="ya_en_bd"
            )

        blocked = self._approval_blocks(job)
        if blocked is not None:
            return blocked

        decision = self._pause.check(platform)
        if decision.paused:
            return self._release(job, PAUSE_RECHECK, f"En pausa: {decision.text}", "job.paused")

        revalidation = self._revalidate(ctx)
        if not revalidation.ok:
            return self._skip(job, revalidation.reason, "job.skipped.revalidation")

        if job.engine.get("needs_verification"):
            verified = self._verify_before_retry(job, ctx)
            if isinstance(verified, WorkResult):
                return verified
            job = verified

        limit = self._limits.check(ctx.target_id)
        if not limit.allowed:
            return self._apply_limit(job, limit)

        publisher = self._publishers.resolve(platform)
        request = PublishRequest(
            idempotency_key=job.idempotency_key,
            platform=platform,
            post_id=ctx.post_id,
            post_target_id=ctx.target_id,
            caption=ctx.caption,
            hashtags=ctx.hashtags,
            media_id=ctx.media_id,
            scheduled_for=ctx.scheduled_for,
            container_id=job.engine.get("container_id"),
        )
        if request.container_id is None:
            try:
                container = publisher.create_container(request)
            except Exception as exc:
                return self._handle_failure(job, ctx, publisher, exc, phase="container")
            job = self._queue.record_state(
                job.id,
                self.worker_id,
                event_type="container.saved",
                detail={"container_id": container.container_id},
                engine={"container_id": container.container_id},
                extend_lock=self._lease,
            )
            request = replace(request, container_id=container.container_id)

        # ---- verificación final, JUSTO antes de publicar ----
        limit = self._limits.check(ctx.target_id)
        if not limit.allowed:
            return self._apply_limit(job, limit)
        attempt = self._breaker.before_attempt(platform)
        if not attempt.allowed:
            return self._release(
                job, PAUSE_RECHECK, f"Disyuntor activado: {attempt.reason}", "job.breaker"
            )
        blocked = self._approval_blocks(job)  # última comprobación de la aprobación y su huella
        if blocked is not None:
            return blocked
        job = self._queue.record_state(
            job.id,
            self.worker_id,
            event_type="publish.started",
            detail={"plataforma": platform.value, "intento": job.attempts},
            engine={"publish_in_flight": True, "needs_verification": True},
            extend_lock=self._lease,
        )
        decision = self._pause.check(platform)  # lo último que se mira antes del publish
        if decision.paused:
            return self._release(
                job,
                PAUSE_RECHECK,
                f"En pausa: {decision.text}",
                "job.paused",
                extra_engine=_CLEAR_VERIFICATION,
            )
        try:
            result = publisher.publish(request)
        except Exception as exc:
            return self._handle_failure(job, ctx, publisher, exc, phase="publish")
        return self._finish_published(
            job, ctx, result.external_id, simulated=result.simulated, how="publicado"
        )

    # ================================================================== resultados
    def _finish_published(
        self,
        job: JobSnapshot,
        ctx: PublishContext,
        external_id: str | None,
        *,
        simulated: bool | None,
        how: str,
    ) -> WorkResult:
        is_sim = simulated if simulated is not None else self._is_simulated_now(ctx.platform)
        now = self._limits.stamp_now()  # R-01: nunca por detrás de la marca de agua
        self._queue.transition(
            job.id,
            S.PUBLICADO,
            worker_id=self.worker_id,
            event_type="publish.succeeded",
            reason=f"publicado ({how})",
            detail={
                "external_id": external_id,
                "plataforma": ctx.platform.value,
                "modo": "SIMULADOR" if is_sim else "REAL",
                "via": how,
            },
            engine={**_CLEAR_VERIFICATION, "external_id": external_id},
            target_fields={
                "published_at": now,
                "external_id": external_id,
                "is_simulated": is_sim,
                "error_code": None,
                "error_message": None,
            },
        )
        self._breaker.record_success(ctx.platform)
        return WorkResult(job.id, "PUBLICADO", how)

    def _approval_blocks(self, job: JobSnapshot) -> WorkResult | None:
        """ADR-021: sin aprobación válida y vigente NO se publica; vuelve a pendiente y se avisa."""
        verdict = self._approvals.verdict_for(job.id)
        if verdict.ok:
            return None
        self._approvals.require_reapproval(
            job.id,
            verdict.reason,
            worker_id=self.worker_id,
            changed=verdict.changed,
            missing=verdict.missing,
        )
        return WorkResult(job.id, "PENDIENTE_APROBACION", verdict.reason)

    def _skip(self, job: JobSnapshot, reason: str, event_type: str) -> WorkResult:
        self._queue.transition(
            job.id,
            S.OMITIDO,
            worker_id=self.worker_id,
            event_type=event_type,
            reason=reason,
            engine=_CLEAR_VERIFICATION,
            target_fields={"error_code": "omitido", "error_message": _capital(reason)[:500]},
        )
        return WorkResult(job.id, "OMITIDO", reason)

    def _release(
        self,
        job: JobSnapshot,
        delay: timedelta,
        reason: str,
        event_type: str,
        *,
        extra_engine: dict[str, Any] | None = None,
        count_reschedule: bool = False,
        until: datetime | None = None,
    ) -> WorkResult:
        """Devuelve el trabajo a REPROGRAMADO sin gastar el intento."""
        reschedules = int(job.engine.get("reschedules", 0)) + (1 if count_reschedule else 0)
        if count_reschedule and reschedules > MAX_RESCHEDULES:
            return self._skip(
                job, "Se aplazó demasiadas veces y ya no tiene sentido publicarlo.", event_type
            )
        run_at = until if until is not None else self._clock.now() + delay
        engine: dict[str, Any] = dict(extra_engine or {})
        if count_reschedule:
            engine["reschedules"] = reschedules
        self._queue.transition(
            job.id,
            S.REPROGRAMADO,
            worker_id=self.worker_id,
            event_type=event_type,
            reason=reason,
            run_at=run_at,
            attempts_delta=-1,
            engine=engine,
            target_fields={"error_code": None, "error_message": _capital(reason)[:500]},
        )
        return WorkResult(job.id, "LIBERADO", reason)

    def _apply_limit(self, job: JobSnapshot, decision: LimitDecision) -> WorkResult:
        if decision.verdict is LimitVerdict.OMITIR:
            return self._skip(job, decision.reason, "job.skipped.limits")
        until = decision.until or self._clock.now() + timedelta(hours=1)
        return self._release(
            job,
            timedelta(0),
            f"Límite alcanzado: {decision.reason}",
            "job.deferred.limits",
            count_reschedule=True,
            until=until,
        )

    # ================================================================== verificación
    def _remote_status(self, publisher: PublisherPort, job: JobSnapshot) -> RemoteStatus:
        """Consulta el estado remoto; cualquier fallo => DESCONOCIDO (nunca se asume nada)."""
        try:
            return publisher.get_status(job.idempotency_key, job.engine.get("external_id"))
        except Exception:
            logger.warning("No se pudo consultar el estado remoto", extra={"job": job.id})
            return RemoteStatus(RemoteState.DESCONOCIDO)

    def _verify_before_retry(
        self, job: JobSnapshot, ctx: PublishContext
    ) -> JobSnapshot | WorkResult:
        """Hay duda de una publicación previa: comprobar ANTES de intentar publicar de nuevo."""
        publisher = self._publishers.resolve(ctx.platform)
        status = self._remote_status(publisher, job)
        if status.state is RemoteState.PUBLICADO:
            return self._finish_published(
                job, ctx, status.external_id, simulated=status.simulated, how="verificado_remoto"
            )
        if status.state is RemoteState.NO_PUBLICADO:
            return self._queue.record_state(
                job.id,
                self.worker_id,
                event_type="verify.not_published",
                detail={"resultado": "no_publicado"},
                engine={**_CLEAR_VERIFICATION, "verify_attempts": None},
            )
        return self._unverifiable(job, ctx, "La plataforma no confirma si ya se publicó.")

    def _unverifiable(self, job: JobSnapshot, ctx: PublishContext, why: str) -> WorkResult:
        """No se pudo comprobar el estado: NUNCA se republica; se reintenta la comprobación."""
        verify = int(job.engine.get("verify_attempts", 0)) + 1
        if verify >= MAX_VERIFY_ATTEMPTS or job.attempts >= job.max_attempts:
            return self._fail(
                job,
                ctx,
                code="verificacion_pendiente",
                reason=(
                    f"{why} Requiere revisión manual: no se reintentará solo para evitar "
                    "duplicados."
                ),
                engine={"verify_attempts": verify, "needs_verification": True},
                que_paso=(
                    f"No se pudo confirmar si la publicación en {ctx.platform.value} ya se hizo."
                ),
                que_hacer=(
                    f"Entre a {ctx.platform.value} y revise si la publicación ya aparece. Si no "
                    "aparece, use «Reintentar»; el sistema volverá a comprobarlo antes de publicar."
                ),
                gravedad="alta",
            )
        delay = backoff_delay(verify, jitter=self._jitter)
        self._queue.transition(
            job.id,
            S.REPROGRAMADO,
            worker_id=self.worker_id,
            event_type="verify.unknown",
            reason=f"{why} Se volverá a comprobar antes de publicar.",
            run_at=self._clock.now() + delay,
            attempts_delta=-1,
            engine={"verify_attempts": verify, "needs_verification": True},
            target_fields={"error_message": "Comprobando si ya se publicó."},
        )
        return WorkResult(job.id, "REPROGRAMADO", "verificación sin respuesta")

    # ================================================================== fallos
    def _handle_failure(
        self,
        job: JobSnapshot,
        ctx: PublishContext,
        publisher: PublisherPort,
        exc: Exception,
        *,
        phase: str,
    ) -> WorkResult:
        error_class = classify(exc)
        technical = redact_text(f"{type(exc).__name__}: {exc}")[:300]
        if error_class is ErrorClass.AMBIGUO and phase == "publish":
            status = self._remote_status(publisher, job)
            if status.state is RemoteState.PUBLICADO:
                return self._finish_published(
                    job,
                    ctx,
                    status.external_id,
                    simulated=status.simulated,
                    how="ambiguo_confirmado_por_estado",
                )
            if status.state is RemoteState.DESCONOCIDO:
                self._breaker.record_failure(ctx.platform)
                return self._unverifiable(
                    job, ctx, "La respuesta fue ambigua y no se pudo comprobar."
                )
            error_class = ErrorClass.TRANSITORIO  # confirmado: NO se publicó
        elif error_class is ErrorClass.AMBIGUO:
            error_class = ErrorClass.TRANSITORIO  # fallo al preparar: no hay nada publicado

        clear = dict(_CLEAR_VERIFICATION)
        if error_class is ErrorClass.RATE_LIMIT:
            return self._rate_limited(job, ctx, exc, clear)
        tripped = self._breaker.record_failure(ctx.platform)
        if error_class is ErrorClass.PERMANENTE:
            return self._fail(
                job,
                ctx,
                code="error_permanente",
                reason="La plataforma rechazó la publicación.",
                engine=clear,
                que_paso=f"{ctx.platform.value} rechazó la publicación.",
                que_hacer=(
                    "Revise que la cuenta esté conectada y que el contenido cumpla las normas de "
                    "la red. Cuando lo corrija, use «Reintentar»."
                ),
                gravedad="alta",
                technical=technical,
            )
        # transitorio
        if job.attempts >= job.max_attempts or tripped:
            return self._fail(
                job,
                ctx,
                code="reintentos_agotados",
                reason=f"Se agotaron los {job.max_attempts} intentos de publicación.",
                engine=clear,
                que_paso=(
                    f"No se pudo publicar en {ctx.platform.value} después de {job.attempts} "
                    "intentos."
                ),
                que_hacer=(
                    "Revise su conexión a internet y la cuenta de la red. Cuando todo esté bien, "
                    "use «Reintentar»."
                ),
                gravedad="media",
                technical=technical,
            )
        delay = backoff_delay(job.attempts, jitter=self._jitter)
        at = self._clock.now() + delay
        self._queue.transition(
            job.id,
            S.REPROGRAMADO,
            worker_id=self.worker_id,
            event_type="job.retry_scheduled",
            reason=(
                f"Falla pasajera; se reintentará (intento {job.attempts} de {job.max_attempts})."
            ),
            detail={"clase": error_class.value, "espera_segundos": int(delay.total_seconds())},
            run_at=at,
            engine=clear,
            last_error=technical,
            target_fields={
                "error_code": "reintento",
                "error_message": f"Falla pasajera; se reintentará a las {self._hhmm(at)}.",
            },
        )
        return WorkResult(job.id, "REPROGRAMADO", "reintento con espera")

    def _rate_limited(
        self, job: JobSnapshot, ctx: PublishContext, exc: Exception, clear: dict[str, Any]
    ) -> WorkResult:
        hits = int(job.engine.get("rate_limit_hits", 0)) + 1
        retry_after = exc.retry_after_seconds if isinstance(exc, RateLimitedError) else 60.0
        if hits > MAX_RATE_LIMIT_HITS:
            return self._fail(
                job,
                ctx,
                code="rate_limit_persistente",
                reason="La plataforma siguió limitando las publicaciones.",
                engine=clear,
                que_paso=f"{ctx.platform.value} limitó repetidamente las publicaciones.",
                que_hacer="Espere unas horas y use «Reintentar».",
                gravedad="media",
            )
        delay = rate_limit_delay(retry_after, jitter=self._jitter)
        at = self._clock.now() + delay
        self._queue.transition(
            job.id,
            S.REPROGRAMADO,
            worker_id=self.worker_id,
            event_type="job.rate_limited",
            reason=f"La plataforma pidió esperar {int(retry_after)} s.",
            detail={"retry_after_s": retry_after, "reintenta_a": at.isoformat()},
            run_at=at,
            attempts_delta=-1,
            engine={**clear, "rate_limit_hits": hits},
            target_fields={
                "error_code": "rate_limit",
                "error_message": (
                    f"{ctx.platform.value} pidió esperar; se reintentará a las {self._hhmm(at)}."
                ),
            },
        )
        self._log_error(
            job,
            code="rate_limit",
            que_paso=f"{ctx.platform.value} pidió esperar antes de publicar de nuevo.",
            que_hacer=(
                f"No tiene que hacer nada: el sistema reintentará solo a las {self._hhmm(at)}."
            ),
            gravedad="baja",
            reintentable=False,
        )
        return WorkResult(job.id, "REPROGRAMADO", "rate limit")

    def _fail(
        self,
        job: JobSnapshot,
        ctx: PublishContext,
        *,
        code: str,
        reason: str,
        engine: dict[str, Any],
        que_paso: str,
        que_hacer: str,
        gravedad: Gravedad,
        technical: str | None = None,
    ) -> WorkResult:
        self._queue.transition(
            job.id,
            S.FALLIDO,
            worker_id=self.worker_id,
            event_type="job.failed",
            reason=reason,
            detail={"codigo": code},
            engine=engine,
            last_error=technical or reason,
            target_fields={"error_code": code, "error_message": reason[:500]},
        )
        self._log_error(
            job,
            code=code,
            que_paso=que_paso,
            que_hacer=que_hacer,
            gravedad=gravedad,
            reintentable=True,
            technical=technical,
        )
        return WorkResult(job.id, "FALLIDO", reason)

    def _internal_failure(self, claim: JobSnapshot, exc: Exception) -> WorkResult:
        """Bug inesperado: el trabajo no se queda colgado ni se republica a ciegas."""
        try:
            fresh = self._queue.get(claim.id)
            if fresh.status is not S.PROCESANDO or fresh.locked_by != self.worker_id:
                return WorkResult(claim.id, "BLOQUEO_PERDIDO", "")
            in_flight = bool(fresh.engine.get("publish_in_flight"))
            if fresh.attempts >= fresh.max_attempts:
                self._queue.transition(
                    fresh.id,
                    S.FALLIDO,
                    worker_id=self.worker_id,
                    event_type="job.failed",
                    reason="Error interno del motor.",
                    last_error=redact_text(f"{type(exc).__name__}: {exc}")[:300],
                    target_fields={
                        "error_code": "error_interno",
                        "error_message": "Error interno.",
                    },
                )
                return WorkResult(fresh.id, "FALLIDO", "error interno")
            delay = backoff_delay(fresh.attempts, jitter=self._jitter)
            self._queue.transition(
                fresh.id,
                S.REPROGRAMADO,
                worker_id=self.worker_id,
                event_type="job.retry_scheduled",
                reason="Error interno del motor; se reintentará.",
                run_at=self._clock.now() + delay,
                engine={"needs_verification": True} if in_flight else None,
                last_error=redact_text(f"{type(exc).__name__}: {exc}")[:300],
                target_fields={"error_message": "Error interno; se reintentará."},
            )
            return WorkResult(fresh.id, "REPROGRAMADO", "error interno")
        except Exception:
            logger.exception("No se pudo recuperar el trabajo tras un error interno")
            return WorkResult(claim.id, "BLOQUEO_PERDIDO", "")

    # ================================================================== auxiliares
    def _hhmm(self, moment: datetime) -> str:
        return to_local(moment).strftime("%H:%M")

    def _log_error(
        self,
        job: JobSnapshot,
        *,
        code: str,
        que_paso: str,
        que_hacer: str,
        gravedad: Gravedad,
        reintentable: bool,
        technical: str | None = None,
    ) -> None:
        try:
            with write_session(self._factory) as session:
                record_error(
                    session,
                    self._clock,
                    source="motor",
                    code=code,
                    que_paso=que_paso,
                    que_hacer=que_hacer,
                    gravedad=gravedad,
                    job_id=job.id,
                    reintentable=reintentable,
                    detalle_tecnico=technical,
                )
        except Exception:
            logger.exception("No se pudo registrar el error en error_log")

    def _is_simulated_now(self, platform: Platform) -> bool:
        try:
            return self._publishers.resolve(platform).is_simulator
        except Exception:
            return True

    def _revalidate(self, ctx: PublishContext) -> Any:
        with read_session(self._factory) as session:
            return run_revalidators(self._revalidators, session, ctx, self._clock.now())

    def _target_already_published(self, target_id: int) -> bool:
        with read_session(self._factory) as session:
            target = session.get(PostTarget, target_id)
            # A-01: se mira el hecho (published_at/external_id), no el espejo de estado, que el
            # reclamo de otro trabajo del mismo destino ya sobrescribió con PROCESANDO.
            return bool(target and (target.published_at is not None or target.external_id))

    def _published_by_other_job(self, job_id: str, target_id: int) -> str | None:
        with read_session(self._factory) as session:
            return session.scalars(
                select(Job.id).where(
                    Job.post_target_id == target_id,
                    Job.id != job_id,
                    Job.status == S.PUBLICADO,
                )
            ).first()

    def _target_external_id(self, target_id: int) -> str | None:
        with read_session(self._factory) as session:
            target = session.get(PostTarget, target_id)
            return target.external_id if target else None

    def _load_context(self, job: JobSnapshot) -> PublishContext | None:
        if job.post_target_id is None:
            return None
        with read_session(self._factory) as session:
            target = session.get(PostTarget, job.post_target_id)
            if target is None:
                return None
            post = session.get(Post, target.post_id)
            if post is None:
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


WorkerHook = Callable[[JobSnapshot], None]
