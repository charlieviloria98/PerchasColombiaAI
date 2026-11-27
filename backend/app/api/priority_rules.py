"""``GET/PUT /api/priorities/rules``: reglas del administrador (P-17).

Son reglas PROTEGIDAS (``excluir`` o ``preferir`` una categoría, con días y franja opcionales):
la IA nunca las modifica. El PUT crea o actualiza por nombre y queda auditado.
"""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.health import get_clock
from app.core.clock import Clock
from app.models.campaigns import PriorityRule
from app.planning.runtime import AuditKeyDep, SessionRefDep
from app.repositories.planning_repository import ADMIN_RULE_TYPE
from app.services.priority_service import PriorityService
from app.storage.db import get_session

router = APIRouter(prefix="/api/priorities/rules", tags=["prioridades"])

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]


class AdminRuleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nombre: Name
    accion: Literal["excluir", "preferir"]
    categoria: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
    ]
    dias_semana: list[Annotated[int, Field(ge=0, le=6)]] | None = Field(default=None, max_length=7)
    #: Etiqueta de franja que compara el planificador (antes del mediodía local o después).
    franja: Literal["manana", "tarde"] | None = None
    factor: float = Field(default=2.0, ge=1.0, le=10.0)


class AdminRuleOut(BaseModel):
    nombre: str
    accion: str
    categoria: str
    dias_semana: list[int] | None = None
    franja: str | None = None
    factor: float = 2.0


class AdminRulePage(BaseModel):
    items: list[AdminRuleOut]
    total: int


def _service(
    db: Annotated[Session, Depends(get_session)],
    clock: Annotated[Clock, Depends(get_clock)],
    audit_key: AuditKeyDep,
    session_ref: SessionRefDep,
) -> PriorityService:
    return PriorityService(db, clock, audit_key=audit_key, session_ref=session_ref)


def _out(rule: PriorityRule) -> AdminRuleOut:
    params = rule.params if isinstance(rule.params, dict) else {}
    days = params.get("dias_semana")
    slot = params.get("franja")
    factor = params.get("factor", 2.0)
    return AdminRuleOut(
        nombre=rule.name,
        accion=str(params.get("accion", "")),
        categoria=str(params.get("categoria", "")),
        dias_semana=[int(d) for d in days] if isinstance(days, list) else None,
        franja=slot if isinstance(slot, str) else None,
        factor=float(factor) if isinstance(factor, int | float) else 2.0,
    )


@router.get("", response_model=AdminRulePage)
def list_rules(db: Annotated[Session, Depends(get_session)]) -> AdminRulePage:
    rows = db.scalars(
        select(PriorityRule)
        .where(PriorityRule.active.is_(True), PriorityRule.protected.is_(True))
        .order_by(PriorityRule.id)
    )
    items = [
        _out(r)
        for r in rows
        if isinstance(r.params, dict) and r.params.get("tipo") == ADMIN_RULE_TYPE
    ]
    return AdminRulePage(items=items, total=len(items))


@router.put("", response_model=AdminRuleOut)
def put_rule(
    body: AdminRuleIn, service: Annotated[PriorityService, Depends(_service)]
) -> AdminRuleOut:
    rule = service.set_admin_rule(
        name=body.nombre,
        action=body.accion,
        category=body.categoria,
        weekdays=body.dias_semana,
        slot=body.franja,
        factor=body.factor,
    )
    return _out(rule)
