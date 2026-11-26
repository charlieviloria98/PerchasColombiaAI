"""Acceso a categorías (pesos) y a ``priority_rules``."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.campaigns import PriorityRule
from app.models.content import ContentCategory


class PriorityRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def categories(self) -> list[ContentCategory]:
        return list(
            self._session.scalars(
                select(ContentCategory)
                .where(ContentCategory.active.is_(True))
                .order_by(ContentCategory.name)
            )
        )

    def category_by_key(self, key: str) -> ContentCategory | None:
        folded = key.strip().lower()
        return self._session.scalars(
            select(ContentCategory).where(
                ContentCategory.active.is_(True),
                (func.lower(ContentCategory.name) == folded)
                | (func.lower(ContentCategory.slug) == folded),
            )
        ).first()

    def category_by_id(self, category_id: int) -> ContentCategory | None:
        return self._session.get(ContentCategory, category_id)

    def rule_by_name(self, name: str) -> PriorityRule | None:
        folded = name.strip().lower()
        return self._session.scalars(
            select(PriorityRule).where(func.lower(PriorityRule.name) == folded)
        ).first()

    def rule_for_category(self, category_id: int) -> PriorityRule | None:
        return self._session.scalars(
            select(PriorityRule)
            .where(PriorityRule.category_id == category_id, PriorityRule.protected.is_(False))
            .order_by(PriorityRule.id)
        ).first()

    def add_rule(self, rule: PriorityRule) -> PriorityRule:
        self._session.add(rule)
        self._session.flush()
        return rule
