"""Fuente de métricas SIMULADA: números deterministas derivados del ID externo (sin red)."""

from __future__ import annotations

import hashlib

from app.analytics.domain import MetricsReading, PostRef
from app.models.enums import Platform


class SimulatedMetricsSource:
    """SIMULADOR: no consulta ninguna red. Misma publicación, mismas cifras."""

    @property
    def is_simulated(self) -> bool:
        return True

    def fetch(self, post_ref: PostRef) -> MetricsReading:
        digest = hashlib.sha256(
            f"{post_ref.platform.value}|{post_ref.external_id}".encode()
        ).digest()
        reach = 200 + int.from_bytes(digest[0:2], "big") % 1800
        interactions = reach * (3 + digest[2] % 12) // 100
        values: dict[str, float | None] = {
            "reach": float(reach),
            "interactions": float(interactions),
            "saves": float(interactions * (digest[3] % 30) // 100),
            "comments": float(interactions * (digest[4] % 20) // 100),
            "shares": float(interactions * (digest[5] % 15) // 100),
            "views": float(reach + reach * (digest[6] % 50) // 100),
            "clicks": float(reach * (digest[7] % 6) // 100),
        }
        if post_ref.platform is Platform.FACEBOOK:
            values["saves"] = None  # Facebook no entrega "guardados": se marca no disponible
        return MetricsReading(values=values, simulated=True)
