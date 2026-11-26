"""``GET/PUT /api/settings/budget``: tope semanal de publicidad en COP (solo un registro).

IMPORTANTE: debe registrarse ANTES de ``app.api.settings.router`` (``install_planning`` lo hace):
la ruta genérica ``PUT /api/settings/{clave}`` capturaría ``/api/settings/budget``.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.health import get_clock
from app.core.clock import Clock
from app.planning.runtime import AuditKeyDep, SessionRefDep
from app.schemas.budget import BudgetResponse, BudgetUpdate, SpendIn
from app.services.budget_service import BudgetService
from app.storage.db import get_session

router = APIRouter(prefix="/api/settings/budget", tags=["presupuesto"])


def _service(
    db: Annotated[Session, Depends(get_session)],
    clock: Annotated[Clock, Depends(get_clock)],
    audit_key: AuditKeyDep,
    session_ref: SessionRefDep,
) -> BudgetService:
    return BudgetService(db, clock, audit_key=audit_key, session_ref=session_ref)


ServiceDep = Annotated[BudgetService, Depends(_service)]


@router.get("", response_model=BudgetResponse)
def read_budget(service: ServiceDep) -> BudgetResponse:
    return service.current()


@router.put("", response_model=BudgetResponse)
def update_budget(body: BudgetUpdate, service: ServiceDep) -> BudgetResponse:
    return service.set(body.semanal_cop, body.usado_cop)


@router.post("/gasto", response_model=BudgetResponse)
def register_spend(body: SpendIn, service: ServiceDep) -> BudgetResponse:
    """Registra un gasto manual de la semana (la app no compra anuncios)."""
    return service.register_spend(body.monto_cop, body.nota)
