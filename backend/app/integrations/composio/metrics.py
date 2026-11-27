"""Métricas básicas (solo lectura) de publicaciones hechas por Composio, para la Fase 9.

``ComposioMetricsSource.fetch(post_ref)`` llama a ``INSTAGRAM_GET_IG_MEDIA_INSIGHTS`` o
``FACEBOOK_GET_POST_INSIGHTS``. No guarda nada ni construye analítica: devuelve tipos claros.
Facebook solo expone ``post_media_view`` y ``post_total_media_view_unique`` (las métricas
antiguas se retiraron el 15-nov-2025); Instagram expone views, reach, saved, likes, comments,
shares y total_interactions (periodo ``lifetime``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.integrations.composio import constants as c
from app.integrations.composio.errors import ComposioError, ComposioNotConfiguredError
from app.integrations.composio.runtime import ComposioRuntime, run_sync
from app.models.enums import Platform

IG_METRICS = "views,reach,saved,likes,comments,shares,total_interactions"
FB_METRICS = "post_media_view,post_total_media_view_unique"
_IG_MAP = {
    "views": "views",
    "reach": "reach",
    "saved": "saves",
    "likes": "likes",
    "comments": "comments",
    "shares": "shares",
    "total_interactions": "total_interactions",
}
_FB_MAP = {"post_media_view": "views", "post_total_media_view_unique": "reach"}


class MetricsUnavailableError(ComposioError):
    """No se pudieron leer las métricas (cuenta no elegida, Composio o la red no responden)."""


@dataclass(frozen=True)
class PostRef:
    """Referencia a una publicación ya verificada (``post_targets.external_id``)."""

    platform: Platform
    external_id: str


@dataclass(frozen=True)
class PostMetrics:
    platform: Platform
    external_id: str
    fetched_at: datetime
    views: int | None = None
    reach: int | None = None
    likes: int | None = None
    comments: int | None = None
    shares: int | None = None
    saves: int | None = None
    total_interactions: int | None = None
    #: Métricas recibidas que no están en el mapa anterior (por si la red añade más).
    extra: dict[str, int] = field(default_factory=dict)


def parse_insights(platform: Platform, data: Any) -> dict[str, int]:
    """Convierte la respuesta de insights (lista de ``{name, values|total_value}``) en enteros."""
    found: dict[str, int] = {}
    _collect(data, found, 0)
    return found


def _collect(data: Any, found: dict[str, int], depth: int) -> None:
    if depth > 6:
        return
    if isinstance(data, dict):
        name = data.get("name")
        if isinstance(name, str):
            value = _value_of(data)
            if value is not None:
                found.setdefault(name, value)
        for child in data.values():
            _collect(child, found, depth + 1)
    elif isinstance(data, list):
        for item in data[:50]:
            _collect(item, found, depth + 1)


def _value_of(entry: dict[str, Any]) -> int | None:
    total = entry.get("total_value")
    if isinstance(total, dict) and _is_int(total.get("value")):
        return int(total["value"])
    values = entry.get("values")
    if isinstance(values, list) and values:
        last = values[-1]
        if isinstance(last, dict) and _is_int(last.get("value")):
            return int(last["value"])
    return int(entry["value"]) if _is_int(entry.get("value")) else None


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


class ComposioMetricsSource:
    def __init__(self, runtime: ComposioRuntime) -> None:
        self._rt = runtime

    def fetch(self, post_ref: PostRef) -> PostMetrics:
        """Versión síncrona (la usan los trabajos del planificador)."""
        return run_sync(self.fetch_async(post_ref))

    async def fetch_async(self, post_ref: PostRef) -> PostMetrics:
        if post_ref.platform not in (Platform.FACEBOOK, Platform.INSTAGRAM):
            raise MetricsUnavailableError("Esta red no tiene métricas por Composio.")
        account = self._rt.settings.get(post_ref.platform)
        if account is None or not account.usable:
            raise MetricsUnavailableError("No hay una cuenta de Composio utilizable para esta red.")
        if post_ref.platform is Platform.INSTAGRAM:
            slug, args = (
                c.IG_INSIGHTS,
                {"ig_media_id": post_ref.external_id, "metric": IG_METRICS, "period": "lifetime"},
            )
            mapping = _IG_MAP
        else:
            slug, args = (
                c.FB_POST_INSIGHTS,
                {"post_id": post_ref.external_id, "metric": FB_METRICS},
            )
            mapping = _FB_MAP
        try:
            async with self._rt.open_client(c.READ_TIMEOUT) as client:
                result = await client.execute(
                    slug, args, connected_account_id=account.connected_account_id
                )
        except ComposioNotConfiguredError as exc:
            raise MetricsUnavailableError("Falta la clave de Composio.") from exc
        except ComposioError as exc:
            raise MetricsUnavailableError("No se pudieron leer las métricas.") from exc
        raw = parse_insights(post_ref.platform, result.data)
        mapped: dict[str, int] = {}
        extra: dict[str, int] = {}
        for name, value in raw.items():
            if name in mapping:
                mapped[mapping[name]] = value
            else:
                extra[name] = value
        return PostMetrics(
            platform=post_ref.platform,
            external_id=post_ref.external_id,
            fetched_at=self._rt.clock.now(),
            extra=extra,
            **mapped,
        )
