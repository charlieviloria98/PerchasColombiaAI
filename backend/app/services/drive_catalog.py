"""Explorador de Drive para el panel: carpeta raíz, carpetas, archivos y mapeo de categorías.

- Modo ``inventario`` (carpeta raíz ya elegida): todo sale del inventario local y del índice de
  carpetas; no se consulta nada fuera del árbol raíz (T-21).
- Modo ``seleccion`` (el dueño todavía elige la raíz o el documento maestro): lista SOLO
  carpetas (id y nombre) de Drive de forma navegable. Es la única excepción a la regla del árbol
  y existe porque, antes de elegir la raíz, no hay árbol.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from app.core.errors import ValidationAppError
from app.integrations.google.api import GoogleApi
from app.integrations.google.constants import (
    DOC_MIME,
    KEY_CATEGORY_MAP,
    KEY_DRIVE_FILE_INDEX,
    KEY_DRIVE_FOLDERS,
    KEY_DRIVE_ROOT,
    KEY_DRIVE_SYNC,
    SCOPE_DRIVE_READONLY,
)
from app.integrations.google.errors import OutsideRootError
from app.integrations.google.runtime import GoogleRuntime
from app.media.workdir import sanitize_display_name
from app.models.enums import MediaType
from app.repositories.drive_inventory_repository import DriveInventoryRepository
from app.repositories.google_state_repository import GoogleStateRepository
from app.services.drive_tree import DriveTree

_SLUG = re.compile(r"^[a-z0-9_]{1,50}$")


@dataclass(frozen=True)
class BrowseEntry:
    id: str
    name: str
    mime: str
    files: int = 0


def _paginate(items: list[dict[str, Any]], page: int, page_size: int) -> list[dict[str, Any]]:
    start = (page - 1) * page_size
    return items[start : start + page_size]


class DriveCatalogService:
    def __init__(self, runtime: GoogleRuntime) -> None:
        self._rt = runtime

    # -- carpeta raíz -------------------------------------------------------------------------
    def root(self) -> dict[str, Any]:
        with self._rt.session_factory() as session:
            root = GoogleStateRepository(session).get(KEY_DRIVE_ROOT)
        if not root.get("id"):
            return {"id": None, "nombre": None, "elegida_en": None}
        return {
            "id": root["id"],
            "nombre": root.get("nombre"),
            "elegida_en": root.get("elegida_en"),
        }

    async def select_root(
        self, folder_id: str, *, actor: str, session_ref: str | None
    ) -> dict[str, Any]:
        self._rt.auth.require_scope(SCOPE_DRIVE_READONLY)
        async with self._rt.open_http() as http:
            item = await GoogleApi(http, self._rt.auth, self._rt.sleep).get_file(folder_id)
        if not item.is_folder or item.trashed:
            raise ValidationAppError("El elemento elegido no es una carpeta de Drive.")
        now = self._rt.clock.now()
        name = sanitize_display_name(item.name)
        with self._rt.session_factory() as session:
            repo = GoogleStateRepository(session)
            repo.put(KEY_DRIVE_ROOT, {"id": item.id, "nombre": name, "elegida_en": now.isoformat()})
            # Otra raíz: el índice anterior ya no vale; el próximo barrido lo reconstruye completo.
            repo.put(KEY_DRIVE_FOLDERS, {"items": {}})
            repo.put(KEY_DRIVE_FILE_INDEX, {"items": {}})
            repo.update(KEY_DRIVE_SYNC, start_page_token=None)
            self._rt.audit(
                session,
                actor=actor,
                action="drive.root_selected",
                entity_type="drive",
                entity_id=item.id,
                payload={"session": session_ref, "nombre": name},
            )
            session.commit()
        return self.root()

    # -- carpetas ------------------------------------------------------------------------------
    def inventory_folders(self, page: int, page_size: int) -> tuple[list[dict[str, Any]], int]:
        with self._rt.session_factory() as session:
            repo = GoogleStateRepository(session)
            tree = DriveTree.load(repo)
            active = {r.drive_file_id for r in DriveInventoryRepository(session).active_rows()}
        counts: dict[str, int] = {}
        for file_id, entry in tree.files.items():
            if file_id in active:
                parent = str(entry.get("p"))
                counts[parent] = counts.get(parent, 0) + 1
        items = [
            {"id": fid, "nombre": node.name, "ruta": node.path, "archivos": counts.get(fid, 0)}
            for fid, node in tree.folders.items()
            if fid != tree.root_id
        ]
        items.sort(key=lambda it: str(it["ruta"]).casefold())
        return _paginate(items, page, page_size), len(items)

    async def browse(
        self, parent: str, *, include_docs: bool, page: int, page_size: int
    ) -> tuple[list[dict[str, Any]], int]:
        """Modo selección: carpetas (y, si se pide, Google Docs) hijas de ``parent``."""
        self._rt.auth.require_scope(SCOPE_DRIVE_READONLY)
        entries: list[BrowseEntry] = []
        async with self._rt.open_http() as http:
            api = GoogleApi(http, self._rt.auth, self._rt.sleep)
            async for items, _ in api.iter_children(parent, only_folders=True):
                entries.extend(BrowseEntry(i.id, i.name, i.mime) for i in items)
            if include_docs:
                async for items, _ in api.iter_children(parent, mime=DOC_MIME):
                    entries.extend(BrowseEntry(i.id, i.name, i.mime) for i in items)
            rows: list[dict[str, Any]] = []
            window = entries[(page - 1) * page_size : page * page_size]
            for entry in window:
                count = 0
                if entry.mime != DOC_MIME:
                    first = await api.list_children_page(entry.id, only_files=True, page_size=1000)
                    count = len(first.items)
                rows.append(
                    {
                        "id": entry.id,
                        "nombre": sanitize_display_name(entry.name),
                        "ruta": sanitize_display_name(entry.name),
                        "archivos": count,
                        "tipo": "documento" if entry.mime == DOC_MIME else "carpeta",
                    }
                )
        return rows, len(entries)

    # -- archivos --------------------------------------------------------------------------------
    def files(
        self, carpeta: str | None, page: int, page_size: int
    ) -> tuple[list[dict[str, Any]], int]:
        with self._rt.session_factory() as session:
            tree = DriveTree.load(GoogleStateRepository(session))
            rows = DriveInventoryRepository(session).active_rows()
        allowed: set[str] | None = None
        if carpeta:
            if not tree.has_folder(carpeta):
                raise OutsideRootError()
            allowed = tree.descendants(carpeta)
        items: list[dict[str, Any]] = []
        for row in rows:
            entry = tree.files.get(row.drive_file_id)
            if entry is None:
                continue
            if allowed is not None and str(entry.get("p")) not in allowed:
                continue
            items.append(
                {
                    "id": row.drive_file_id,
                    "nombre": row.name,
                    "tipo": "imagen" if row.media_type == MediaType.IMAGEN else "video",
                    "ruta": tree.path_of_file(row.drive_file_id),
                    "ultimo_uso": row.last_used_at.isoformat() if row.last_used_at else None,
                    "miniatura_url": f"/api/drive/files/{row.drive_file_id}/thumbnail",
                }
            )
        return _paginate(items, page, page_size), len(items)

    # -- mapeo de categorías ---------------------------------------------------------------------
    def category_map(self) -> dict[str, str]:
        with self._rt.session_factory() as session:
            raw = GoogleStateRepository(session).get(KEY_CATEGORY_MAP).get("items", {})
        return {str(k): str(v) for k, v in raw.items()} if isinstance(raw, dict) else {}

    def set_category_map(
        self, mapping: dict[str, str], *, actor: str, session_ref: str | None
    ) -> dict[str, str]:
        clean: dict[str, str] = {}
        for folder, slug in mapping.items():
            name = sanitize_display_name(folder).strip()
            if not name or len(name) > 120:
                raise ValidationAppError("El nombre de una carpeta del mapeo no es válido.")
            if not _SLUG.match(slug):
                raise ValidationAppError("La categoría debe usar minúsculas, números y guion bajo.")
            clean[name] = slug
        with self._rt.session_factory() as session:
            GoogleStateRepository(session).put(KEY_CATEGORY_MAP, {"items": clean})
            self._rt.audit(
                session,
                actor=actor,
                action="drive.category_map_updated",
                entity_type="drive",
                entity_id=None,
                payload={"session": session_ref, "entradas": len(clean)},
            )
            session.commit()
        return clean
