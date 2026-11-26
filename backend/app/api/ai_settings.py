"""GET y PUT ``/api/settings/ai``: proveedor, modelo (lista blanca) y tope mensual en COP.

IMPORTANTE: registrar este router ANTES que ``app.api.settings.router``; si no, la ruta genérica
``PUT /api/settings/{clave}`` captura ``/api/settings/ai`` y responde 404.
"""

from __future__ import annotations

from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, Request

from app.ai.pricing import ALLOWED_MODELS, DEFAULT_MODEL
from app.api.settings import get_settings_service
from app.core.session import SessionStore
from app.schemas.ai import COP_PER_USD, AiModel, AiSettingsResponse, AiSettingsUpdate
from app.schemas.settings import IaConfig
from app.services.settings_service import SettingsService

router = APIRouter(prefix="/api/settings/ai", tags=["ia"])

ServiceDep = Annotated[SettingsService, Depends(get_settings_service)]
KEY = "ia"


def _safe_model(model: str) -> AiModel:
    """Un valor heredado fuera de la lista blanca se muestra como el modelo predeterminado."""
    return cast(AiModel, model if model in ALLOWED_MODELS else DEFAULT_MODEL)


def _to_response(config: IaConfig) -> AiSettingsResponse:
    return AiSettingsResponse(
        proveedor=config.proveedor,
        modelo=_safe_model(config.modelo),
        limite_mensual_cop=round(config.tope_mensual_usd * COP_PER_USD),
    )


@router.get("", response_model=AiSettingsResponse)
def read_ai_settings(service: ServiceDep) -> AiSettingsResponse:
    return _to_response(IaConfig.model_validate(service.get(KEY)))


@router.put("", response_model=AiSettingsResponse)
def update_ai_settings(
    body: AiSettingsUpdate, request: Request, service: ServiceDep
) -> AiSettingsResponse:
    current: dict[str, Any] = dict(service.get(KEY))
    if body.proveedor is not None:
        current["proveedor"] = body.proveedor
    if body.modelo is not None:
        current["modelo"] = body.modelo
    if body.limite_mensual_cop is not None:
        current["tope_mensual_usd"] = body.limite_mensual_cop / COP_PER_USD
    session_id: str | None = getattr(request.state, "session_id", None)
    session_ref = SessionStore.public_id(session_id) if session_id else None
    saved = service.set(KEY, current, actor="panel", session_ref=session_ref)
    return _to_response(IaConfig.model_validate(saved))
