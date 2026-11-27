"""Vocabulario de la analítica: nombres de métricas, referencia a una publicación y lecturas."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Final

from app.models.enums import Platform

#: Nombres normalizados guardados en ``metrics.name`` y su etiqueta en español.
METRIC_LABELS: Final[dict[str, str]] = {
    "reach": "alcance",
    "interactions": "interacciones",
    "saves": "guardados",
    "comments": "comentarios",
    "shares": "compartidos",
    "views": "vistas",
    "clicks": "clics",
}
METRIC_KEYS: Final[tuple[str, ...]] = tuple(METRIC_LABELS)

#: Redes cuyas métricas se leen por API (vía el puerto ``MetricsSource``).
API_PLATFORMS: Final[frozenset[Platform]] = frozenset({Platform.FACEBOOK, Platform.INSTAGRAM})
#: Redes asistidas: el dueño registra las métricas a mano.
MANUAL_PLATFORMS: Final[frozenset[Platform]] = frozenset({Platform.TIKTOK, Platform.WHATSAPP})

MAX_METRIC_VALUE: Final[int] = 1_000_000_000


class MetricsUnavailableError(Exception):
    """La red no entregó métricas para esa publicación (todavía o nunca)."""


@dataclass(frozen=True)
class PostRef:
    """Referencia a una publicación ya hecha (lo único que recibe la fuente de métricas)."""

    post_target_id: int
    platform: Platform
    external_id: str
    published_at: datetime


@dataclass(frozen=True)
class MetricsReading:
    """Lectura de una publicación. Un valor ``None`` significa "no disponible"."""

    values: Mapping[str, float | None]
    simulated: bool = False
