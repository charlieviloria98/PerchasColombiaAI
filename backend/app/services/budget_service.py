"""Presupuesto semanal de publicidad (pesos colombianos enteros).

Es SOLO un registro y un tope (ADR-004, F6-04): ningún código de la app llama a la Marketing API
ni compra anuncios. ``BudgetGuard.check`` lo consulta la IA (Fase 9) antes de proponer gasto.
La semana va de lunes 00:00 a domingo 23:59 en America/Bogota.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session, sessionmaker

from app.core.audit import AuditService
from app.core.clock import Clock
from app.core.config import TIMEZONE
from app.core.errors import ValidationAppError
from app.models.ai_analytics import AdBudgetWeek
from app.repositories.budget_repository import BudgetRepository
from app.schemas.budget import MAX_COP, BudgetResponse


def week_start_of(moment_clock: Clock, tz: str = TIMEZONE) -> date:
    """Lunes (fecha local) de la semana en curso."""
    local = moment_clock.now().astimezone(ZoneInfo(tz)).date()
    return local - timedelta(days=local.weekday())


@dataclass(frozen=True)
class BudgetCheck:
    """Resultado de ``BudgetGuard.check``."""

    allowed: bool
    requested_cop: int
    available_cop: int
    reason: str


class BudgetService:
    def __init__(
        self,
        session: Session,
        clock: Clock,
        *,
        audit_key: bytes | None = None,
        session_ref: str | None = None,
    ) -> None:
        self._session = session
        self._clock = clock
        self._repo = BudgetRepository(session)
        self._audit = AuditService(session, clock, audit_key)
        self._session_ref = session_ref

    # ------------------------------------------------------------------ lectura
    def current(self) -> BudgetResponse:
        """Tope y gasto de la semana. Sin fila propia se hereda el tope y el gasto es 0."""
        start = week_start_of(self._clock)
        row = self._repo.week(start)
        if row is not None:
            return BudgetResponse(semanal_cop=row.budget_cop, usado_cop=row.spent_cop)
        previous = self._repo.latest_before(start)
        return BudgetResponse(
            semanal_cop=previous.budget_cop if previous is not None else 0, usado_cop=0
        )

    # ------------------------------------------------------------------ escritura
    def set(self, weekly_cop: int, used_cop: int | None = None) -> BudgetResponse:
        before = self.current()
        row = self._row_for_update()
        row.budget_cop = weekly_cop
        if used_cop is not None:
            row.spent_cop = used_cop
        self._record(
            "budget.update",
            {
                "antes": before.model_dump(),
                "despues": {"semanal_cop": row.budget_cop, "usado_cop": row.spent_cop},
            },
        )
        self._session.commit()
        return BudgetResponse(semanal_cop=row.budget_cop, usado_cop=row.spent_cop)

    def register_spend(self, amount_cop: int, note: str | None = None) -> BudgetResponse:
        """Suma un gasto manual a la semana. Registra aunque supere el tope (es un hecho)."""
        if isinstance(amount_cop, bool) or amount_cop <= 0 or amount_cop > MAX_COP:
            raise ValidationAppError("El monto debe ser un número entero de pesos mayor que cero.")
        row = self._row_for_update()
        row.spent_cop += amount_cop
        self._record(
            "budget.spend",
            {"monto_cop": amount_cop, "nota": note, "usado_cop": row.spent_cop},
        )
        self._session.commit()
        return BudgetResponse(semanal_cop=row.budget_cop, usado_cop=row.spent_cop)

    def _row_for_update(self) -> AdBudgetWeek:
        start = week_start_of(self._clock)
        row = self._repo.week(start)
        if row is None:
            previous = self._repo.latest_before(start)
            row = self._repo.add(
                AdBudgetWeek(
                    week_start=start,
                    budget_cop=previous.budget_cop if previous is not None else 0,
                    spent_cop=0,
                )
            )
        return row

    def _record(self, action: str, payload: dict[str, Any]) -> None:
        self._audit.record(
            actor="panel",
            action=action,
            entity_type="ad_budget_weeks",
            entity_id=week_start_of(self._clock).isoformat(),
            payload={"sesion": self._session_ref, **payload},
        )


class BudgetGuard:
    """Tope de gasto para la IA: ``check(monto)`` dice si cabe en lo que queda de la semana."""

    def __init__(
        self,
        factory: sessionmaker[Session],
        clock: Clock,
        *,
        on_denied: Callable[[BudgetCheck], None] | None = None,
    ) -> None:
        self._factory = factory
        self._clock = clock
        self._on_denied = on_denied

    def check(self, amount_cop: int) -> BudgetCheck:
        if isinstance(amount_cop, bool) or not isinstance(amount_cop, int) or amount_cop < 0:
            raise ValidationAppError("El monto a comprobar debe ser un entero de pesos >= 0.")
        with self._factory() as session:
            current = BudgetService(session, self._clock).current()
        available = max(0, current.semanal_cop - current.usado_cop)
        if current.semanal_cop <= 0:
            result = BudgetCheck(
                False, amount_cop, 0, "No hay un presupuesto semanal de publicidad configurado."
            )
        elif amount_cop > available:
            left = f"${available:,}".replace(",", ".")
            result = BudgetCheck(
                False,
                amount_cop,
                available,
                f"El monto supera lo que queda del presupuesto semanal ({left} COP).",
            )
        else:
            result = BudgetCheck(True, amount_cop, available, "Dentro del presupuesto semanal.")
        if not result.allowed and self._on_denied is not None:
            self._on_denied(result)
        return result
