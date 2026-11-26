"""Máquina de estados explícita de los trabajos (sección 11 del prompt).

::

    PENDIENTE -> PROGRAMADO -> PROCESANDO -> PUBLICADO
                     |             |-> FALLIDO ----(reintento manual)----> REPROGRAMADO
                     |             |-> REPROGRAMADO -> PROCESANDO ...
                     |-> REPROGRAMADO / OMITIDO

``PUBLICADO`` y ``OMITIDO`` son terminales. Cualquier otra transición lanza
``InvalidTransitionError``.
"""

from __future__ import annotations

from typing import Final

from app.core.errors import AppError
from app.models.enums import PublishStatus as S

ALLOWED_TRANSITIONS: Final[dict[S, frozenset[S]]] = {
    S.PENDIENTE: frozenset({S.PROGRAMADO, S.OMITIDO}),
    S.PROGRAMADO: frozenset({S.PROCESANDO, S.REPROGRAMADO, S.OMITIDO}),
    S.PROCESANDO: frozenset({S.PUBLICADO, S.FALLIDO, S.REPROGRAMADO, S.OMITIDO}),
    S.REPROGRAMADO: frozenset({S.PROCESANDO, S.OMITIDO}),
    S.FALLIDO: frozenset({S.REPROGRAMADO}),
    S.PUBLICADO: frozenset(),
    S.OMITIDO: frozenset(),
}

TERMINAL: Final[frozenset[S]] = frozenset({S.PUBLICADO, S.OMITIDO})
CLAIMABLE: Final[frozenset[S]] = frozenset({S.PROGRAMADO, S.REPROGRAMADO})
ACTIVE: Final[frozenset[S]] = frozenset(
    {S.PENDIENTE, S.PROGRAMADO, S.PROCESANDO, S.REPROGRAMADO}
)  # = estados del índice único parcial
QUEUED: Final[frozenset[S]] = frozenset({S.PENDIENTE, S.PROGRAMADO, S.REPROGRAMADO, S.PROCESANDO})


class InvalidTransitionError(AppError):
    status_code = 409
    code = "transicion_invalida"
    message = "El trabajo no puede pasar a ese estado."

    def __init__(self, current: S, target: S) -> None:
        super().__init__(f"Transición no permitida: {current.value} -> {target.value}.")
        self.current = current
        self.target = target


def can_transition(current: S, target: S) -> bool:
    return target in ALLOWED_TRANSITIONS[current]


def assert_transition(current: S, target: S) -> None:
    """Lanza ``InvalidTransitionError`` si la transición no está permitida."""
    if not can_transition(current, target):
        raise InvalidTransitionError(current, target)
