"""Aplicación de las propuestas de la IA sobre los pesos de prioridad (Prompt maestro, sección 16).

La propuesta en sí la genera la Fase 9; aquí SOLO se valida y se aplica:

* La IA únicamente puede mover categorías que tengan una regla ``ai_adjustable`` y SOLO dentro de
  su rango ``[min_weight, max_weight]``. Un valor fuera de rango se RECHAZA (no se recorta).
* Las reglas protegidas (productos prioritarios obligatorios, límites de publicación, precios,
  descuentos, horarios, presupuesto y las reglas del administrador) nunca se tocan.
* Cada propuesta, aplicada o rechazada, queda en la auditoría con su motivo.

El peso efectivo vive en ``content_categories.priority`` (0..100); la regla guarda el rango.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Final

from sqlalchemy.orm import Session

from app.core.audit import AuditService
from app.core.clock import Clock
from app.core.errors import ValidationAppError
from app.models.campaigns import PriorityRule
from app.repositories.priority_repository import PriorityRepository

ACTOR_AI: Final[str] = "ia"
DEFAULT_AI_SPREAD: Final[int] = 20

#: Reglas que la IA no puede modificar jamás (Prompt maestro, sección 16).
PROTECTED_RULES: Final[dict[str, str]] = {
    "productos_prioritarios_obligatorios": "Productos prioritarios obligatorios: no se desactivan.",
    "limites_publicacion": "Límites duros de publicación por día y por red.",
    "precios": "Precios de productos y servicios.",
    "descuentos": "Creación de descuentos u ofertas.",
    "horarios": "Horarios de publicación.",
    "presupuesto_semanal": "Tope semanal del presupuesto de publicidad.",
}


@dataclass(frozen=True)
class ProposedAdjustment:
    """Propuesta de la IA: nuevo peso (0..100) para una categoría o regla."""

    target: str
    weight: float
    reason: str = ""


@dataclass(frozen=True)
class AppliedAdjustment:
    target: str
    category: str
    before: int
    after: int


@dataclass(frozen=True)
class RejectedAdjustment:
    target: str
    reason: str


@dataclass(frozen=True)
class AdjustmentOutcome:
    applied: tuple[AppliedAdjustment, ...]
    rejected: tuple[RejectedAdjustment, ...]


def rule_name_for(slug: str) -> str:
    return f"peso:{slug}"


class PriorityAdjuster:
    def __init__(self, session: Session, clock: Clock, *, audit_key: bytes | None = None) -> None:
        self._session = session
        self._repo = PriorityRepository(session)
        self._audit = AuditService(session, clock, audit_key)

    # ------------------------------------------------------------------ preparación
    def ensure_rules(self, *, spread: int = DEFAULT_AI_SPREAD) -> int:
        """Crea las reglas que faltan: las protegidas y un rango ajustable por categoría."""
        created = 0
        for name, description in PROTECTED_RULES.items():
            if self._repo.rule_by_name(name) is None:
                self._repo.add_rule(
                    PriorityRule(
                        name=name,
                        description=description,
                        protected=True,
                        ai_adjustable=False,
                        weight=1.0,
                        min_weight=0.0,
                        max_weight=1.0,
                        active=True,
                    )
                )
                created += 1
        for category in self._repo.categories():
            name = rule_name_for(category.slug)
            if self._repo.rule_by_name(name) is not None:
                continue
            weight = float(max(0, min(100, category.priority)))
            self._repo.add_rule(
                PriorityRule(
                    name=name,
                    description=f"Rango que la IA puede mover para {category.name}",
                    category_id=category.id,
                    protected=False,
                    ai_adjustable=True,
                    weight=weight,
                    min_weight=max(0.0, weight - spread),
                    max_weight=min(100.0, weight + spread),
                    active=True,
                )
            )
            created += 1
        self._session.commit()
        return created

    def set_range(self, category_key: str, minimum: float, maximum: float) -> None:
        """Fija el rango que la IA puede mover (decisión del administrador, no de la IA)."""
        category = self._repo.category_by_key(category_key)
        if category is None:
            raise ValidationAppError(f"La categoría «{category_key}» no existe.")
        if not (0 <= minimum <= maximum <= 100):
            raise ValidationAppError("El rango debe cumplir 0 <= mínimo <= máximo <= 100.")
        rule = self._repo.rule_for_category(category.id)
        if rule is None:
            raise ValidationAppError("La categoría no tiene regla ajustable; ejecute ensure_rules.")
        rule.min_weight = minimum
        rule.max_weight = maximum
        rule.weight = min(max(rule.weight, minimum), maximum)
        self._session.commit()

    # ------------------------------------------------------------------ aplicación
    def apply(
        self, proposals: Sequence[ProposedAdjustment], *, source: str = "analisis"
    ) -> AdjustmentOutcome:
        applied: list[AppliedAdjustment] = []
        rejected: list[RejectedAdjustment] = []
        seen: set[int] = set()
        for proposal in proposals:
            problem, rule = self._resolve(proposal)
            if rule is not None and problem is None and rule.category_id in seen:
                problem = "ya hay otra propuesta para esta categoría en el mismo lote"
            if problem is not None or rule is None or rule.category_id is None:
                rejected.append(RejectedAdjustment(proposal.target, problem or "regla inválida"))
                continue
            category = self._repo.category_by_id(rule.category_id)
            if category is None:
                rejected.append(RejectedAdjustment(proposal.target, "la categoría no existe"))
                continue
            seen.add(rule.category_id)
            before = category.priority
            after = round(proposal.weight)
            category.priority = after
            rule.weight = float(proposal.weight)
            applied.append(AppliedAdjustment(proposal.target, category.name, before, after))
        self._record(proposals, applied, rejected, source)
        self._session.commit()
        return AdjustmentOutcome(tuple(applied), tuple(rejected))

    def _resolve(self, proposal: ProposedAdjustment) -> tuple[str | None, PriorityRule | None]:
        weight = proposal.weight
        if (
            isinstance(weight, bool)
            or not isinstance(weight, int | float)
            or not math.isfinite(weight)
        ):
            return "el peso propuesto no es un número válido", None
        by_name = self._repo.rule_by_name(proposal.target)
        if by_name is not None:
            rule = by_name
        else:
            category = self._repo.category_by_key(proposal.target)
            if category is None:
                return "no existe esa categoría ni regla", None
            found = self._repo.rule_for_category(category.id)
            if found is None:
                return "la categoría no tiene una regla ajustable por la IA", None
            rule = found
        if rule.protected or rule.name in PROTECTED_RULES:
            return "regla protegida: la IA no puede modificarla", None
        if not rule.ai_adjustable or not rule.active or rule.category_id is None:
            return "esa regla no es ajustable por la IA", None
        if not (rule.min_weight <= weight <= rule.max_weight):
            return (
                f"el peso {weight:g} está fuera del rango permitido "
                f"[{rule.min_weight:g}, {rule.max_weight:g}]",
                None,
            )
        return None, rule

    def _record(
        self,
        proposals: Sequence[ProposedAdjustment],
        applied: list[AppliedAdjustment],
        rejected: list[RejectedAdjustment],
        source: str,
    ) -> None:
        reasons = {p.target: p.reason for p in proposals}
        payload: dict[str, Any] = {
            "origen": source,
            "aplicadas": [
                {
                    "objetivo": a.target,
                    "categoria": a.category,
                    "antes": a.before,
                    "despues": a.after,
                    "motivo_ia": reasons.get(a.target, ""),
                }
                for a in applied
            ],
            "rechazadas": [
                {"objetivo": r.target, "motivo": r.reason, "motivo_ia": reasons.get(r.target, "")}
                for r in rejected
            ],
        }
        self._audit.record(
            actor=ACTOR_AI,
            action="priorities.ai_adjustment",
            entity_type="priorities",
            entity_id="categorias",
            payload=payload,
        )
