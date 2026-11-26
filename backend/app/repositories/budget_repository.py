"""Acceso a ``ad_budget_weeks`` (presupuesto semanal de publicidad en COP)."""

from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.ai_analytics import AdBudgetWeek


class BudgetRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def week(self, week_start: date) -> AdBudgetWeek | None:
        return self._session.scalars(
            select(AdBudgetWeek).where(AdBudgetWeek.week_start == week_start)
        ).first()

    def latest_before(self, week_start: date) -> AdBudgetWeek | None:
        """Semana más reciente anterior (su tope se hereda: el presupuesto es semanal fijo)."""
        return self._session.scalars(
            select(AdBudgetWeek)
            .where(AdBudgetWeek.week_start < week_start)
            .order_by(AdBudgetWeek.week_start.desc())
            .limit(1)
        ).first()

    def add(self, row: AdBudgetWeek) -> AdBudgetWeek:
        self._session.add(row)
        self._session.flush()
        return row
