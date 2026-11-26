"""Carpetas de campañas por año y mes: ``Campañas/<AAAA>/<MM - Mes>`` dentro de la raíz.

Se crean bajo demanda con el scope ``drive.file`` y de forma idempotente: primero se busca (caché
local + consulta por nombre y padre); solo si no existe se crea. Prompt maestro, sección 15.
"""

from __future__ import annotations

import asyncio
import weakref
from dataclasses import dataclass

from app.core.errors import ValidationAppError
from app.integrations.google.api import GoogleApi
from app.integrations.google.constants import KEY_CAMPAIGN_FOLDERS, SCOPE_DRIVE_FILE
from app.integrations.google.errors import DriveNotFoundError
from app.integrations.google.runtime import GoogleRuntime
from app.repositories.google_state_repository import GoogleStateRepository
from app.services.drive_tree import DriveTree, FolderNode

CAMPAIGNS_FOLDER = "Campañas"
MONTHS_ES = (
    "Enero",
    "Febrero",
    "Marzo",
    "Abril",
    "Mayo",
    "Junio",
    "Julio",
    "Agosto",
    "Septiembre",
    "Octubre",
    "Noviembre",
    "Diciembre",
)

_LOCKS: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = (
    weakref.WeakKeyDictionary()
)


def month_folder_name(month: int) -> str:
    return f"{month:02d} - {MONTHS_ES[month - 1]}"


@dataclass(frozen=True)
class CampaignFolder:
    folder_id: str
    path: str
    created: bool


def _lock() -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    lock = _LOCKS.get(loop)
    if lock is None:
        lock = _LOCKS[loop] = asyncio.Lock()
    return lock


class DriveCampaignFolders:
    def __init__(self, runtime: GoogleRuntime) -> None:
        self._rt = runtime

    async def ensure(self, year: int, month: int) -> CampaignFolder:
        if not 2000 <= year <= 2100 or not 1 <= month <= 12:
            raise ValidationAppError("El año o el mes de la campaña no son válidos.")
        self._rt.auth.require_scope(SCOPE_DRIVE_FILE)
        async with _lock(), self._rt.open_http() as http:
            api = GoogleApi(http, self._rt.auth, self._rt.sleep)
            with self._rt.session_factory() as session:
                repo = GoogleStateRepository(session)
                tree = DriveTree.load(repo)
                root_id = tree.require_root()
                cache = repo.get(KEY_CAMPAIGN_FOLDERS)
            created_any = False
            new_nodes: dict[str, FolderNode] = {}
            camp_path = CAMPAIGNS_FOLDER
            year_name = f"{year:04d}"
            month_name = month_folder_name(month)

            async def ensure_child(parent: str, name: str, cached: str | None) -> tuple[str, bool]:
                if cached:
                    try:
                        item = await api.get_file(cached)
                        if not item.trashed and parent in item.parents:
                            return cached, False
                    except DriveNotFoundError:
                        pass
                found = await api.find_child_folder(parent, name)
                if found is not None:
                    return found.id, False
                return (await api.create_folder(name, parent)).id, True

            camp_id, made = await ensure_child(root_id, CAMPAIGNS_FOLDER, cache.get("campanas"))
            created_any |= made
            new_nodes[camp_id] = FolderNode(CAMPAIGNS_FOLDER, root_id, camp_path, camp_id)
            years = cache.setdefault("years", {})
            year_entry = years.setdefault(year_name, {"id": None, "months": {}})
            year_id, made = await ensure_child(camp_id, year_name, year_entry.get("id"))
            created_any |= made
            year_path = f"{camp_path}/{year_name}"
            new_nodes[year_id] = FolderNode(year_name, camp_id, year_path, camp_id)
            month_key = f"{month:02d}"
            month_id, made = await ensure_child(
                year_id, month_name, year_entry["months"].get(month_key)
            )
            created_any |= made
            full_path = f"{year_path}/{month_name}"
            new_nodes[month_id] = FolderNode(month_name, year_id, full_path, camp_id)
            cache["campanas"] = camp_id
            year_entry["id"] = year_id
            year_entry["months"][month_key] = month_id

            with self._rt.session_factory() as session:
                repo = GoogleStateRepository(session)
                tree = DriveTree.load(repo)
                tree.folders.setdefault(root_id, FolderNode(tree.root_name, None, "", None))
                tree.folders.update(new_nodes)
                tree.save(repo)
                repo.put(KEY_CAMPAIGN_FOLDERS, cache)
                if created_any:
                    self._rt.audit(
                        session,
                        actor="sistema",
                        action="drive.campaign_folder_created",
                        entity_type="drive",
                        entity_id=month_id,
                        payload={"ruta": full_path},
                    )
                session.commit()
        return CampaignFolder(folder_id=month_id, path=full_path, created=created_any)
