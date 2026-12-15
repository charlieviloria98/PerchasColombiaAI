"""``POST /api/confirmation/request``: pide el código de 6 dígitos de F7-04.

La respuesta NUNCA contiene el código: se muestra en la ventana del lanzador (fuera del
navegador, T-05). Cada acción crítica recibe ``{"codigo": "123456"}`` en su cuerpo y el servidor lo
verifica (un solo uso, caduca, con límite de intentos).
"""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict

from app.confirmation.service import ACTIONS, ConfirmationService
from app.core.errors import NotFoundError
from app.core.session import SessionStore

router = APIRouter(prefix="/api/confirmation", tags=["confirmacion"])

ActionName = Literal[
    "desactivar_aprobacion",
    "restaurar_respaldo",
    "reanudar_automatizacion",
    "cambiar_limites",
    "cambiar_horarios",
    "activar_modo_real",
    "publicar_ahora",
    "desconectar_cuenta",
    "guardar_credenciales",
    "cambiar_cuenta_publicacion",
    "respaldo_destino_externo",
    # ADR-025: Fuentes autorizadas.
    "registrar_fuente",
    "subir_presupuesto_fuentes",
    # ADR-026: login multicliente.
    "gestionar_administradores",
    # Borrar un negocio cliente con todos sus datos.
    "borrar_cliente",
]


class CodeRequestIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    accion: ActionName


class CodeRequestOut(BaseModel):
    expira_en_segundos: int
    donde: str = "Lea el código de 6 dígitos en la ventana del lanzador (PowerShell)."


def get_service(request: Request) -> ConfirmationService:
    service = getattr(request.app.state, "confirmation", None)
    if not isinstance(service, ConfirmationService):
        raise NotFoundError("El código de confirmación no está activado en esta instalación.")
    return service


ServiceDep = Annotated[ConfirmationService, Depends(get_service)]


@router.post("/request", response_model=CodeRequestOut)
def request_code(body: CodeRequestIn, request: Request, service: ServiceDep) -> CodeRequestOut:
    session_id: str | None = getattr(request.state, "session_id", None)
    ref = SessionStore.public_id(session_id) if session_id else None
    ttl = service.request(body.accion, session_ref=ref)
    return CodeRequestOut(expira_en_segundos=ttl)


@router.get("/actions")
def list_actions(service: ServiceDep) -> dict[str, dict[str, str]]:
    """Acciones que exigen código (para que el panel sepa cuándo pedirlo)."""
    del service
    return {"acciones": dict(ACTIONS)}
