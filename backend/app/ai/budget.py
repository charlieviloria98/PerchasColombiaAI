"""Compuerta de presupuesto por llamada HTTP (M-02, F5-07).

El proveedor llama a ``current_gate()`` ANTES de cada petición (incluidos el reintento por
truncamiento y los reintentos por errores transitorios): ``reserve`` es atómico (candado de
proceso + lectura del gasto real) y descuenta el costo MÁXIMO estimado; ``settle`` ajusta la
reserva al costo real. Se usa un ``ContextVar`` para no cambiar el puerto ``TextProvider``.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Protocol


class BudgetGate(Protocol):
    def reserve(self, estimate_micro: int) -> int:
        """Reserva el costo máximo. Lanza ``AIBudgetExceededError`` si no cabe en el tope."""
        ...

    def settle(self, reserved_micro: int, actual_micro: int) -> None:
        """Cambia la reserva por el costo real (0 si la petición no se facturó)."""
        ...


_GATE: ContextVar[BudgetGate | None] = ContextVar("perchas_ai_budget_gate", default=None)


def current_gate() -> BudgetGate | None:
    return _GATE.get()


@contextmanager
def use_gate(gate: BudgetGate) -> Iterator[None]:
    token = _GATE.set(gate)
    try:
        yield
    finally:
        _GATE.reset(token)
