"""Adaptador del ``AssistedPackagePort`` de aprobaciones (``app.approvals.ports``).

La aprobación (ADR-021) llama a ``deliver(AssistedPackage)`` DESPUÉS de aprobar un trabajo de
WhatsApp o TikTok. Este adaptador completa lo que el paquete no trae (franja, fecha y categoría,
leídos de la BD por el ``job_id``) y delega en ``AssistedPackageService``. Conexión::

    runtime = ApprovalRuntime(packages=ApprovalsAssistedAdapter(service, factory))

``deliver`` devuelve la referencia ``<carpeta>/<nombre>`` o ``None`` si no pudo (la aprobación lo
anota en la auditoría y avisa al dueño). Nunca lanza.
"""

from __future__ import annotations

import logging
import mimetypes
from collections.abc import Callable

from sqlalchemy.orm import Session, sessionmaker

from app.approvals.ports import AssistedPackage
from app.core.clock import to_local
from app.integrations.composio.tools import compose_text
from app.media.results import AdaptationResult, AdaptStatus
from app.models.content import ContentCategory
from app.models.enums import PublishStatus
from app.models.publishing import Job, Post, PostTarget, ScheduleSlot
from app.services.assisted_package_service import AssistedPackageService
from app.services.assisted_ports import AssistedPackageRequest

logger = logging.getLogger(__name__)


_APPROVED = frozenset(
    {PublishStatus.PROGRAMADO, PublishStatus.REPROGRAMADO, PublishStatus.PROCESANDO}
)


def job_is_approved(factory: sessionmaker[Session]) -> Callable[[str], bool]:
    """Puerta de aprobación (ADR-021) para ``AssistedPackageService``: el trabajo ya salió de
    ``PENDIENTE_APROBACION`` (el dueño lo aprobó) y no está omitido, fallido ni publicado."""

    def check(job_id: str) -> bool:
        with factory() as session:
            job = session.get(Job, job_id)
            return job is not None and job.status in _APPROVED

    return check


class ApprovalsAssistedAdapter:
    def __init__(self, service: AssistedPackageService, factory: sessionmaker[Session]) -> None:
        self._service = service
        self._factory = factory

    def deliver(self, package: AssistedPackage) -> str | None:
        try:
            request = self._build(package)
            if request is None:
                return None
            result = self._service.prepare(request)
        except Exception:
            logger.warning("Paquete asistido: no se pudo dejar el paquete en Drive")
            return None
        return f"{result.folder_name}/{result.base_name}"

    def retire(self, job_id: str) -> None:
        """F-01: retira el paquete si el trabajo se rechazó, se editó o dejó de estar aprobado."""
        try:
            self._service.retire_if_stale(job_id)
        except Exception:
            logger.warning("Paquete asistido: no se pudo retirar el paquete de Drive")

    def _build(self, package: AssistedPackage) -> AssistedPackageRequest | None:
        if package.media_path is None or not package.media_path.is_file():
            return None  # no hay archivo adaptado: no se inventa nada
        with self._factory() as session:
            job = session.get(Job, package.job_id)
            target = (
                session.get(PostTarget, job.post_target_id) if job and job.post_target_id else None
            )
            if job is None or target is None or target.scheduled_for is None:
                return None
            post = session.get(Post, target.post_id)
            slot = session.get(ScheduleSlot, target.slot_id) if target.slot_id else None
            category = (
                session.get(ContentCategory, post.category_id)
                if post is not None and post.category_id
                else None
            )
            scheduled = target.scheduled_for
            slot_label = slot.name if slot is not None else to_local(scheduled).strftime("%H-%M")
            category_name = category.name if category is not None else "Sin categoria"
        mime = mimetypes.guess_type(package.media_path.name)[0] or "application/octet-stream"
        return AssistedPackageRequest(
            idempotency_key=package.job_id,
            huella=package.huella,
            platform=package.platform,
            scheduled_for=scheduled,
            slot_label=slot_label,
            category=category_name,
            caption=compose_text(package.text, package.hashtags),
            media=AdaptationResult(
                status=AdaptStatus.ADAPTED,
                profile_key="asistido",
                output_path=package.media_path,
                mime_type=mime,
            ),
        )
