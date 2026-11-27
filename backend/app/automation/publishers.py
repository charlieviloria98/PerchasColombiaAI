"""Selección del publicador: mientras ``modo_real`` sea false SOLO se usa el simulador (T-43).

La decisión se toma en cada publicación leyendo la BD (fallo seguro: cualquier duda => simulador),
no al construir el motor. Aunque haya adaptadores reales registrados, con ``modo_real=false``
nunca se invocan.
"""

from __future__ import annotations

from collections.abc import Mapping

from app.core.real_mode import RealModeFn
from app.integrations.base import PublisherPort, PublisherUnavailableError
from app.models.enums import Platform


class PublisherRegistry:
    def __init__(
        self,
        simulator: PublisherPort,
        real_mode: RealModeFn,
        real_publishers: Mapping[Platform, PublisherPort] | None = None,
    ) -> None:
        if not simulator.is_simulator:
            raise ValueError("El publicador por defecto debe ser el simulador (is_simulator=True)")
        self._simulator = simulator
        self._real_mode = real_mode
        self._real: dict[Platform, PublisherPort] = dict(real_publishers or {})

    def resolve(self, platform: Platform) -> PublisherPort:
        """Publicador a usar AHORA para ``platform``."""
        try:
            real = bool(self._real_mode(platform))
        except Exception:
            real = False  # fallo seguro
        if not real:
            return self._simulator
        adapter = self._real.get(platform)
        if adapter is None:
            raise PublisherUnavailableError(
                f"No hay una cuenta conectada para {platform.value}; no se publicará "
                "en modo real sin ella."
            )
        return adapter
