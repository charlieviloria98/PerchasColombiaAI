"""Publicador de las redes ASISTIDAS (WhatsApp y TikTok; ADR-009, ADR-023) para el modo real.

La app no publica en esas redes: al aprobar deja el paquete (archivo adaptado + texto) en la
carpeta de Drive «Para WhatsApp» / «Para TikTok» (``ApprovalsAssistedAdapter``) y el dueño publica
desde el celular. Sin este puerto, en modo real el motor no encontraría un publicador para esas
redes y marcaría el trabajo como fallido aunque el paquete ya esté listo.

``AssistedPublisher`` NO publica nada fuera de Drive: al llegar la franja solo comprueba que el
paquete de ESE trabajo se dejó (estado guardado por ``AssistedPackageService``) y entonces cierra
el trabajo con la marca «Listo para publicar a mano» (F-12): ``external_id`` con prefijo
``asistido-`` y etiqueta ``LISTO_PARA_PUBLICAR_A_MANO``. NO es una publicación real y la analítica
la excluye (``is_assisted_external_id``). Si el paquete no se dejó,
el trabajo falla con un mensaje claro: nunca se declara entregado algo que no lo está.
"""

from __future__ import annotations

from typing import Final

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.integrations.base import (
    ContainerResult,
    PermanentPublishError,
    PublishRequest,
    PublishResult,
    RemoteState,
    RemoteStatus,
)
from app.integrations.composio.state import fingerprint
from app.models.publishing import Job
from app.services.assisted_package_service import AssistedPackageService
from app.services.assisted_ports import ASSISTED_EXTERNAL_PREFIX, MANUAL_READY_LABEL

LABEL: Final[str] = MANUAL_READY_LABEL


class AssistedPublisher:
    is_simulator = False

    def __init__(self, service: AssistedPackageService, factory: sessionmaker[Session]) -> None:
        self._service = service
        self._factory = factory

    def _delivered(self, idempotency_key: str) -> bool:
        """F-01: solo vale el paquete de la HUELLA aprobada vigente del trabajo."""
        with self._factory() as session:
            job = session.scalars(select(Job).where(Job.idempotency_key == idempotency_key)).first()
            if job is None:
                return False
            approval = (job.payload or {}).get("aprobacion")
            huella = approval.get("huella") if isinstance(approval, dict) else None
            job_id = job.id
        return isinstance(huella, str) and self._service.delivered_for(job_id, huella)

    def create_container(self, request: PublishRequest) -> ContainerResult:
        return ContainerResult(container_id=f"ASIST-{fingerprint(request.idempotency_key)[:16]}")

    def publish(self, request: PublishRequest) -> PublishResult:
        if not self._delivered(request.idempotency_key):
            raise PermanentPublishError(
                "El paquete para publicar a mano no se dejó en Drive; revise la carpeta "
                "«Para WhatsApp» / «Para TikTok» o vuelva a aprobar."
            )
        # F-12: NO es una publicación real; el prefijo ``asistido-`` y la etiqueta lo marcan.
        return PublishResult(
            external_id=f"{ASSISTED_EXTERNAL_PREFIX}{fingerprint(request.idempotency_key)[:16]}",
            simulated=False,
            label=MANUAL_READY_LABEL,
        )

    def get_status(self, idempotency_key: str, external_id: str | None = None) -> RemoteStatus:
        if self._delivered(idempotency_key):
            return RemoteStatus(
                RemoteState.PUBLICADO,
                external_id=f"{ASSISTED_EXTERNAL_PREFIX}{fingerprint(idempotency_key)[:16]}",
            )
        return RemoteStatus(RemoteState.NO_PUBLICADO)
