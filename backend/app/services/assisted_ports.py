"""Puerto y tipos de los paquetes asistidos (WhatsApp, ADR-009; TikTok, ADR-023).

En estas redes la app NO publica: deja en Drive el archivo adaptado y el texto, y el dueño
publica a mano desde el celular. El trabajo queda "listo para publicar a mano".

Si el módulo de aprobaciones define su propio ``AssistedPackagePort``, basta con que
``AssistedPackageService`` (que ya cumple ``prepare``) se registre como su implementación; este
módulo no depende de él.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol, runtime_checkable

from app.media.results import AdaptationResult
from app.models.enums import Platform


class AssistedStatus(enum.StrEnum):
    LISTO_PARA_PUBLICAR_A_MANO = "LISTO_PARA_PUBLICAR_A_MANO"


@dataclass(frozen=True)
class AssistedPackageRequest:
    """Un trabajo APROBADO de WhatsApp o TikTok."""

    idempotency_key: str
    platform: Platform
    scheduled_for: datetime
    #: Franja horaria legible (p. ej. ``10-00``); se sanea para el nombre del archivo.
    slot_label: str
    category: str
    #: Texto FINAL aprobado (leyenda + etiquetas), el que el dueño pegará al publicar.
    caption: str
    media: AdaptationResult


@dataclass(frozen=True)
class AssistedPackageResult:
    platform: Platform
    status: AssistedStatus
    folder_id: str
    folder_name: str
    base_name: str
    media_file_id: str
    text_file_id: str
    #: ``True`` si en esta llamada se subió algo (``False`` = ya estaba listo, idempotente).
    created: bool


@runtime_checkable
class AssistedPackagePort(Protocol):
    def prepare(self, request: AssistedPackageRequest) -> AssistedPackageResult:
        """Deja el paquete en Drive (idempotente) y lo marca como listo para publicar a mano."""
        ...
