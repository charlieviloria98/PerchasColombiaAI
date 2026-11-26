"""``/api/drive/*``: estado, carpetas, archivos, sincronización y miniaturas (Fase 3).

Registrar este router en ``create_app`` (ver ``docs/integracion-google.md``).
"""

from __future__ import annotations

import asyncio
import logging
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request, Response

from app.core.errors import AppError
from app.core.session import SessionStore
from app.integrations.google.constants import SCOPE_DRIVE_READONLY
from app.integrations.google.errors import DriveNotFoundError, OutsideRootError
from app.integrations.google.runtime import GoogleRuntime, get_google_runtime
from app.repositories.google_state_repository import GoogleStateRepository
from app.schemas.drive import (
    CampaignFolderIn,
    CampaignFolderOut,
    CategoryMapIO,
    DriveFilePage,
    DriveFolderPage,
    DriveRootIn,
    DriveRootOut,
    DriveStatusOut,
    DriveSyncStarted,
)
from app.services.drive_campaign_folders import DriveCampaignFolders
from app.services.drive_catalog import DriveCatalogService
from app.services.drive_sync import DriveSyncService, SyncBusyError
from app.services.drive_thumbnails import DriveThumbnailService
from app.services.drive_tree import DriveTree

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/drive", tags=["drive"])

RuntimeDep = Annotated[GoogleRuntime, Depends(get_google_runtime)]
PageNum = Annotated[int, Query(ge=1, le=10_000)]
PageSize = Annotated[int, Query(ge=1, le=200)]


def _session_ref(request: Request) -> str | None:
    session_id: str | None = getattr(request.state, "session_id", None)
    return SessionStore.public_id(session_id) if session_id else None


@router.get("/status", response_model=DriveStatusOut)
def drive_status(runtime: RuntimeDep) -> DriveStatusOut:
    return DriveStatusOut.model_validate(DriveSyncService(runtime).status())


@router.get("/folders", response_model=DriveFolderPage)
async def list_folders(
    runtime: RuntimeDep,
    modo: Annotated[Literal["inventario", "seleccion"] | None, Query()] = None,
    padre: Annotated[str, Query(min_length=4, max_length=128)] = "root",
    page: PageNum = 1,
    page_size: PageSize = 50,
) -> DriveFolderPage:
    """Carpetas del inventario; sin carpeta raíz (o con ``modo=seleccion``) navega Drive."""
    catalog = DriveCatalogService(runtime)
    effective = modo
    if effective is None:
        effective = "inventario" if catalog.root()["id"] else "seleccion"
    if effective == "seleccion":
        rows, total = await catalog.browse(
            padre, include_docs=False, page=page, page_size=page_size
        )
    else:
        rows, total = catalog.inventory_folders(page, page_size)
    return DriveFolderPage.model_validate(
        {"items": rows, "total": total, "page": page, "page_size": page_size}
    )


@router.get("/files", response_model=DriveFilePage)
def list_files(
    runtime: RuntimeDep,
    carpeta: Annotated[str | None, Query(max_length=128)] = None,
    page: PageNum = 1,
    page_size: PageSize = 50,
) -> DriveFilePage:
    rows, total = DriveCatalogService(runtime).files(carpeta or None, page, page_size)
    return DriveFilePage.model_validate(
        {"items": rows, "total": total, "page": page, "page_size": page_size}
    )


async def _run_sync(runtime: GoogleRuntime, actor: str) -> None:
    try:
        await DriveSyncService(runtime).sync(actor=actor)
    except SyncBusyError:
        return
    except AppError:
        logger.warning("Drive: la sincronización manual terminó con error (queda en el estado)")
    except Exception:
        logger.exception("Drive: error inesperado en la sincronización manual")


@router.post("/sync", response_model=DriveSyncStarted, status_code=202)
async def start_sync(
    runtime: RuntimeDep, tasks: BackgroundTasks, request: Request
) -> DriveSyncStarted:
    """Lanza la sincronización en segundo plano; el panel consulta ``/api/drive/status``."""
    runtime.auth.require_scope(SCOPE_DRIVE_READONLY)
    with runtime.session_factory() as session:
        DriveTree.load(GoogleStateRepository(session)).require_root()
    if runtime.sync_lock.locked():
        return DriveSyncStarted(estado="ya_en_curso")
    tasks.add_task(_run_sync, runtime, "panel")
    await asyncio.sleep(0)
    return DriveSyncStarted(estado="iniciada")


@router.get("/files/{file_id}/thumbnail")
async def thumbnail(file_id: str, runtime: RuntimeDep) -> Response:
    """Miniatura del mismo origen, validada como imagen por contenido y cacheada con TTL."""
    try:
        thumb = await DriveThumbnailService(runtime).get(file_id)
    except OutsideRootError as exc:
        raise DriveNotFoundError() from exc
    return Response(
        content=thumb.data,
        media_type=thumb.content_type,
        headers={"X-Content-Type-Options": "nosniff", "Content-Disposition": "inline"},
    )


# --- endpoints extra (documentados en docs/integracion-google.md) --------------------------------
@router.get("/root", response_model=DriveRootOut)
def get_root(runtime: RuntimeDep) -> DriveRootOut:
    return DriveRootOut.model_validate(DriveCatalogService(runtime).root())


@router.put("/root", response_model=DriveRootOut)
async def set_root(body: DriveRootIn, request: Request, runtime: RuntimeDep) -> DriveRootOut:
    """El dueño elige la carpeta raíz de contenido (nunca hay IDs codificados)."""
    data = await DriveCatalogService(runtime).select_root(
        body.folder_id, actor="panel", session_ref=_session_ref(request)
    )
    return DriveRootOut.model_validate(data)


@router.get("/category-map", response_model=CategoryMapIO)
def get_category_map(runtime: RuntimeDep) -> CategoryMapIO:
    return CategoryMapIO(items=DriveCatalogService(runtime).category_map())


@router.put("/category-map", response_model=CategoryMapIO)
def put_category_map(body: CategoryMapIO, request: Request, runtime: RuntimeDep) -> CategoryMapIO:
    saved = DriveCatalogService(runtime).set_category_map(
        body.items, actor="panel", session_ref=_session_ref(request)
    )
    return CategoryMapIO(items=saved)


@router.post("/campaign-folders", response_model=CampaignFolderOut)
async def ensure_campaign_folder(body: CampaignFolderIn, runtime: RuntimeDep) -> CampaignFolderOut:
    """Crea (idempotente) ``Campañas/<AAAA>/<MM - Mes>`` dentro de la carpeta raíz."""
    folder = await DriveCampaignFolders(runtime).ensure(body.anio, body.mes)
    return CampaignFolderOut(id=folder.folder_id, ruta=folder.path, creada=folder.created)
