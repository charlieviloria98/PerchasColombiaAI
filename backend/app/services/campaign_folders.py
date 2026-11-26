"""Puerto ``CampaignFolderPort``: carpeta ``Campañas/AAAA/MM`` de cada campaña en Drive.

La implementación real (Drive, Fase 3) se conecta desde fuera. Mientras tanto
``NullCampaignFolderPort`` no crea nada y el servicio solo guarda la ruta deseada.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class CampaignFolderRef:
    """Carpeta que el puerto aseguró (``folder_id`` puede faltar si no se conoce)."""

    path: str
    folder_id: str | None = None


class CampaignFolderPort(Protocol):
    def ensure(self, year: int, month: int) -> CampaignFolderRef | None:
        """Crea (idempotente) ``Campañas/<year>/<MM>`` y devuelve la referencia, o ``None``."""
        ...


class NullCampaignFolderPort:
    """Sin Drive conectado: no se crea ninguna carpeta."""

    def ensure(self, year: int, month: int) -> CampaignFolderRef | None:
        return None


def month_path(year: int, month: int) -> str:
    """Ruta lógica ``Campañas/AAAA/MM`` (Prompt maestro, sección 15)."""
    return f"Campañas/{year:04d}/{month:02d}"
