"""Máquina de estados explícita de los trabajos (sección 11 del prompt).

::

    PENDIENTE_APROBACION -> PROGRAMADO -> PROCESANDO -> PUBLICADO
        |    ^                   |             |-> FALLIDO -(reintento manual)-> REPROGRAMADO
        |    |                   |             |-> REPROGRAMADO -> PROCESANDO ...
        |    +-------------------+-------------+  (cambió algo o falta la aprobación)
        +-> OMITIDO (rechazada, o llegó la hora sin aprobar)

Aprobación del dueño (ADR-021): un trabajo de publicación NACE en ``PENDIENTE_APROBACION`` y solo
pasa a ``PROGRAMADO`` cuando el dueño lo aprueba. Si después cambia algo (texto, archivo,
promoción) o falta la aprobación, vuelve a ``PENDIENTE_APROBACION`` desde ``PROGRAMADO``,
``REPROGRAMADO`` o ``PROCESANDO``. ``PUBLICADO`` y ``OMITIDO`` son terminales. Cualquier otra
transición lanza ``InvalidTransitionError``.
"""

from __future__ import annotations

from typing import Final

from app.core.errors import AppError
from app.models.enums import PublishStatus as S

ALLOWED_TRANSITIONS: Final[dict[S, frozenset[S]]] = {
    S.PENDIENTE: frozenset({S.PROGRAMADO, S.OMITIDO, S.PENDIENTE_APROBACION}),
    S.PENDIENTE_APROBACION: frozenset({S.PROGRAMADO, S.OMITIDO}),
    S.PROGRAMADO: frozenset({S.PROCESANDO, S.REPROGRAMADO, S.OMITIDO, S.PENDIENTE_APROBACION}),
    S.PROCESANDO: frozenset(
        {S.PUBLICADO, S.FALLIDO, S.REPROGRAMADO, S.OMITIDO, S.PENDIENTE_APROBACION}
    ),
    S.REPROGRAMADO: frozenset({S.PROCESANDO, S.OMITIDO, S.PENDIENTE_APROBACION}),
    S.FALLIDO: frozenset({S.REPROGRAMADO}),
    S.PUBLICADO: frozenset(),
    S.OMITIDO: frozenset(),
}

TERMINAL: Final[frozenset[S]] = frozenset({S.PUBLICADO, S.OMITIDO})
CLAIMABLE: Final[frozenset[S]] = frozenset({S.PROGRAMADO, S.REPROGRAMADO})
ACTIVE: Final[frozenset[S]] = frozenset(
    {S.PENDIENTE, S.PENDIENTE_APROBACION, S.PROGRAMADO, S.PROCESANDO, S.REPROGRAMADO}
)  # = estados del índice único parcial (migración 0008)
QUEUED: Final[frozenset[S]] = frozenset(
    {S.PENDIENTE, S.PENDIENTE_APROBACION, S.PROGRAMADO, S.REPROGRAMADO, S.PROCESANDO}
)
#: Estados desde los que el dueño puede revocar o editar antes de que el motor publique.
OWNER_EDITABLE: Final[frozenset[S]] = frozenset(
    {S.PENDIENTE_APROBACION, S.PROGRAMADO, S.REPROGRAMADO}
)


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
