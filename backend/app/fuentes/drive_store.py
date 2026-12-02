"""``SourceDriveStore``: guarda la copia adaptada en Drive con subida idempotente.

Ruta: ``<raíz>/Fuentes autorizadas/<red - cuenta>/AAAA-MM/``. Cada archivo lleva
``appProperties {perchas_fuente: sha256(red|id_origen), perchas_kind}``: si ya existe, no se
vuelve a subir. Sigue el patrón de ``assisted_package_service`` sin modificarlo.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

from app.core.clock import to_local
from app.fuentes.constants import FUENTES_FOLDER
from app.fuentes.handles import folder_account
from app.integrations.composio.runtime import run_sync
from app.integrations.google.api import GoogleApi, escape_q, parse_item
from app.integrations.google.constants import DRIVE_BASE, FILE_FIELDS, SCOPE_DRIVE_FILE
from app.integrations.google.errors import GoogleApiError
from app.integrations.google.runtime import GoogleRuntime
from app.repositories.google_state_repository import GoogleStateRepository
from app.services.assisted_package_service import UPLOAD_URL, clean_part
from app.services.drive_tree import DriveTree

_LABELS = {"INSTAGRAM": "Instagram", "FACEBOOK": "Facebook", "TIKTOK": "TikTok"}
_MIME_BY_EXT = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp", "mp4": "video/mp4"}


@dataclass(frozen=True)
class StoredFile:
    file_id: str
    folder_id: str
    created: bool


def source_fingerprint(red: str, id_origen: str) -> str:
    return hashlib.sha256(f"{red}|{id_origen}".encode()).hexdigest()


class SourceDriveStore:
    def __init__(self, runtime: GoogleRuntime) -> None:
        self._rt = runtime

    def drive_ready(self) -> bool:
        """¿Hay carpeta raíz de Drive elegida? (lectura local, sin red)."""
        try:
            with self._rt.session_factory() as session:
                return DriveTree.load(GoogleStateRepository(session)).root_id is not None
        except Exception:
            return False

    def store(
        self,
        *,
        red: str,
        identificador: str,
        id_origen: str,
        published_at: datetime,
        path: Path,
        kind: str = "media",
    ) -> StoredFile:
        return run_sync(
            self.store_async(
                red=red,
                identificador=identificador,
                id_origen=id_origen,
                published_at=published_at,
                path=path,
                kind=kind,
            )
        )

    async def store_async(
        self,
        *,
        red: str,
        identificador: str,
        id_origen: str,
        published_at: datetime,
        path: Path,
        kind: str = "media",
    ) -> StoredFile:
        self._rt.auth.require_scope(SCOPE_DRIVE_FILE)
        with self._rt.session_factory() as session:
            root_id = DriveTree.load(GoogleStateRepository(session)).require_root()
        local = to_local(published_at)
        ext = path.suffix.lower().lstrip(".")
        label = _LABELS[red.upper()]
        name = (
            f"{local:%Y-%m-%d} {label} {hashlib.sha256(id_origen.encode()).hexdigest()[:8]}.{ext}"
        )
        account_folder = clean_part(f"{label} - {folder_account(red, identificador)}")
        mime = _MIME_BY_EXT.get(ext, "application/octet-stream")
        content = path.read_bytes()
        fingerprint = source_fingerprint(red, id_origen)
        async with self._rt.open_http() as http:
            api = GoogleApi(http, self._rt.auth, self._rt.sleep)
            top = await self._ensure_folder(api, root_id, FUENTES_FOLDER)
            account = await self._ensure_folder(api, top, account_folder)
            month = await self._ensure_folder(api, account, f"{local:%Y-%m}")
            existing = await self._query(api, month, fingerprint, kind)
            if existing:
                return StoredFile(existing, month, created=False)
            file_id = await self._upload(
                http, api, month, clean_part(name), mime, content, fingerprint, kind
            )
        return StoredFile(file_id, month, created=True)

    @staticmethod
    async def _ensure_folder(api: GoogleApi, parent: str, name: str) -> str:
        found = await api.find_child_folder(parent, name)
        return (found if found is not None else await api.create_folder(name, parent)).id

    @staticmethod
    async def _query(api: GoogleApi, folder_id: str, fingerprint: str, kind: str) -> str | None:
        q = (
            f"'{folder_id}' in parents and trashed = false and "
            f"appProperties has {{ key='perchas_fuente' and value='{escape_q(fingerprint)}' }} and "
            f"appProperties has {{ key='perchas_kind' and value='{escape_q(kind)}' }}"
        )
        response = await api.request(
            "GET",
            f"{DRIVE_BASE}/files",
            params={
                "q": q,
                "pageSize": "10",
                "fields": f"files({FILE_FIELDS})",
                "spaces": "drive",
            },
            max_bytes=2_000_000,
        )
        files = response.json().get("files") or []
        items = [parse_item(f) for f in files if isinstance(f, dict)]
        return items[0].id if items else None

    async def _authed(
        self,
        http: Any,
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        params: dict[str, str] | None = None,
        json_body: Any = None,
        content: bytes | None = None,
    ) -> httpx.Response:
        force = False
        while True:
            token = await self._rt.auth.access_token(http, force=force)
            response: httpx.Response = await http.request(
                method,
                url,
                headers={"Authorization": f"Bearer {token}", **headers},
                params=params,
                json=json_body,
                content=content,
                max_bytes=2_000_000,
            )
            if response.status_code == 401 and not force:
                force = True
                self._rt.auth.clear_cache()
                continue
            return response

    async def _upload(
        self,
        http: Any,
        api: GoogleApi,
        folder_id: str,
        name: str,
        mime: str,
        content: bytes,
        fingerprint: str,
        kind: str,
    ) -> str:
        del api
        metadata = {
            "name": name,
            "parents": [folder_id],
            "mimeType": mime,
            "appProperties": {"perchas_fuente": fingerprint, "perchas_kind": kind},
        }
        start = await self._authed(
            http,
            "POST",
            UPLOAD_URL,
            params={"uploadType": "resumable", "fields": "id"},
            headers={"X-Upload-Content-Type": mime},
            json_body=metadata,
        )
        location = start.headers.get("location")
        if start.status_code != 200 or not location:
            raise GoogleApiError("Google no aceptó iniciar la subida de la pieza.")
        done = await self._authed(
            http, "PUT", location, headers={"Content-Type": mime}, content=content
        )
        try:
            data = done.json()
        except ValueError:
            data = {}
        file_id = data.get("id") if isinstance(data, dict) else None
        if done.status_code not in (200, 201) or not isinstance(file_id, str):
            raise GoogleApiError("Google no aceptó la subida de la pieza.")
        return file_id
