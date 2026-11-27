"""Publicador de las redes ASISTIDAS (WhatsApp y TikTok; ADR-009, ADR-023) para el modo real.

La app no publica en esas redes: al aprobar deja el paquete (archivo adaptado + texto) en la
carpeta de Drive «Para WhatsApp» / «Para TikTok» (``ApprovalsAssistedAdapter``) y el dueño publica
desde el celular. Sin este puerto, en modo real el motor no encontraría un publicador para esas
redes y marcaría el trabajo como fallido aunque el paquete ya esté listo.

``AssistedPublisher`` NO publica nada fuera de Drive: al llegar la franja solo comprueba que el
paquete de ESE trabajo se dejó (estado guardado por ``AssistedPackageService``) y entonces cierra
el trabajo con la etiqueta ``ASISTIDO`` (entregado para publicar a mano). Si el paquete no se dejó,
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

LABEL: Final[str] = "ASISTIDO"


class AssistedPublisher:
    is_simulator = False

    def __init__(self, service: AssistedPackageService, factory: sessionmaker[Session]) -> None:
        self._service = service
        self._factory = factory

    def _delivered(self, idempotency_key: str) -> bool:
        with self._factory() as session:
            job_id = session.scalars(
                select(Job.id).where(Job.idempotency_key == idempotency_key)
            ).first()
        return job_id is not None and self._service.status(job_id) is not None

    def create_container(self, request: PublishRequest) -> ContainerResult:
        return ContainerResult(container_id=f"ASIST-{fingerprint(request.idempotency_key)[:16]}")

    def publish(self, request: PublishRequest) -> PublishResult:
        if not self._delivered(request.idempotency_key):
            raise PermanentPublishError(
                "El paquete para publicar a mano no se dejó en Drive; revise la carpeta "
                "«Para WhatsApp» / «Para TikTok» o vuelva a aprobar."
            )
        return PublishResult(
            external_id=f"asistido-{fingerprint(request.idempotency_key)[:16]}",
            simulated=False,
            label=LABEL,
        )

    def get_status(self, idempotency_key: str, external_id: str | None = None) -> RemoteStatus:
        if self._delivered(idempotency_key):
            return RemoteStatus(
                RemoteState.PUBLICADO,
                external_id=f"asistido-{fingerprint(idempotency_key)[:16]}",
            )
        return RemoteStatus(RemoteState.NO_PUBLICADO)
