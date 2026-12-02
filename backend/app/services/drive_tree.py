"""Árbol de la carpeta raíz de contenido y control de pertenencia (T-21, F3-03).

La carpeta raíz la elige el dueño en el panel (nunca hay IDs codificados). El índice de
carpetas y archivos se guarda en ``settings``. Cualquier operación sobre un ``fileId`` debe
pasar por ``check_file``/``check_folder``: un identificador fuera del árbol se rechaza SIN
llamada HTTP.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.approvals.ports import ASSISTED_FOLDERS
from app.fuentes.constants import FUENTES_FOLDER
from app.integrations.google.constants import (
    KEY_DRIVE_FILE_INDEX,
    KEY_DRIVE_FOLDERS,
    KEY_DRIVE_ROOT,
)
from app.integrations.google.errors import OutsideRootError, RootNotConfiguredError
from app.repositories.google_state_repository import GoogleStateRepository

#: P-22: carpetas donde la app deja los paquetes de WhatsApp y TikTok; NO son contenido.
#: ADR-025: «Fuentes autorizadas» tampoco es contenido (el planificador volvería a publicarlo).
ASSISTED_FOLDER_NAMES: frozenset[str] = frozenset(
    n.casefold() for n in (*ASSISTED_FOLDERS.values(), FUENTES_FOLDER)
)


def is_assisted_folder(name: str, directly_under_root: bool) -> bool:
    """¿Es la carpeta «Para WhatsApp»/«Para TikTok» de primer nivel? (se excluye del inventario)."""
    return directly_under_root and name.strip().casefold() in ASSISTED_FOLDER_NAMES


@dataclass
class FolderNode:
    name: str
    parent: str | None
    path: str
    top: str | None  # carpeta de primer nivel (categoría); None para la raíz


@dataclass
class DriveTree:
    root_id: str | None = None
    root_name: str = ""
    folders: dict[str, FolderNode] = field(default_factory=dict)
    #: fileId -> {"p": carpeta padre, "why": motivo si no es apto, "dup": id canónico}
    files: dict[str, dict[str, Any]] = field(default_factory=dict)

    # -- persistencia ------------------------------------------------------------------------
    @classmethod
    def load(cls, repo: GoogleStateRepository) -> DriveTree:
        root = repo.get(KEY_DRIVE_ROOT)
        raw_folders = repo.get(KEY_DRIVE_FOLDERS).get("items", {})
        raw_files = repo.get(KEY_DRIVE_FILE_INDEX).get("items", {})
        folders: dict[str, FolderNode] = {}
        for fid, data in raw_folders.items():
            if isinstance(data, dict):
                folders[fid] = FolderNode(
                    name=str(data.get("n", "")),
                    parent=data.get("p"),
                    path=str(data.get("path", "")),
                    top=data.get("top"),
                )
        files = {k: v for k, v in raw_files.items() if isinstance(v, dict)}
        return cls(
            root_id=root.get("id"),
            root_name=str(root.get("nombre", "")),
            folders=folders,
            files=files,
        )

    def save(self, repo: GoogleStateRepository) -> None:
        repo.put(
            KEY_DRIVE_FOLDERS,
            {
                "items": {
                    fid: {"n": n.name, "p": n.parent, "path": n.path, "top": n.top}
                    for fid, n in self.folders.items()
                }
            },
        )
        repo.put(KEY_DRIVE_FILE_INDEX, {"items": self.files})

    # -- consultas ---------------------------------------------------------------------------
    def require_root(self) -> str:
        if not self.root_id:
            raise RootNotConfiguredError()
        return self.root_id

    def has_folder(self, folder_id: str) -> bool:
        return folder_id in self.folders

    def has_file(self, file_id: str) -> bool:
        return file_id in self.files

    def check_file(self, file_id: str) -> None:
        """Rechaza un ``fileId`` fuera del árbol raíz, SIN llamada HTTP."""
        self.require_root()
        if file_id not in self.files:
            raise OutsideRootError()

    def check_folder(self, folder_id: str) -> None:
        self.require_root()
        if folder_id not in self.folders:
            raise OutsideRootError()

    def path_of_file(self, file_id: str) -> str:
        entry = self.files.get(file_id)
        if entry is None:
            return ""
        node = self.folders.get(str(entry.get("p")))
        return node.path if node else ""

    def descendants(self, folder_id: str) -> set[str]:
        """``folder_id`` y todas sus subcarpetas."""
        out = {folder_id}
        changed = True
        while changed:
            changed = False
            for fid, node in self.folders.items():
                if fid not in out and node.parent in out:
                    out.add(fid)
                    changed = True
        return out
