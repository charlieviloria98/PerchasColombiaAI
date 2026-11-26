"""Puerto ``ContentPlanner``: el planificador de contenido llega en la Fase 6.

El motor ya ejecuta trabajos encolados y, en cada franja de ``horarios``, llama a
``plan_for_slot``. Con ``NullContentPlanner`` (la única implementación de esta fase) no se
genera nada: el tick diario queda listo para enchufar la Fase 6 sin tocar el motor.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from app.models.enums import Platform


@dataclass(frozen=True)
class PlannedItem:
    """Un destino de publicación decidido por el planificador para una franja."""

    post_id: int
    post_target_id: int
    platform: Platform


class ContentPlanner(Protocol):
    def plan_for_slot(self, slot: datetime) -> Sequence[PlannedItem]:
        """Decide qué publicar en la franja ``slot`` (instante UTC). Puede devolver vacío."""
        ...


class NullContentPlanner:
    """No genera nada (Fase 6 pendiente)."""

    def plan_for_slot(self, slot: datetime) -> Sequence[PlannedItem]:
        return ()
