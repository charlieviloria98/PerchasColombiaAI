"""Casos de uso de la aprobación por publicación (ADR-021) para el panel.

El motor (``automation/approvals.py``) guarda el estado y la huella; este servicio arma la vista
previa por red, pasa el texto editado por el validador (``CopyValidator`` con los datos
autorizados), deja el paquete de WhatsApp/TikTok tras aprobar y maneja el ajuste para
desactivar la aprobación (que exige el código de F7-04).
"""

from __future__ import annotations

import hashlib
import logging
import mimetypes
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Literal
from urllib.parse import quote

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.models import AuthorizedFacts
from app.ai.revalidator import DbFactsProvider
from app.ai.validators import CopyValidator
from app.approvals.ports import ASSISTED_FOLDERS, AssistedPackage
from app.approvals.runtime import ApprovalRuntime
from app.automation.approvals import (
    ApprovalManager,
    Fingerprint,
    compute_fingerprint,
    effective_caption,
    effective_hashtags,
)
from app.automation.constants import SETTING_APPROVAL
from app.automation.revalidation import PublishContext
from app.automation.state_machine import OWNER_EDITABLE
from app.core.audit import AuditService
from app.core.clock import Clock, to_local
from app.core.errors import (
    ConfirmationRequiredError,
    ConflictError,
    NotFoundError,
    ValidationAppError,
)
from app.core.real_mode import RealModeFn
from app.models.campaigns import Campaign, Promotion
from app.models.content import MediaFile
from app.models.enums import JobType, MediaType
from app.models.enums import PublishStatus as S
from app.models.publishing import Job, Post, PostTarget
from app.planning.adaptation import PLATFORM_LABELS
from app.repositories.settings_repository import SettingsRepository
from app.schemas.approvals import (
    ApprovalConfig,
    ApprovalItem,
    ApprovalPage,
    ApproveResponse,
    BatchEntry,
    BatchResponse,
    BatchResult,
    MusicaAplicada,
    PackageResult,
    RejectResponse,
    TextResponse,
)
from app.schemas.settings import SETTINGS_REGISTRY
from app.services.approval_music_service import music_of

ACTOR: Final[str] = "panel"
DISABLE_UNAVAILABLE_MESSAGE: Final[str] = (
    "Desactivar la aprobación por publicación requiere el código de confirmación, que aún no "
    "está disponible en esta versión. Por ahora la aprobación sigue activa."
)
_PREVIEW_TYPES: Final[dict[str, str]] = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".mp4": "video/mp4",
}


def _tipo_desde_archivo(path: Path | None) -> Literal["imagen", "video"] | None:
    """Tipo del archivo adaptado por su extensión, para posts sin archivo del catálogo de Drive
    (p. ej. piezas de Fuentes autorizadas). Sin esto el panel mostraba un video como imagen."""
    if path is None:
        return None
    media_type = _PREVIEW_TYPES.get(path.suffix.lower())
    if media_type is None:
        return None
    return "video" if media_type.startswith("video/") else "imagen"


def _applied_music(extra: dict[str, Any], red: str) -> MusicaAplicada | None:
    """Canción de fondo de esa red, si tiene (ver ``approval_music_service``)."""
    music = music_of(extra, red)
    if music is None:
        return None
    try:
        return MusicaAplicada(
            cancion_id=str(music["cancion_id"]),
            nombre=str(music["nombre"]),
            volumen=int(music["volumen"]),
            conservar_audio=bool(music["conservar_audio"]),
        )
    except (KeyError, TypeError, ValueError):
        return None


class TextRejectedError(ValidationAppError):
    """El validador de contenido rechazó el texto editado: no se guarda."""

    code = "texto_rechazado"


@dataclass(frozen=True)
class _Row:
    job: Job
    target: PostTarget
    post: Post
    media: MediaFile | None
    campaign: str | None
    promotion: str | None


_RULE_PREFIX = re.compile(r"^[A-Z_]{3,}:\s*")  # "AFIRMACION: ..." -> "..."


logger = logging.getLogger(__name__)


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:] if text else text


def _choice_reason(extra: dict[str, Any] | None) -> str | None:
    """Por qué se eligió este contenido (sale del rastro del planificador)."""
    data = extra or {}
    if data.get("origen") == "manual":
        return "Publicación manual: usted la programó."
    decision = data.get("decision")
    if not isinstance(decision, dict):
        return None
    rules = decision.get("reglas")
    details = [
        str(r["detalle"]).strip().rstrip(".")
        for r in (rules if isinstance(rules, list) else [])
        if isinstance(r, dict) and r.get("detalle")
    ]
    if not details:
        return "Elegida por el planificador."
    return ("Elegida por el planificador. " + ". ".join(_capital(d) for d in details[-3:]))[
        :600
    ] + "."


class ApprovalService:
    def __init__(
        self,
        session: Session,
        *,
        manager: ApprovalManager,
        clock: Clock,
        runtime: ApprovalRuntime,
        planning_facts: Callable[[], AuthorizedFacts] | None = None,
        real_mode: RealModeFn = lambda _platform: False,
        audit_key: bytes | None = None,
        session_ref: str | None = None,
    ) -> None:
        self._session = session
        self._manager = manager
        self._clock = clock
        self._runtime = runtime
        self._planning_facts = planning_facts
        self._real_mode = real_mode
        self._audit_key = audit_key
        self._session_ref = session_ref

    # ================================================================== lectura
    def count(self) -> int:
        total = self._session.scalar(
            select(func.count())
            .select_from(Job)
            .where(Job.job_type == JobType.PUBLICAR, Job.status == S.PENDIENTE_APROBACION)
        )
        return int(total or 0)

    def list_pending(self, page: int, page_size: int) -> ApprovalPage:
        base = (
            select(Job, PostTarget, Post, MediaFile, Campaign.name, Promotion.title)
            .join(PostTarget, PostTarget.id == Job.post_target_id)
            .join(Post, Post.id == PostTarget.post_id)
            .outerjoin(MediaFile, MediaFile.id == Post.media_id)
            .outerjoin(Campaign, Campaign.id == Post.campaign_id)
            .outerjoin(Promotion, Promotion.id == Post.promotion_id)
            .where(Job.job_type == JobType.PUBLICAR, Job.status == S.PENDIENTE_APROBACION)
        )
        rows = self._session.execute(
            base.order_by(Job.run_at, Post.id, PostTarget.platform)
            .limit(page_size)
            .offset((page - 1) * page_size)
        ).all()
        items = [self._item(_Row(*r)) for r in rows]
        return ApprovalPage(items=items, total=self.count(), page=page, page_size=page_size)

    def get(self, job_id: str) -> ApprovalItem:
        return self._item(self._row(job_id))

    def _row(self, job_id: str) -> _Row:
        found = self._session.execute(
            select(Job, PostTarget, Post, MediaFile, Campaign.name, Promotion.title)
            .join(PostTarget, PostTarget.id == Job.post_target_id)
            .join(Post, Post.id == PostTarget.post_id)
            .outerjoin(MediaFile, MediaFile.id == Post.media_id)
            .outerjoin(Campaign, Campaign.id == Post.campaign_id)
            .outerjoin(Promotion, Promotion.id == Post.promotion_id)
            .where(Job.id == job_id, Job.job_type == JobType.PUBLICAR)
            .execution_options(populate_existing=True)
        ).first()
        if found is None:
            raise NotFoundError("No se encontró esa publicación.")
        return _Row(*found)

    def _fingerprint(self, row: _Row) -> Fingerprint:
        return compute_fingerprint(self._session, row.job.payload, row.job.run_at, row.target.id)

    def _item(self, row: _Row) -> ApprovalItem:
        job, target, post, media = row.job, row.target, row.post, row.media
        payload = job.payload or {}
        extra = post.extra if isinstance(post.extra, dict) else {}
        title = extra.get("titulo")
        adapted = self._runtime.media.locate(post.id, target.platform)
        has_file = adapted is not None and adapted.is_file()
        folder = ASSISTED_FOLDERS.get(target.platform)
        pending_reason = payload.get("motivo_pendiente")
        tipo = (
            _tipo_desde_archivo(adapted if has_file else None)
            if media is None
            else ("imagen" if media.media_type is MediaType.IMAGEN else "video")
        )
        return ApprovalItem(
            id=job.id,
            post_id=post.id,
            red=target.platform.value.lower(),  # type: ignore[arg-type]
            estado=job.status.value.lower(),
            titulo=title if isinstance(title, str) else None,
            texto=effective_caption(payload, post, target.platform),
            hashtags=list(effective_hashtags(post, target.platform)),
            programada_para=to_local(job.run_at).isoformat(),
            simulado=not self._real_mode(target.platform),
            campana=row.campaign,
            promocion=row.promotion,
            motivo_eleccion=_choice_reason(extra),
            motivo_pendiente=pending_reason if isinstance(pending_reason, str) else None,
            huella=self._fingerprint(row).huella,
            nombre_archivo=media.name if media is not None else None,
            tipo_archivo=tipo,
            miniatura_url=(
                f"/api/drive/files/{quote(media.drive_file_id, safe='')}/thumbnail"
                if media is not None
                else None
            ),
            archivo_url=f"/api/approvals/{job.id}/archivo" if has_file else None,
            asistida=folder is not None,
            carpeta_asistida=folder,
            musica_disponible=(
                self._runtime.music is not None
                and has_file
                and tipo == "video"
                and job.status in OWNER_EDITABLE
            ),
            musica=_applied_music(extra, target.platform.value),
        )

    # ================================================================== aprobar
    def approve(self, job_id: str, huella: str | None) -> ApproveResponse:
        result = self._manager.approve(
            job_id, session_ref=self._session_ref, expected_huella=huella
        )
        self._session.expire_all()
        row = self._row(job_id)
        package = self._deliver_package(row, result.huella)
        return ApproveResponse(
            id=job_id, estado=result.job.status.value.lower(), huella=result.huella, paquete=package
        )

    def approve_batch(self, entries: list[BatchEntry]) -> BatchResponse:
        """Cada elemento se aprueba con SU huella; un fallo no afecta a los demás."""
        results: list[BatchResult] = []
        seen: set[str] = set()
        for entry in entries:
            if entry.id in seen:
                results.append(
                    BatchResult(id=entry.id, aprobada=False, error="La publicación se repite.")
                )
                continue
            seen.add(entry.id)
            try:
                done = self.approve(entry.id, entry.huella)
                results.append(BatchResult(id=entry.id, aprobada=True, estado=done.estado))
            except (ConflictError, NotFoundError, ValidationAppError) as exc:
                results.append(BatchResult(id=entry.id, aprobada=False, error=exc.message))
        return BatchResponse(resultados=results, aprobadas=sum(1 for r in results if r.aprobada))

    def _deliver_package(self, row: _Row, huella: str) -> PackageResult | None:
        """WhatsApp/TikTok (asistidos): el paquete se deja listo SOLO después de aprobar."""
        folder = ASSISTED_FOLDERS.get(row.target.platform)
        if folder is None:
            return None
        label = PLATFORM_LABELS[row.target.platform]
        package = AssistedPackage(
            job_id=row.job.id,
            platform=row.target.platform,
            folder=folder,
            text=effective_caption(row.job.payload, row.post, row.target.platform) or "",
            hashtags=effective_hashtags(row.post, row.target.platform),
            media_path=self._runtime.media.locate(row.post.id, row.target.platform),
            huella=huella,
        )
        reference: str | None = None
        failure: str | None = None
        try:
            reference = self._runtime.packages.deliver(package)
        except Exception:
            failure = "falló al dejar el paquete"
        delivered = reference is not None
        if delivered:
            detail = f"El paquete quedó listo en la carpeta «{folder}» de Drive."
        elif failure is not None:
            detail = (
                f"No se pudo dejar el paquete de {label} en «{folder}». Inténtelo de nuevo desde "
                "Drive o avise al soporte."
            )
        else:
            detail = (
                f"La carpeta «{folder}» de Drive aún no está conectada; el paquete de {label} "
                "no se dejó. Publique desde el celular con el texto y el archivo de esta pantalla."
            )
        AuditService(self._session, self._clock, self._audit_key).record(
            actor=ACTOR,
            action="approval.package",
            entity_type="job",
            entity_id=row.job.id,
            payload={
                "sesion": self._session_ref,
                "carpeta": folder,
                "entregado": delivered,
                "referencia": reference,
                "huella": huella,
            },
        )
        self._session.commit()
        return PackageResult(carpeta=folder, entregado=delivered, detalle=detail)

    # ================================================================== rechazar y editar
    def reject(self, job_id: str, motivo: str | None) -> RejectResponse:
        snap = self._manager.reject(job_id, motivo=motivo, session_ref=self._session_ref)
        self._retire_package(job_id)  # F-01: lo rechazado no queda «Listo para publicar»
        return RejectResponse(id=job_id, estado=snap.status.value.lower())

    def edit_text(self, job_id: str, text: str) -> TextResponse:
        """El texto pasa OBLIGATORIAMENTE por ``CopyValidator``; si falla no se guarda nada."""
        row = self._row(job_id)
        if row.job.status not in OWNER_EDITABLE:
            ApprovalManager.ensure_editable(row.job)  # lanza el 409 adecuado
        clean = text.strip()
        now = self._clock.now()
        context = PublishContext(
            job_id=row.job.id,
            post_id=row.post.id,
            target_id=row.target.id,
            platform=row.target.platform,
            caption=clean,
            hashtags=effective_hashtags(row.post, row.target.platform),
            media_id=row.post.media_id,
            promotion_id=row.post.promotion_id,
            campaign_id=row.post.campaign_id,
            scheduled_for=row.target.scheduled_for,
        )
        facts = DbFactsProvider(self._base_facts())(self._session, context, now)
        report = CopyValidator(self._clock).validate(
            row.target.platform, clean, "", list(context.hashtags), facts, now=now,
            require_cta=False,
        )  # fmt: skip
        if not report.ok:
            reasons = "; ".join(_capital(_RULE_PREFIX.sub("", r)) for r in report.reasons)
            label = PLATFORM_LABELS[row.target.platform]
            raise TextRejectedError(
                f"El texto no pasó la revisión de contenido para {label}: {reasons}. "
                "No se guardó; corríjalo e inténtelo de nuevo."
            )
        was_approved = row.job.status is not S.PENDIENTE_APROBACION
        self._manager.set_text(job_id, clean, session_ref=self._session_ref)
        self._session.expire_all()
        self._retire_package(job_id)  # F-01: el paquete del texto anterior se retira de Drive
        message = (
            "Guardamos el texto. Como la publicación ya estaba aprobada, debe aprobarla de nuevo."
            if was_approved
            else "Guardamos el texto. Recuerde aprobar la publicación para que salga."
        )
        return TextResponse(item=self.get(job_id), mensaje=message)

    def _retire_package(self, job_id: str) -> None:
        try:
            self._runtime.packages.retire(job_id)
        except Exception:
            logger.warning("No se pudo retirar el paquete asistido de Drive")

    def _base_facts(self) -> AuthorizedFacts | Callable[[], AuthorizedFacts]:
        if self._runtime.facts_provider is not None:
            return self._runtime.facts_provider
        if self._planning_facts is not None:
            return self._planning_facts
        return AuthorizedFacts()

    # ================================================================== vista previa del archivo
    def adapted_file(self, job_id: str) -> tuple[Path, str]:
        """Archivo adaptado servido desde el mismo origen (solo tipos de imagen/video conocidos)."""
        row = self._row(job_id)
        path = self._runtime.media.locate(row.post.id, row.target.platform)
        media_type = _PREVIEW_TYPES.get(path.suffix.lower()) if path is not None else None
        if path is None or not path.is_file() or media_type is None:
            raise NotFoundError("La vista previa del archivo no está disponible.")
        extra = row.post.extra if isinstance(row.post.extra, dict) else {}
        redes = extra.get("redes") if isinstance(extra.get("redes"), dict) else {}
        meta = redes.get(row.target.platform.value) if isinstance(redes, dict) else None
        adapt = meta.get("adaptacion") if isinstance(meta, dict) else None
        expected = adapt.get("sha256") if isinstance(adapt, dict) else None
        if isinstance(expected, str) and expected and _sha256_file(path) != expected:
            raise ConflictError(
                "El archivo de la vista previa no coincide con el que se aprobaría. "
                "Actualice la pantalla.",
                code="archivo_cambio",
            )
        guessed = mimetypes.guess_type(path.name)[0]
        return path, media_type or guessed or "application/octet-stream"

    # ================================================================== ajuste
    def config(self) -> ApprovalConfig:
        stored = SettingsRepository(self._session).get(SETTING_APPROVAL)
        active = stored is None or stored.value is not False
        return ApprovalConfig(
            activa=active, desactivar_disponible=self._runtime.confirmation is not None
        )

    def enable(self) -> ApprovalConfig:
        self._write_setting(True, "approval.setting.enabled")
        return self.config()

    def disable(self, code: str | None) -> ApprovalConfig:
        """Solo con el código de confirmación (F7-04). Sin verificador: 409, nunca se apaga."""
        verifier = self._runtime.confirmation
        if verifier is None:
            self._audit_refused_disable("sin_verificador")
            raise ConflictError(DISABLE_UNAVAILABLE_MESSAGE, code="requiere_codigo_confirmacion")
        if not code or not verifier.verify(
            code, "desactivar_aprobacion", session_ref=self._session_ref
        ):
            self._audit_refused_disable("codigo_incorrecto")
            raise ConfirmationRequiredError(
                "El código de confirmación falta o no es correcto. La aprobación sigue activa."
            )
        self._write_setting(False, "approval.setting.disabled")
        return self.config()

    def _audit_refused_disable(self, why: str) -> None:
        """Un intento de desactivar sin código también queda registrado (y la aprobación sigue)."""
        AuditService(self._session, self._clock, self._audit_key).record(
            actor=ACTOR,
            action="approval.setting.disable_refused",
            entity_type="settings",
            entity_id=SETTING_APPROVAL,
            payload={"sesion": self._session_ref, "motivo": why},
        )
        self._session.commit()

    def _write_setting(self, value: bool, action: str) -> None:
        repo = SettingsRepository(self._session)
        before = self.config().activa
        _, _, description = SETTINGS_REGISTRY[SETTING_APPROVAL]
        repo.upsert(SETTING_APPROVAL, value, description)
        AuditService(self._session, self._clock, self._audit_key).record(
            actor=ACTOR,
            action=action,
            entity_type="settings",
            entity_id=SETTING_APPROVAL,
            payload={"sesion": self._session_ref, "antes": before, "despues": value},
        )
        self._session.commit()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()
