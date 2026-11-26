"""Tipos de resultado de la adaptación (los consume la Fase 6)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path


class AdaptStatus(StrEnum):
    """Estado de una adaptación."""

    ADAPTED = "adaptado"
    NOT_ADAPTABLE = "no_adaptable"


class PadStyle(StrEnum):
    """Cómo se rellena el espacio al ajustar la proporción (nunca se recorta)."""

    BLUR = "desenfoque"
    SOLID = "color_neutro"


@dataclass(frozen=True)
class AdaptationResult:
    """Resultado de adaptar un archivo a un perfil.

    Si ``status`` es ``NOT_ADAPTABLE`` no hay copia: la publicación en esa red se omite
    y se registra ``reason`` (en español). Si es ``ADAPTED``, ``output_path`` es una copia
    temporal con nombre UUID dentro del directorio de trabajo.
    """

    status: AdaptStatus
    profile_key: str
    reason: str | None = None
    reason_code: str | None = None
    output_path: Path | None = None
    sha256: str | None = None
    size_bytes: int | None = None
    width: int | None = None
    height: int | None = None
    duration_s: float | None = None
    mime_type: str | None = None
    #: Rectángulo (x0, y0, x1, y1) donde quedó el contenido ORIGINAL completo.
    content_box: tuple[int, int, int, int] | None = None
    padded: bool = False
    operations: tuple[str, ...] = ()
    source_sha256: str | None = None
    #: Nombre original saneado, solo informativo (nunca usado como ruta).
    source_name: str | None = None
    #: Límites del perfil no confirmados en los informes (se usó un valor conservador).
    unconfirmed_limits: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return self.status is AdaptStatus.ADAPTED
