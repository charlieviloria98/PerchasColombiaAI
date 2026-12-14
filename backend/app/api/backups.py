"""Respaldos cifrados (``/api/backups``): crear, importar, validar y restaurar (RF-24, C-08)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, Path, Query, Request, UploadFile
from pydantic import BaseModel

from app.analytics.runtime import build_backup_service
from app.backups.service import BackupService
from app.backups.transfer import MAX_IMPORT_BYTES, suggested_destinations
from app.confirmation.guard import require_code
from app.confirmation.service import ACTIONS
from app.planning.runtime import SessionRefDep
from app.schemas.backups import (
    BackupCreateIn,
    BackupItem,
    BackupPage,
    BackupValidateIn,
    BackupValidation,
    RestoreIn,
    RestoreOut,
)

router = APIRouter(prefix="/api/backups", tags=["respaldos"])

#: Acción F7-04 para guardar fuera de la carpeta de la app (``respaldo_destino_externo``);
#: mientras el servicio de confirmación no la registre se usa la de restaurar.
EXTERNAL_ACTION = (
    "respaldo_destino_externo" if "respaldo_destino_externo" in ACTIONS else "restaurar_respaldo"
)
#: Ruta del multipart (lista blanca y tope de cuerpo del middleware).
IMPORT_PATH = "/api/backups/import"
IMPORT_BODY_LIMIT = MAX_IMPORT_BYTES + 1024 * 1024


def _service(request: Request, session_ref: SessionRefDep) -> BackupService:
    return build_backup_service(request, session_ref)


ServiceDep = Annotated[BackupService, Depends(_service)]
BackupId = Annotated[int, Path(ge=1)]


class Suggestion(BaseModel):
    ruta: str
    etiqueta: str


class DestinationsOut(BaseModel):
    sugeridos: list[Suggestion]


@router.get("", response_model=BackupPage)
def list_backups(
    service: ServiceDep,
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 50,
) -> BackupPage:
    return service.list_backups(page, page_size)


@router.get("/destinations", response_model=DestinationsOut)
def destinations() -> DestinationsOut:
    """Carpetas sugeridas (Documentos y unidades extraíbles). No incluye rutas de red."""
    return DestinationsOut(
        sugeridos=[Suggestion(ruta=s.ruta, etiqueta=s.etiqueta) for s in suggested_destinations()]
    )


@router.post("", response_model=BackupItem, status_code=201)
def create_backup(body: BackupCreateIn, request: Request, service: ServiceDep) -> BackupItem:
    """Respaldo manual cifrado. La frase de paso no se guarda: sin ella no se recupera.

    Rutas de red: rechazadas (P-01). Cualquier destino distinto de la carpeta por defecto exige
    el código F7-04.
    """
    return service.create(
        body.frase_de_paso,
        body.destino,
        authorize_external=lambda: require_code(request, EXTERNAL_ACTION, body.codigo),
    )


@router.post("/import", response_model=BackupItem, status_code=201)
def import_backup_file(archivo: Annotated[UploadFile, File()], service: ServiceDep) -> BackupItem:
    """Importa un ``.pcbk`` (multipart, campo ``archivo``); luego se restaura con frase y código."""
    return service.import_file(archivo.file, archivo.filename, archivo.content_type)


@router.post("/{backup_id}/validate", response_model=BackupValidation)
def validate_backup(
    backup_id: BackupId, service: ServiceDep, body: BackupValidateIn | None = None
) -> BackupValidation:
    passphrase = body.frase_de_paso if body is not None else None
    return service.validate(backup_id, passphrase)


@router.post("/{backup_id}/restore", response_model=RestoreOut)
def restore_backup(
    backup_id: BackupId, body: RestoreIn, service: ServiceDep, request: Request
) -> RestoreOut:
    """Restaura en modo seguro; el backend vuelve a exigir ``confirmacion: "RESTAURAR"``.

    Login multicliente: la base restaurada trae su propia lista de usuarios y clientes, así que
    se cierran las sesiones de quien ya no esté habilitado en ella.
    """
    result = service.restore(backup_id, body.frase_de_paso, body.confirmacion, body.codigo)
    if result.restaurado:
        accounts = getattr(request.app.state, "accounts", None)
        if accounts is not None:
            request.app.state.sessions.revoke_users_except(accounts.enabled_user_ids())
    return result
