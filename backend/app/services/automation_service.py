"""Casos de uso de la API del motor: estado, pausa/reanudación, estado del sistema, reintentos."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from app.automation.constants import SENTINEL_NAME
from app.automation.db import write_session
from app.automation.engine import AutomationEngine
from app.core.audit import AuditService
from app.core.clock import to_local
from app.core.errors import ConfirmationRequiredError, ConflictError, NotFoundError
from app.models.enums import Platform
from app.models.enums import PublishStatus as S
from app.models.publishing import Job
from app.schemas.automation import AutomationStatus, ServiceStatus, SystemStatus

PLATFORM_BY_API_NAME: dict[str, Platform] = {p.value.lower(): p for p in Platform}


NETWORK_IDS = frozenset({"facebook", "instagram", "tiktok", "whatsapp"})


def _iso_local(moment: datetime | None) -> str | None:
    return to_local(moment).isoformat() if moment is not None else None


class AutomationService:
    def __init__(
        self,
        engine: AutomationEngine,
        *,
        chain_ok: Callable[[], bool] = lambda: True,
        external_pause: Callable[[], bool] = lambda: False,
    ) -> None:
        self._engine = engine
        self._chain_ok = chain_ok
        self._external_pause = external_pause

    # ------------------------------------------------------------------ estado
    def status(self) -> AutomationStatus:
        snap = self._engine.status()
        motor = "funcionando"
        if snap.last_error is not None or not self._chain_ok():
            motor = "error"
        elif not snap.scheduler_running:
            motor = "detenido"
        stats = snap.stats
        return AutomationStatus(
            activa=not snap.pause.paused,
            motor=motor,  # type: ignore[arg-type]
            en_cola=stats.queued if stats else 0,
            vencidas=stats.overdue if stats else 0,
            proxima_publicacion=_iso_local(stats.next_run_at) if stats else None,
        )

    def system_status(self) -> SystemStatus:
        snap = self._engine.status()
        simulated = not snap.real_mode
        if snap.last_error is not None or not self._chain_ok():
            motor_state, detail = "avisos", "El motor registró un problema; revise los errores."
        elif not snap.scheduler_running:
            motor_state, detail = "sin_conexion", "El motor está detenido."
        elif snap.pause.paused:
            motor_state, detail = "avisos", "En pausa: " + snap.pause.text
        else:
            motor_state, detail = "funcionando", None
        services: list[ServiceStatus] = [
            ServiceStatus(
                id=name,
                estado="sin_configurar",
                simulado=(name in NETWORK_IDS and name not in snap.real_networks)
                or (name not in NETWORK_IDS and simulated),
            )
            for name in ("drive", "claude", "facebook", "instagram", "tiktok", "whatsapp")
        ]
        services.append(
            ServiceStatus(
                id="motor",
                estado=motor_state,  # type: ignore[arg-type]
                simulado=simulated,
                detalle=detail,
                ultima_sincronizacion=_iso_local(snap.last_tick_at),
            )
        )
        return SystemStatus(servicios=services, redes_en_real=list(snap.real_networks))

    # ------------------------------------------------------------------ pausa
    def pause(self, *, confirmed: bool, platform: str | None, session_ref: str | None) -> None:
        self._require_confirmation(confirmed)
        self._engine.pause.pause(
            reason="pausa solicitada desde el panel",
            platform=PLATFORM_BY_API_NAME[platform] if platform else None,
            actor="panel",
            session_ref=session_ref,
        )

    def resume(self, *, confirmed: bool, platform: str | None, session_ref: str | None) -> None:
        self._require_confirmation(confirmed)
        if not self._chain_ok():
            raise ConflictError(
                "No se puede reanudar: el historial de auditoría está dañado. Revise la "
                "integridad antes de continuar."
            )
        if self._external_pause() or self._sentinel_exists():
            raise ConflictError(
                "No se puede reanudar mientras exista una pausa de seguridad o el archivo "
                f"{SENTINEL_NAME} en la carpeta de datos. Elimínelo y vuelva a intentarlo."
            )
        target = PLATFORM_BY_API_NAME[platform] if platform else None
        self._engine.pause.resume(platform=target, actor="panel", session_ref=session_ref)
        self._engine.breaker.reset(target)

    @staticmethod
    def _require_confirmation(confirmed: bool) -> None:
        if not confirmed:
            raise ConfirmationRequiredError(
                "Esta acción necesita su confirmación. Envíe confirmacion: true."
            )

    def _sentinel_exists(self) -> bool:
        decision = self._engine.pause.check(None)
        return any("archivo de pausa" in reason for reason in decision.reasons)

    # ------------------------------------------------------------------ reintento manual
    def retry_job(self, job_id: str, *, session_ref: str | None) -> None:
        """Reintento manual de un trabajo FALLIDO (el sistema comprueba antes de publicar)."""
        try:
            job = self._engine.queue.get(job_id)
        except NotFoundError as exc:
            raise ConflictError("El trabajo de este error ya no existe.") from exc
        if job.status is not S.FALLIDO:
            raise ConflictError(
                "Este error ya no se puede reintentar: el trabajo cambió de estado."
            )
        self._engine.queue.transition(
            job_id,
            S.REPROGRAMADO,
            event_type="job.manual_retry",
            reason="reintento manual solicitado desde el panel",
            detail={"session": session_ref},
            run_at=self._engine.clock.now(),
            attempts_delta=-job.attempts,
            engine={"verify_attempts": None, "rate_limit_hits": None, "reschedules": None},
            target_fields={"error_code": None, "error_message": "Reintento manual solicitado."},
            actor="panel",
        )
        # N-01: el reintento conserva la aprobación solo si sigue vigente (huella y modo de red).
        verdict = self._engine.approvals.verdict_for(job_id)
        if not verdict.ok:
            self._engine.approvals.require_reapproval(
                job_id, verdict.reason, changed=verdict.changed, missing=verdict.missing
            )

    def audit(self, *, action: str, entity_id: str, session_ref: str | None) -> None:
        with write_session(self._engine.factory) as session:
            AuditService(session, self._engine.clock, self._engine._audit_key()).record(
                actor="panel",
                action=action,
                entity_type="error_log",
                entity_id=entity_id,
                payload={"session": session_ref},
            )

    def job_status(self, job_id: str) -> S | None:
        with write_session(self._engine.factory) as session:
            job = session.get(Job, job_id)
            return job.status if job else None
