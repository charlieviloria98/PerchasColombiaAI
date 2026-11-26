"""``/api/master-document``: documento maestro comercial y aprobación de cambios sensibles.

Registrar este router en ``create_app`` (ver ``docs/integracion-google.md``). ``GET`` devuelve la
forma EXACTA del contrato; el resto son endpoints extra documentados.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.core.session import SessionStore
from app.integrations.google.runtime import GoogleRuntime, get_google_runtime
from app.schemas.drive import DriveFolderPage
from app.schemas.master_document import (
    MasterDocChangesOut,
    MasterDocDecisionIn,
    MasterDocDecisionOut,
    MasterDocEditorsIO,
    MasterDocFactsOut,
    MasterDocOut,
    MasterDocSourceIn,
    MasterDocSourceOut,
    MasterDocSyncOut,
)
from app.services.drive_catalog import DriveCatalogService
from app.services.master_doc_facts import approved_doc
from app.services.master_doc_parser import SECTION_TITLES
from app.services.master_doc_service import MasterDocService

router = APIRouter(prefix="/api/master-document", tags=["documento-maestro"])

RuntimeDep = Annotated[GoogleRuntime, Depends(get_google_runtime)]


def _session_ref(request: Request) -> str | None:
    session_id: str | None = getattr(request.state, "session_id", None)
    return SessionStore.public_id(session_id) if session_id else None


@router.get("", response_model=MasterDocOut, response_model_exclude_none=False)
def read_master_document(runtime: RuntimeDep) -> MasterDocOut:
    return MasterDocOut.model_validate(MasterDocService(runtime).contract_view())


@router.get("/source", response_model=MasterDocSourceOut)
def get_source(runtime: RuntimeDep) -> MasterDocSourceOut:
    return MasterDocSourceOut.model_validate(MasterDocService(runtime).source())


@router.put("/source", response_model=MasterDocSourceOut)
async def set_source(
    body: MasterDocSourceIn, request: Request, runtime: RuntimeDep
) -> MasterDocSourceOut:
    """El dueño elige el Google Doc (ID o URL) desde el explorador."""
    data = await MasterDocService(runtime).select_source(
        body.documento, actor="panel", session_ref=_session_ref(request)
    )
    return MasterDocSourceOut.model_validate(data)


@router.get("/candidates", response_model=DriveFolderPage)
async def candidates(
    runtime: RuntimeDep,
    padre: Annotated[str, Query(min_length=4, max_length=128)] = "root",
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> DriveFolderPage:
    """Navega carpetas y Google Docs para elegir el documento maestro."""
    rows, total = await DriveCatalogService(runtime).browse(
        padre, include_docs=True, page=page, page_size=page_size
    )
    return DriveFolderPage.model_validate(
        {"items": rows, "total": total, "page": page, "page_size": page_size}
    )


@router.post("/sync", response_model=MasterDocSyncOut)
async def sync_now(runtime: RuntimeDep) -> MasterDocSyncOut:
    outcome = await MasterDocService(runtime).sync(actor="panel")
    return MasterDocSyncOut(
        resultado=outcome.resultado,  # type: ignore[arg-type]
        version=outcome.version,
        errores=outcome.errores,
        cambios_sensibles=outcome.cambios_sensibles,
    )


@router.get("/changes", response_model=MasterDocChangesOut)
def changes(runtime: RuntimeDep) -> MasterDocChangesOut:
    """Diff de la versión pendiente de aprobación y estado de los permisos del documento."""
    return MasterDocChangesOut.model_validate(MasterDocService(runtime).changes_view())


@router.post("/approve", response_model=MasterDocDecisionOut)
def approve(
    body: MasterDocDecisionIn, request: Request, runtime: RuntimeDep
) -> MasterDocDecisionOut:
    result = MasterDocService(runtime).approve(
        body.version, actor="panel", session_ref=_session_ref(request)
    )
    return MasterDocDecisionOut.model_validate(result)


@router.post("/reject", response_model=MasterDocDecisionOut)
def reject(
    body: MasterDocDecisionIn, request: Request, runtime: RuntimeDep
) -> MasterDocDecisionOut:
    result = MasterDocService(runtime).reject(
        body.version, actor="panel", session_ref=_session_ref(request)
    )
    return MasterDocDecisionOut.model_validate(result)


@router.get("/editors", response_model=MasterDocEditorsIO)
def get_editors(runtime: RuntimeDep) -> MasterDocEditorsIO:
    return MasterDocEditorsIO(correos=MasterDocService(runtime).allowed_editors() or [])


@router.put("/editors", response_model=MasterDocEditorsIO)
def put_editors(
    body: MasterDocEditorsIO, request: Request, runtime: RuntimeDep
) -> MasterDocEditorsIO:
    saved = MasterDocService(runtime).set_allowed_editors(
        body.correos, actor="panel", session_ref=_session_ref(request)
    )
    return MasterDocEditorsIO(correos=saved)


@router.get("/facts", response_model=MasterDocFactsOut)
def facts(runtime: RuntimeDep) -> MasterDocFactsOut:
    """Lo que la IA puede usar: SOLO la versión aprobada."""
    service = MasterDocService(runtime)
    with runtime.session_factory() as session:
        doc = approved_doc(session)
    version = service.contract_view()["version"]
    if doc is None:
        return MasterDocFactsOut(
            version=None,
            precios=[],
            promociones=[],
            contacto={},
            condiciones=[],
            materiales=[],
            secciones=[],
        )
    return MasterDocFactsOut(
        version=version,
        precios=[p["texto"] for p in doc.prices],
        promociones=doc.promotions,
        contacto=doc.contact,
        condiciones=doc.conditions,
        materiales=doc.materials,
        secciones=[SECTION_TITLES[k] for k in SECTION_TITLES if doc.sections.get(k, "").strip()],
    )
