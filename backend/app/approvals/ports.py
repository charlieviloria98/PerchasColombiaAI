"""Puertos de la aprobación (se enchufan desde fuera; hay una implementación nula de cada uno).

* ``AdaptedMediaPort``: dónde está la COPIA ADAPTADA que se publicaría (vista previa). El
  procesador multimedia (Fase 4) crea copias temporales y la Fase 6 guarda solo sus metadatos;
  mientras nadie entregue la ruta, el panel muestra la miniatura de Drive.
* ``AssistedPackagePort``: WhatsApp y TikTok son asistidos (ADR-009, ADR-023): aprobar significa
  dejar el paquete (archivo + texto) en la carpeta de Drive "Para WhatsApp" / "Para TikTok".
  El adaptador de carpetas de Drive aún no existe: la implementación nula no entrega nada.
* ``ConfirmationVerifier``: el código de confirmación de 6 dígitos de F7-04, que aún no existe.
  Sin verificador NO se puede desactivar la aprobación por publicación.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Final, Protocol

from app.models.enums import Platform

#: Carpeta de Drive donde se deja el paquete de cada red asistida.
ASSISTED_FOLDERS: Final[dict[Platform, str]] = {
    Platform.WHATSAPP: "Para WhatsApp",
    Platform.TIKTOK: "Para TikTok",
}


class AdaptedMediaPort(Protocol):
    def locate(self, post_id: int, platform: Platform) -> Path | None:
        """Ruta local de la copia adaptada de esa red, o ``None`` si no está disponible."""
        ...


class NullAdaptedMedia:
    """Sin procesador multimedia conectado: no hay archivo adaptado que mostrar."""

    def locate(self, post_id: int, platform: Platform) -> Path | None:
        return None


@dataclass(frozen=True)
class AssistedPackage:
    """Lo que se deja listo para que el dueño publique desde el celular."""

    job_id: str
    platform: Platform
    folder: str  # "Para WhatsApp" | "Para TikTok"
    text: str
    hashtags: tuple[str, ...]
    media_path: Path | None
    huella: str


class AssistedPackagePort(Protocol):
    def deliver(self, package: AssistedPackage) -> str | None:
        """Deja el paquete en la carpeta de Drive; devuelve su referencia o ``None`` si no pudo."""
        ...

    def retire(self, job_id: str) -> None:
        """Retira de Drive el paquete de ese trabajo si ya no está aprobado (F-01). No lanza."""
        ...


class NullAssistedPackagePort:
    """Sin adaptador de carpetas de Drive: no se entrega nada (queda anotado en la auditoría)."""

    def deliver(self, package: AssistedPackage) -> str | None:
        return None

    def retire(self, job_id: str) -> None:
        return None


class ConfirmationVerifier(Protocol):
    """Verifica el código de confirmación de un solo uso (F7-04)."""

    def verify(self, code: str, action: str, *, session_ref: str | None = None) -> bool: ...
