"""Prioridades comerciales por categoría: ``GET/PUT /api/priorities`` (pesos 0..100).

El peso efectivo de una categoría es ``content_categories.priority``. El administrador lo cambia
con el PUT; la IA solo puede proponer cambios que ``priority_adjustment.py`` valida.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core.audit import AuditService
from app.core.clock import Clock
from app.core.errors import NotFoundError, ValidationAppError
from app.models.campaigns import PriorityRule
from app.repositories.planning_repository import ADMIN_RULE_TYPE
from app.repositories.priority_repository import PriorityRepository
from app.schemas.priorities import PriorityItem, PriorityPage, PriorityUpdate


class PriorityService:
    def __init__(
        self,
        session: Session,
        clock: Clock,
        *,
        audit_key: bytes | None = None,
        session_ref: str | None = None,
    ) -> None:
        self._session = session
        self._repo = PriorityRepository(session)
        self._audit = AuditService(session, clock, audit_key)
        self._session_ref = session_ref

    def current(self) -> PriorityPage:
        items = [
            PriorityItem(categoria=c.name, peso=max(0, min(100, c.priority)))
            for c in self._repo.categories()
        ]
        return PriorityPage(items=items, total=len(items), page=1, page_size=len(items))

    def update(self, body: PriorityUpdate) -> PriorityPage:
        """Todo o nada: si una categoría no existe no se cambia ninguna."""
        resolved = []
        for item in body.items:
            category = self._repo.category_by_key(item.categoria)
            if category is None:
                raise ValidationAppError(f"La categoría «{item.categoria}» no existe.")
            resolved.append((category, item.peso))
        changes: list[dict[str, Any]] = []
        for category, weight in resolved:
            before = category.priority
            if before == weight:
                continue
            category.priority = weight
            rule = self._repo.rule_for_category(category.id)
            if rule is not None:
                rule.weight = min(max(float(weight), rule.min_weight), rule.max_weight)
            changes.append({"categoria": category.name, "antes": before, "despues": weight})
        if changes:
            self._audit.record(
                actor="panel",
                action="priorities.update",
                entity_type="priorities",
                entity_id="categorias",
                payload={"sesion": self._session_ref, "cambios": changes},
            )
        self._session.commit()
        return self.current()

    def set_admin_rule(
        self,
        *,
        name: str,
        action: str,
        category: str,
        weekdays: list[int] | None = None,
        slot: str | None = None,
        factor: float = 2.0,
    ) -> PriorityRule:
        """Crea o actualiza una regla del administrador (``excluir`` o ``preferir``).

        Es una regla PROTEGIDA: la IA no puede modificarla.
        """
        if action not in ("excluir", "preferir"):
            raise ValidationAppError("La acción debe ser «excluir» o «preferir».")
        found = self._repo.category_by_key(category)
        if found is None:
            raise NotFoundError(f"La categoría «{category}» no existe.")
        params = {
            "tipo": ADMIN_RULE_TYPE,
            "accion": action,
            "categoria": found.slug,
            "dias_semana": weekdays,
            "franja": slot,
            "factor": factor,
        }
        rule = self._repo.rule_by_name(name)
        if rule is None:
            rule = self._repo.add_rule(
                PriorityRule(
                    name=name,
                    description="Regla del administrador",
                    category_id=found.id,
                    protected=True,
                    ai_adjustable=False,
                    weight=1.0,
                    min_weight=0.0,
                    max_weight=1.0,
                    params=params,
                    active=True,
                )
            )
        else:
            rule.params = params
            rule.protected = True
            rule.ai_adjustable = False
            rule.category_id = found.id
        self._audit.record(
            actor="panel",
            action="priorities.admin_rule",
            entity_type="priority_rule",
            entity_id=str(rule.id),
            payload={"sesion": self._session_ref, "regla": name, **params},
        )
        self._session.commit()
        return rule
