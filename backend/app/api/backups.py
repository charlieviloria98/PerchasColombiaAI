"""Respaldos cifrados (``/api/backups``): crear, validar y restaurar (RF-24, C-08)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.analytics.runtime import build_backup_service
from app.backups.service import BackupService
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


def _service(request: Request, session_ref: SessionRefDep) -> BackupService:
    return build_backup_service(request, session_ref)


ServiceDep = Annotated[BackupService, Depends(_service)]


@router.get("", response_model=BackupPage)
def list_backups(
    service: ServiceDep,
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 50,
) -> BackupPage:
    return service.list_backups(page, page_size)


@router.post("", response_model=BackupItem, status_code=201)
def create_backup(body: BackupCreateIn, service: ServiceDep) -> BackupItem:
    """Respaldo manual cifrado. La frase de paso no se guarda: sin ella no se recupera."""
    return service.create(body.frase_de_paso, body.destino, confirm_network=body.confirmar_red)


@router.post("/{backup_id}/validate", response_model=BackupValidation)
def validate_backup(
    backup_id: int, service: ServiceDep, body: BackupValidateIn | None = None
) -> BackupValidation:
    passphrase = body.frase_de_paso if body is not None else None
    return service.validate(backup_id, passphrase)


@router.post("/{backup_id}/restore", response_model=RestoreOut)
def restore_backup(backup_id: int, body: RestoreIn, service: ServiceDep) -> RestoreOut:
    """Restaura en modo seguro; el backend vuelve a exigir ``confirmacion: "RESTAURAR"``."""
    return service.restore(backup_id, body.frase_de_paso, body.confirmacion, body.codigo)
