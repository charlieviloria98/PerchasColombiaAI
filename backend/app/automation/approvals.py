"""Aprobación del dueño para CADA publicación (ADR-021, P-20).

Regla de oro: **el motor nunca publica un trabajo sin una aprobación válida**. Cuatro piezas:

* **Huella** (``compute_fingerprint``): hash de lo que el dueño ve y aprueba, por componentes:
  archivo (md5 del original + hash del adaptado), texto final con sus hashtags, red, hora de la
  franja, promoción y campaña. Se guarda al aprobar (``jobs.payload["aprobacion"]``, firmada con
  HMAC si hay ``k_audit``) y se recalcula al publicar.
* **Puerta** (``ApprovalManager.verdict``): si falta la aprobación, la firma no cuadra o la
  huella cambió, el trabajo vuelve a ``PENDIENTE_APROBACION`` y se avisa; no se publica.
* **Caducidad** (``expire_overdue``): si llega la hora sin aprobar -> ``OMITIDO`` con el motivo
  "sin aprobación del dueño". Nunca se publica por defecto.
* **Acciones del dueño** (``approve``, ``reject``, ``set_text``): cada una en UNA transacción
  junto con su evento de ``job_events`` y su evento de auditoría (quién, cuándo, huella).

El setting ``aprobacion_por_publicacion`` (``true`` por defecto, fallo seguro: cualquier cosa que
no sea un ``false`` explícito la mantiene activa) lo desactiva el dueño con el código de F7-04.
"""

from __future__ import annotations

import copy
import hashlib
import hmac
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Final

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.automation.config import ConfigReader
from app.automation.constants import ACTOR_ENGINE, APPROVAL_OMIT_REASON
from app.automation.db import read_session, write_session
from app.automation.events import append_job_event
from app.automation.queue import JobQueue, JobSnapshot, LockLostError, merge_payload, snapshot
from app.automation.state_machine import OWNER_EDITABLE
from app.core.audit import AuditService, canonical_json
from app.core.clock import Clock, to_local
from app.core.errors import ConflictError, NotFoundError, ValidationAppError
from app.core.real_mode import REAL_MODE_KEY, network_name, parse_state
from app.models.campaigns import Campaign, Promotion
from app.models.config_models import Setting
from app.models.content import MediaFile
from app.models.enums import JobType, NotificationLevel, Platform
from app.models.enums import PublishStatus as S
from app.models.publishing import Job, Post, PostTarget
from app.services.notification_service import create_notification_once

logger = logging.getLogger(__name__)

ACTOR_OWNER: Final[str] = "panel"

#: Orden fijo de los componentes de la huella (y etiqueta legible de cada uno).
COMPONENT_LABELS: Final[dict[str, str]] = {
    "archivo": "el archivo",
    "texto": "el texto",
    "red": "la red",
    "modo": "el modo de la red (simulador o real)",
    "hora": "la hora programada",
    "promocion": "la promoción",
    "campana": "la campaña",
}

MAX_TEXT_CHARS: Final[int] = 5000


# ====================================================================== huella
@dataclass(frozen=True)
class Fingerprint:
    """Huella de lo que se aprueba: el hash total y el hash de cada componente."""

    huella: str
    componentes: dict[str, str]


def _sha(data: object) -> str:
    payload = data if isinstance(data, dict) else {"v": data}
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def _iso(moment: datetime | None) -> str | None:
    return moment.astimezone(UTC).isoformat() if moment is not None else None


def _as_dict(value: object) -> dict[str, Any]:
    """Diccionario o vacío (los JSON de ``posts.extra`` pueden traer cualquier cosa)."""
    return value if isinstance(value, dict) else {}


def network_variant(post: Post, platform: Platform | None) -> dict[str, Any]:
    """Variante de texto de ESA red (``posts.extra.variantes``, P-19), o vacío."""
    if platform is None:
        return {}
    return _as_dict(_as_dict(_as_dict(post.extra).get("variantes")).get(platform.value))


def effective_caption(
    payload: Mapping[str, Any] | None, post: Post, platform: Platform | None = None
) -> str | None:
    """Texto final del destino, POR RED (P-19, P-33).

    Orden: el editado por el dueño (``texto_final`` del trabajo, que ya es de esa red), la
    variante de esa red (``posts.extra.variantes``) y, por último, el texto común del post.
    """
    override = (payload or {}).get("texto_final")
    if isinstance(override, str):
        return override
    variant = network_variant(post, platform)
    text = variant.get("texto")
    if isinstance(text, str) and text.strip():
        cta = variant.get("cta")
        has_cta = isinstance(cta, str) and cta.strip()
        return (f"{text}\n\n{cta}" if has_cta else text).strip()
    return post.caption


def effective_hashtags(post: Post, platform: Platform | None = None) -> tuple[str, ...]:
    """Hashtags de ESA red (variante) o los del post."""
    tags = network_variant(post, platform).get("hashtags")
    if isinstance(tags, list) and all(isinstance(t, str) for t in tags) and tags:
        return tuple(tags)
    return tuple(post.hashtags or ())


def _network_mode(session: Session, platform: Platform) -> dict[str, object]:
    """Modo de ESA red (simulador/real y desde cuándo): lo aprobado en otro modo no vale (N-01)."""
    row = session.get(Setting, REAL_MODE_KEY)
    entry = parse_state(row.value if row is not None else None)[network_name(platform)]
    return {"real": entry["activo"], "desde": entry["activado_en"]}


def compute_fingerprint(
    session: Session, payload: Mapping[str, Any] | None, run_at: datetime, target_id: int
) -> Fingerprint:
    """Calcula la huella actual de un destino (lee la BD; no escribe)."""
    target = session.get(PostTarget, target_id)
    post = session.get(Post, target.post_id) if target is not None else None
    if target is None or post is None:
        raise NotFoundError("La publicación ya no tiene destino.")
    media = session.get(MediaFile, post.media_id) if post.media_id is not None else None
    red_meta = _as_dict(_as_dict(_as_dict(post.extra).get("redes")).get(target.platform.value))
    adapt = _as_dict(red_meta.get("adaptacion"))
    promo = session.get(Promotion, post.promotion_id) if post.promotion_id is not None else None
    campaign = session.get(Campaign, post.campaign_id) if post.campaign_id is not None else None
    parts: dict[str, object] = {
        "archivo": {
            "media_id": post.media_id,
            "md5": media.md5 if media is not None else None,
            "bytes": media.size_bytes if media is not None else None,
            "estado": media.status.value if media is not None else None,
            "adaptado_sha256": adapt.get("sha256"),
            "perfil": red_meta.get("perfil"),
        },
        "texto": {
            "texto": effective_caption(payload, post, target.platform),
            "hashtags": list(effective_hashtags(post, target.platform)),
        },
        "red": {"red": target.platform.value},
        "modo": _network_mode(session, target.platform),
        "hora": {"franja": (payload or {}).get("franja_programada") or _iso(run_at)},
        "promocion": (
            None
            if promo is None
            else {
                "id": promo.id,
                "titulo": promo.title,
                "condiciones": _sha({"c": promo.authorized_conditions}),
                "desde": _iso(promo.valid_from),
                "hasta": _iso(promo.valid_to),
                "activa": promo.active,
            }
        ),
        "campana": (
            None
            if campaign is None
            else {
                "id": campaign.id,
                "estado": campaign.status.value,
                "termina": campaign.ends_on.isoformat() if campaign.ends_on else None,
            }
        ),
    }
    componentes = {name: _sha(value) for name, value in parts.items()}
    return Fingerprint(_sha(componentes), componentes)


def sign_approval(key: bytes, job_id: str, huella: str, approved_at: str) -> str:
    """Firma HMAC de una aprobación: una fila falsificada en la BD no la tiene."""
    msg = f"aprobacion|{job_id}|{huella}|{approved_at}".encode()
    return hmac.new(key, msg, hashlib.sha256).hexdigest()


# ====================================================================== veredicto
@dataclass(frozen=True)
class GateVerdict:
    ok: bool
    reason: str = ""
    changed: tuple[str, ...] = ()
    missing: bool = False


OK_VERDICT = GateVerdict(True)


@dataclass(frozen=True)
class ApprovalResult:
    job: JobSnapshot
    huella: str
    componentes: dict[str, str]


def _readable(changed: tuple[str, ...]) -> str:
    names = [COMPONENT_LABELS.get(c, c) for c in changed]
    if not names:
        return "el contenido"
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " y " + names[-1]


class ApprovalManager:
    """Reglas de aprobación del motor. Seguro entre hilos (todo va por ``write_session``)."""

    def __init__(
        self,
        *,
        factory: sessionmaker[Session],
        clock: Clock,
        queue: JobQueue,
        config: ConfigReader,
        audit_key_provider: Callable[[], bytes | None] = lambda: None,
    ) -> None:
        self._factory = factory
        self._clock = clock
        self._queue = queue
        self._config = config
        self._audit_key = audit_key_provider

    # ------------------------------------------------------------------ consulta
    def required(self) -> bool:
        return self._config.approval_required()

    def verdict_in(self, session: Session, job: Job) -> GateVerdict:
        """¿Tiene el trabajo una aprobación válida y vigente? (lee, no escribe)."""
        if not self.required():
            return OK_VERDICT
        if job.post_target_id is None:
            return GateVerdict(False, "La publicación no tiene destino.", missing=True)
        record = (job.payload or {}).get("aprobacion")
        if not isinstance(record, dict) or not isinstance(record.get("huella"), str):
            return GateVerdict(False, "Falta la aprobación del dueño.", missing=True)
        key = self._audit_key()
        if key is not None:
            expected = sign_approval(
                key, job.id, str(record["huella"]), str(record.get("aprobado_en", ""))
            )
            if not hmac.compare_digest(expected, str(record.get("firma", ""))):
                return GateVerdict(
                    False,
                    "La aprobación guardada no es auténtica; se necesita aprobar de nuevo.",
                    missing=True,
                )
        try:
            current = compute_fingerprint(session, job.payload, job.run_at, job.post_target_id)
        except NotFoundError:
            return GateVerdict(False, "La publicación ya no tiene destino.", missing=True)
        if hmac.compare_digest(current.huella, str(record["huella"])):
            return OK_VERDICT
        saved = record.get("componentes")
        saved = saved if isinstance(saved, dict) else {}
        changed = tuple(k for k in COMPONENT_LABELS if current.componentes.get(k) != saved.get(k))
        return GateVerdict(
            False,
            f"Cambió {_readable(changed)} después de aprobar; se necesita aprobar de nuevo.",
            changed,
        )

    def verdict_for(self, job_id: str) -> GateVerdict:
        with read_session(self._factory) as session:
            job = session.get(Job, job_id)
            if job is None:
                raise NotFoundError("No se encontró el trabajo.")
            return self.verdict_in(session, job)

    def current_fingerprint(self, job_id: str) -> Fingerprint:
        with read_session(self._factory) as session:
            job = session.get(Job, job_id)
            if job is None or job.post_target_id is None:
                raise NotFoundError("No se encontró la publicación.")
            return compute_fingerprint(session, job.payload, job.run_at, job.post_target_id)

    # ------------------------------------------------------------------ aprobar
    def approve(
        self,
        job_id: str,
        *,
        session_ref: str | None,
        expected_huella: str | None = None,
        actor: str = ACTOR_OWNER,
    ) -> ApprovalResult:
        """Aprueba lo que el dueño VIÓ: si ``expected_huella`` ya no coincide, no se aprueba."""
        now = self._clock.now()
        with write_session(self._factory) as session:
            job = self._owned_job(session, job_id)
            if job.status is not S.PENDIENTE_APROBACION:
                raise ConflictError(
                    "Esta publicación ya no está esperando su aprobación. Actualice la pantalla.",
                    code="estado_invalido",
                )
            if job.run_at <= now:
                raise ConflictError(
                    "La hora de publicación ya pasó; esta publicación se omitirá y no se puede "
                    "aprobar.",
                    code="hora_vencida",
                )
            assert job.post_target_id is not None  # noqa: S101 (_owned_job lo garantiza)
            fp = compute_fingerprint(session, job.payload, job.run_at, job.post_target_id)
            if expected_huella is not None and not hmac.compare_digest(expected_huella, fp.huella):
                raise ConflictError(
                    "El contenido cambió desde que lo vio en pantalla. Revíselo de nuevo antes "
                    "de aprobar.",
                    code="contenido_cambio",
                )
            approved_at = now.astimezone(UTC).isoformat()
            record: dict[str, Any] = {
                "huella": fp.huella,
                "componentes": fp.componentes,
                "aprobado_en": approved_at,
                "sesion": session_ref,
            }
            key = self._audit_key()
            if key is not None:
                record["firma"] = sign_approval(key, job.id, fp.huella, approved_at)
            franja = (job.payload or {}).get("franja_programada") or _iso(job.run_at)
            snap = self._queue.transition_in(
                session,
                job.id,
                S.PROGRAMADO,
                event_type="approval.approved",
                reason="aprobada por el dueño",
                detail={"huella": fp.huella, "sesion": session_ref},
                actor=actor,
                payload_merge={
                    "aprobacion": record,
                    "motivo_pendiente": None,
                    "franja_programada": franja,
                },
                target_fields={"error_code": None, "error_message": None},
            )
            AuditService(session, self._clock, key).record(
                actor=actor,
                action="approval.approved",
                entity_type="job",
                entity_id=job.id,
                payload={
                    "sesion": session_ref,
                    "huella": fp.huella,
                    "componentes": fp.componentes,
                    "aprobado_en": approved_at,
                },
            )
        return ApprovalResult(snap, fp.huella, fp.componentes)

    # ------------------------------------------------------------------ rechazar
    def reject(
        self,
        job_id: str,
        *,
        motivo: str | None,
        session_ref: str | None,
        actor: str = ACTOR_OWNER,
    ) -> JobSnapshot:
        """Rechaza (o revoca antes de publicar): el trabajo pasa a ``OMITIDO`` con el motivo."""
        clean = (motivo or "").strip()[:300]
        reason = f"rechazada por el dueño: {clean}" if clean else "rechazada por el dueño"
        with write_session(self._factory) as session:
            job = self._owned_job(session, job_id)
            self.ensure_editable(job)
            fp = (
                compute_fingerprint(session, job.payload, job.run_at, job.post_target_id)
                if job.post_target_id is not None
                else None
            )
            snap = self._queue.transition_in(
                session,
                job.id,
                S.OMITIDO,
                event_type="approval.rejected",
                reason=reason,
                detail={"sesion": session_ref},
                actor=actor,
                engine={"needs_verification": None, "publish_in_flight": None},
                payload_merge={"aprobacion": None},
                target_fields={
                    "error_code": "rechazada",
                    "error_message": (
                        f"Rechazada por el dueño: {clean}" if clean else "Rechazada por el dueño."
                    ),
                },
            )
            AuditService(session, self._clock, self._audit_key()).record(
                actor=actor,
                action="approval.rejected",
                entity_type="job",
                entity_id=job.id,
                payload={
                    "sesion": session_ref,
                    "motivo": clean or None,
                    "huella": fp.huella if fp else None,
                },
            )
        return snap

    # ------------------------------------------------------------------ editar texto
    def set_text(
        self,
        job_id: str,
        text: str,
        *,
        session_ref: str | None,
        actor: str = ACTOR_OWNER,
    ) -> ApprovalResult:
        """Guarda el texto final editado por el dueño. El validador ya lo aprobó (servicio).

        Editar NUNCA aprueba: si el trabajo ya estaba aprobado vuelve a ``PENDIENTE_APROBACION``.
        """
        clean = text.strip()
        if not clean:
            raise ValidationAppError("El texto no puede estar vacío.")
        if len(clean) > MAX_TEXT_CHARS:
            raise ValidationAppError(f"El texto es demasiado largo (máximo {MAX_TEXT_CHARS}).")
        with write_session(self._factory) as session:
            job = self._owned_job(session, job_id)
            self.ensure_editable(job)
            assert job.post_target_id is not None  # noqa: S101 (_owned_job lo garantiza)
            target = session.get(PostTarget, job.post_target_id)
            post = session.get(Post, target.post_id) if target is not None else None
            if post is None:
                raise NotFoundError("La publicación ya no tiene destino.")
            before = effective_caption(job.payload, post, target.platform if target else None) or ""
            audit = AuditService(session, self._clock, self._audit_key())
            payload_after = {
                "sesion": session_ref,
                "texto_antes_sha256": _sha({"t": before}),
                "texto_despues_sha256": _sha({"t": clean}),
                "largo": len(clean),
            }
            if job.status is S.PENDIENTE_APROBACION:
                job.payload = merge_payload(job.payload, {"texto_final": clean})
                append_job_event(
                    session,
                    job_id=job.id,
                    event_type="approval.text_edited",
                    clock=self._clock,
                    hmac_key=self._audit_key(),
                    from_status=job.status,
                    to_status=job.status,
                    detail={"sesion": session_ref},
                )
            else:
                self._queue.transition_in(
                    session,
                    job.id,
                    S.PENDIENTE_APROBACION,
                    event_type="approval.text_edited",
                    reason="el dueño editó el texto: debe aprobarlo de nuevo",
                    detail={"sesion": session_ref},
                    actor=actor,
                    engine={"container_id": None},
                    payload_merge={
                        "texto_final": clean,
                        "aprobacion": None,
                        "motivo_pendiente": "Editó el texto: apruébelo de nuevo.",
                    },
                    target_fields={
                        "error_code": "pendiente_aprobacion",
                        "error_message": "Editó el texto: apruébelo de nuevo.",
                    },
                )
            session.flush()
            session.refresh(job)
            fp = compute_fingerprint(session, job.payload, job.run_at, job.post_target_id)
            audit.record(
                actor=actor,
                action="approval.text_edited",
                entity_type="job",
                entity_id=job.id,
                payload={**payload_after, "huella": fp.huella},
            )
            snap = snapshot(job)
        return ApprovalResult(snap, fp.huella, fp.componentes)

    def set_music(
        self,
        job_id: str,
        *,
        expected_sha: str,
        new_sha: str,
        music: dict[str, Any] | None,
        session_ref: str | None,
        audit_payload: Mapping[str, Any],
        actor: str = ACTOR_OWNER,
    ) -> bool:
        """Cambia la copia del video de esa red por otra con (o sin) música de fondo.

        Todo en UNA transacción de escritura: si el motor ya reclamó el trabajo se rechaza (409)
        y, si no, el motor solo puede verlo ya con la copia nueva y sin aprobación. NUNCA
        aprueba. Devuelve si el trabajo estaba aprobado (y por eso volvió a pendiente).
        """
        with write_session(self._factory) as session:
            job = self._owned_job(session, job_id)
            self.ensure_editable(job)
            target = session.get(PostTarget, job.post_target_id)
            post = session.get(Post, target.post_id) if target is not None else None
            if target is None or post is None:
                raise NotFoundError("La publicación ya no tiene destino.")
            extra = copy.deepcopy(_as_dict(post.extra))
            meta = _as_dict(_as_dict(extra.get("redes")).get(target.platform.value))
            adapt = _as_dict(meta.get("adaptacion"))
            if adapt.get("sha256") != expected_sha:
                raise ConflictError(
                    "La publicación cambió mientras elegía la música. Actualice la pantalla e "
                    "inténtelo de nuevo.",
                    code="contenido_cambio",
                )
            adapt["sha256"] = new_sha
            if music is None:
                meta.pop("musica", None)
            else:
                meta["musica"] = music
            post.extra = extra
            was_approved = job.status is not S.PENDIENTE_APROBACION
            if was_approved:
                reason = "Cambió la música de fondo: apruébela de nuevo."
                self._queue.transition_in(
                    session,
                    job.id,
                    S.PENDIENTE_APROBACION,
                    event_type="approval.music_changed",
                    reason="el dueño cambió la música de fondo: debe aprobarlo de nuevo",
                    detail={"sesion": session_ref},
                    actor=actor,
                    engine={"container_id": None},
                    payload_merge={"aprobacion": None, "motivo_pendiente": reason},
                    target_fields={
                        "error_code": "pendiente_aprobacion",
                        "error_message": reason,
                    },
                )
            AuditService(session, self._clock, self._audit_key()).record(
                actor=actor,
                action="approval.music",
                entity_type="job",
                entity_id=job.id,
                payload={
                    **audit_payload,
                    "sesion": session_ref,
                    "archivo_antes": expected_sha,
                    "archivo_despues": new_sha,
                },
            )
        return was_approved

    # ------------------------------------------------------------------ volver a pendiente
    def require_reapproval(
        self,
        job_id: str,
        reason: str,
        *,
        worker_id: str | None = None,
        changed: tuple[str, ...] = (),
        missing: bool = False,
        notify: bool = True,
        clear_verification: bool = False,
        force: bool = False,
    ) -> JobSnapshot | None:
        """Devuelve el trabajo a ``PENDIENTE_APROBACION`` (revalidando dentro de la transacción).

        Con ``worker_id`` exige que siga siendo suyo (``PROCESANDO``). Sin él solo actúa sobre
        ``PROGRAMADO``/``REPROGRAMADO`` y solo si SIGUE sin aprobación válida: así nunca le quita
        el trabajo a un worker que acaba de reclamarlo. Devuelve ``None`` si ya no procedía.
        """
        with write_session(self._factory) as session:
            job = session.get(Job, job_id, populate_existing=True)
            if job is None or job.job_type is not JobType.PUBLICAR:
                return None
            if worker_id is None:
                if job.status not in (S.PROGRAMADO, S.REPROGRAMADO):
                    return None
                if not force and self.verdict_in(session, job).ok:
                    return None  # ``force``: invalidar aunque la aprobación siga vigente
            elif job.status is not S.PROCESANDO or job.locked_by != worker_id:
                raise LockLostError
            engine: dict[str, Any] = {"container_id": None}
            if clear_verification:
                engine.update({"needs_verification": None, "publish_in_flight": None})
            text = "Necesita su aprobación de nuevo: " + reason[:300]
            snap = self._queue.transition_in(
                session,
                job.id,
                S.PENDIENTE_APROBACION,
                event_type="approval.required",
                reason=reason[:300],
                detail={"cambio": list(changed), "sin_aprobacion": missing},
                worker_id=worker_id,
                attempts_delta=-1 if worker_id is not None else 0,
                engine=engine,
                payload_merge={"aprobacion": None, "motivo_pendiente": reason[:300]},
                target_fields={"error_code": "pendiente_aprobacion", "error_message": text[:500]},
            )
            AuditService(session, self._clock, self._audit_key()).record(
                actor=ACTOR_ENGINE,
                action="approval.required",
                entity_type="job",
                entity_id=job.id,
                payload={
                    "motivo": reason[:300],
                    "cambio": list(changed),
                    "sin_aprobacion": missing,
                },
            )
            if notify:
                create_notification_once(
                    session,
                    self._clock,
                    level=NotificationLevel.ADVERTENCIA,
                    title="Una publicación necesita su aprobación de nuevo",
                    message=(
                        f"{reason[:300]} Revísela en «Por aprobar»; si no la aprueba antes de "
                        "la hora programada, no se publicará."
                    ),
                    entity_type="aprobacion",
                    entity_id=f"job-{job.id}",
                )
        return snap

    # ------------------------------------------------------------------ barridos
    def enforce(self) -> int:
        """Devuelve a pendiente todo ``PROGRAMADO``/``REPROGRAMADO`` sin aprobación válida."""
        if not self.required():
            return 0
        with read_session(self._factory) as session:
            candidates = [
                (job.id, self.verdict_in(session, job))
                for job in session.scalars(
                    select(Job).where(
                        Job.job_type == JobType.PUBLICAR,
                        Job.status.in_([S.PROGRAMADO, S.REPROGRAMADO]),
                    )
                )
            ]
        moved = 0
        for job_id, verdict in candidates:
            if verdict.ok:
                continue
            try:
                done = self.require_reapproval(
                    job_id, verdict.reason, changed=verdict.changed, missing=verdict.missing
                )
            except Exception:
                logger.exception(
                    "No se pudo devolver a pendiente de aprobación", extra={"job": job_id}
                )
                continue
            moved += 1 if done is not None else 0
        return moved

    def expire_overdue(self) -> list[str]:
        """Llegó la hora sin aprobar: ``OMITIDO`` con "sin aprobación del dueño" (+ aviso)."""
        now = self._clock.now()
        with read_session(self._factory) as session:
            ids = list(
                session.scalars(
                    select(Job.id).where(
                        Job.job_type == JobType.PUBLICAR,
                        Job.status == S.PENDIENTE_APROBACION,
                        Job.run_at <= now,
                    )
                )
            )
        expired: list[str] = []
        for job_id in ids:
            try:
                with write_session(self._factory) as session:
                    job = session.get(Job, job_id, populate_existing=True)
                    if job is None or job.status is not S.PENDIENTE_APROBACION:
                        continue
                    self._queue.transition_in(
                        session,
                        job.id,
                        S.OMITIDO,
                        event_type="approval.expired",
                        reason=APPROVAL_OMIT_REASON,
                        engine={"needs_verification": None, "publish_in_flight": None},
                        target_fields={
                            "error_code": "sin_aprobacion",
                            "error_message": "Sin aprobación del dueño: no se publicó.",
                        },
                    )
                    AuditService(session, self._clock, self._audit_key()).record(
                        actor=ACTOR_ENGINE,
                        action="approval.expired",
                        entity_type="job",
                        entity_id=job.id,
                        payload={"motivo": APPROVAL_OMIT_REASON, "run_at": _iso(job.run_at)},
                    )
                    when = to_local(job.run_at).strftime("%d/%m %H:%M")
                    create_notification_once(
                        session,
                        self._clock,
                        level=NotificationLevel.ADVERTENCIA,
                        title="Una publicación se omitió: no se aprobó a tiempo",
                        message=(
                            f"La publicación de las {when} no se aprobó antes de su hora y no "
                            "se publicó. Nada se publica sin su aprobación."
                        ),
                        entity_type="aprobacion",
                        entity_id=f"vencida-{job.id}",
                    )
                expired.append(job_id)
            except Exception:
                logger.exception(
                    "No se pudo omitir una publicación sin aprobar", extra={"job": job_id}
                )
        return expired

    # ------------------------------------------------------------------ auxiliares
    @staticmethod
    def _owned_job(session: Session, job_id: str) -> Job:
        job = session.get(Job, job_id, populate_existing=True)
        if job is None or job.job_type is not JobType.PUBLICAR or job.post_target_id is None:
            raise NotFoundError("No se encontró esa publicación.")
        return job

    @staticmethod
    def ensure_editable(job: Job) -> None:
        if job.status in OWNER_EDITABLE:
            return
        if job.status is S.PROCESANDO:
            raise ConflictError(
                "La publicación se está enviando en este momento; ya no se puede cambiar.",
                code="en_proceso",
            )
        raise ConflictError(
            "Esta publicación ya terminó (se publicó u omitió); no se puede cambiar.",
            code="estado_invalido",
        )
