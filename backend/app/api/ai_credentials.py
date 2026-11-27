"""``/api/ai/credentials``: la clave de Claude vive SOLO en el Administrador de credenciales.

GET dice si hay clave; POST la guarda; DELETE la borra. La clave jamás se devuelve, se registra
ni se audita (solo el hecho de que cambió). Guardar o borrar exige el código F7-04 (F-10).
El motor de IA (``SwitchingTextProvider``) lee la clave en CADA llamada: no hace falta reiniciar.
"""

from __future__ import annotations

import re
from typing import Annotated, Final

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.ai.claude_provider import API_KEY_SECRET
from app.api.health import get_clock
from app.confirmation.guard import require_code
from app.confirmation.service import ACTIONS
from app.core.audit import AuditService
from app.core.clock import Clock
from app.core.errors import AppError, ValidationAppError
from app.core.secrets import SecretStore
from app.core.session import SessionStore
from app.storage.db import get_session

router = APIRouter(prefix="/api/ai/credentials", tags=["ia"])

#: Acción de F7-04. ``guardar_credenciales`` es la propia; mientras el servicio de confirmación
#: no la registre se usa la existente más cercana (cambiar o quitar la credencial de una cuenta).
CODE_ACTION: Final[str] = (
    "guardar_credenciales" if "guardar_credenciales" in ACTIONS else "desconectar_cuenta"
)
_KEY_FORMAT = re.compile(r"^sk-ant-[A-Za-z0-9_\-]{20,300}$")
FORMAT_MESSAGE: Final[str] = (
    "La clave no tiene el formato de una clave de Claude (empieza por «sk-ant-»). "
    "Cópiela completa desde la consola de Anthropic."
)


class CredentialsIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    api_key: str = Field(max_length=400, repr=False)
    codigo: str | None = Field(default=None, max_length=16)


class CredentialsDeleteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    codigo: str | None = Field(default=None, max_length=16)


class CredentialsOut(BaseModel):
    configurada: bool
    requiere_reinicio: bool = False


class SecretStoreUnavailableError(AppError):
    status_code = 503
    code = "almacen_no_disponible"
    message = "El almacén de credenciales no está disponible en esta ejecución."


def _store(request: Request) -> SecretStore:
    store: SecretStore | None = getattr(request.app.state, "secret_store", None)
    if store is None:
        raise SecretStoreUnavailableError
    return store


def _audit(request: Request, db: Session, clock: Clock, action: str) -> None:
    session_id: str | None = getattr(request.state, "session_id", None)
    AuditService(db, clock, getattr(request.app.state, "audit_key", None)).record(
        actor="panel",
        action=action,
        entity_type="credentials",
        entity_id=API_KEY_SECRET,
        payload={"session": SessionStore.public_id(session_id) if session_id else None},
    )
    db.commit()


@router.get("", response_model=CredentialsOut)
def read_status(request: Request) -> CredentialsOut:
    return CredentialsOut(configurada=bool(_store(request).get(API_KEY_SECRET)))


@router.post("", response_model=CredentialsOut)
def save_key(
    body: CredentialsIn,
    request: Request,
    db: Annotated[Session, Depends(get_session)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> CredentialsOut:
    store = _store(request)
    if not _KEY_FORMAT.match(body.api_key):
        raise ValidationAppError(FORMAT_MESSAGE)
    require_code(request, CODE_ACTION, body.codigo)  # F-10
    store.set(API_KEY_SECRET, body.api_key)
    _audit(request, db, clock, "ai.credentials.set")
    return CredentialsOut(configurada=True)


@router.delete("", response_model=CredentialsOut)
def delete_key(
    request: Request,
    db: Annotated[Session, Depends(get_session)],
    clock: Annotated[Clock, Depends(get_clock)],
    body: CredentialsDeleteIn | None = None,
) -> CredentialsOut:
    store = _store(request)
    require_code(request, CODE_ACTION, body.codigo if body else None)  # F7-04
    store.delete(API_KEY_SECRET)
    _audit(request, db, clock, "ai.credentials.delete")
    return CredentialsOut(configurada=False)
