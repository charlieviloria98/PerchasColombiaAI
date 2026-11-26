"""Miniaturas servidas desde el mismo origen (la CSP bloquea imágenes externas).

``thumbnailLink`` caduca en horas, así que NUNCA se guarda: se pide a Drive cuando hace falta, se
descarga con el cliente seguro (solo el host de miniaturas de Google), se valida como imagen por
su CONTENIDO (firma de bytes; el ``Content-Type`` del servidor no se usa) y se cachea en disco
con TTL. El nombre del archivo en disco es un hash del ``fileId`` (T-26).
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from app.integrations.google.api import GoogleApi, check_id
from app.integrations.google.constants import (
    SCOPE_DRIVE_READONLY,
    THUMBNAIL_HOSTS,
    THUMBNAIL_MAX_BYTES,
    THUMBNAIL_TTL_SECONDS,
)
from app.integrations.google.errors import DriveNotFoundError, GoogleApiError
from app.integrations.google.runtime import GoogleRuntime
from app.models.enums import MediaStatus
from app.repositories.drive_inventory_repository import DriveInventoryRepository
from app.repositories.google_state_repository import GoogleStateRepository
from app.services.drive_tree import DriveTree

THUMB_SIZE = 480
_SIZE_SUFFIX = re.compile(r"=s\d+(-c)?$|=w\d+(-h\d+)?(-c)?$")


@dataclass(frozen=True)
class Thumbnail:
    data: bytes
    content_type: str


def sniff_image(data: bytes) -> str | None:
    """Tipo de imagen por firma de bytes (JPEG, PNG o WEBP). ``None`` si no es una imagen válida."""
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def resize_link(link: str) -> str:
    return _SIZE_SUFFIX.sub("", link) + f"=s{THUMB_SIZE}"


class DriveThumbnailService:
    def __init__(self, runtime: GoogleRuntime) -> None:
        self._rt = runtime
        self._ttl = runtime.thumbnail_ttl_seconds or THUMBNAIL_TTL_SECONDS

    def _paths(self, file_id: str) -> tuple[Path, Path]:
        digest = hashlib.sha256(file_id.encode("utf-8")).hexdigest()
        base = self._rt.thumbnail_dir
        return base / f"{digest}.bin", base / f"{digest}.json"

    def _read_cache(self, file_id: str) -> Thumbnail | None:
        data_path, meta_path = self._paths(file_id)
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            fetched = datetime.fromisoformat(meta["fetched_at"])
            if (self._rt.clock.now() - fetched).total_seconds() >= self._ttl:
                return None
            data = data_path.read_bytes()
        except (OSError, ValueError, KeyError):
            return None
        content_type = sniff_image(data)
        return Thumbnail(data, content_type) if content_type else None

    def _write_cache(self, file_id: str, data: bytes) -> None:
        data_path, meta_path = self._paths(file_id)
        data_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = data_path.with_name(f"{uuid.uuid4()}.tmp")
        tmp.write_bytes(data)
        tmp.replace(data_path)
        meta_path.write_text(
            json.dumps({"fetched_at": self._rt.clock.now().isoformat()}), encoding="utf-8"
        )

    def _authorize(self, file_id: str) -> None:
        """El archivo debe estar en el inventario y dentro del árbol raíz (F3-03)."""
        check_id(file_id)
        with self._rt.session_factory() as session:
            tree = DriveTree.load(GoogleStateRepository(session))
            tree.check_file(file_id)
            row = DriveInventoryRepository(session).get_by_drive_id(file_id)
        if row is None or row.status != MediaStatus.ACTIVO:
            raise DriveNotFoundError()

    async def get(self, file_id: str) -> Thumbnail:
        self._authorize(file_id)
        cached = self._read_cache(file_id)
        if cached is not None:
            return cached
        self._rt.auth.require_scope(SCOPE_DRIVE_READONLY)
        async with self._rt.open_http() as http:
            api = GoogleApi(http, self._rt.auth, self._rt.sleep)
            raw = await api.get_file_raw(file_id, "thumbnailLink,trashed")
            link = raw.get("thumbnailLink")
            if raw.get("trashed") or not isinstance(link, str) or not link:
                raise DriveNotFoundError("Este archivo no tiene miniatura en Drive.")
            token = await self._rt.auth.access_token(http)
        parsed = urlsplit(link)
        if parsed.scheme != "https" or (parsed.hostname or "").lower() not in THUMBNAIL_HOSTS:
            raise GoogleApiError("Google devolvió una dirección de miniatura no permitida.")
        async with self._rt.open_thumb_http() as thumb_http:
            response = await thumb_http.get(
                resize_link(link),
                headers={"Authorization": f"Bearer {token}", "Accept": "image/*"},
                max_bytes=THUMBNAIL_MAX_BYTES,
            )
        if response.status_code != 200:
            raise DriveNotFoundError("No se pudo obtener la miniatura.")
        content_type = sniff_image(response.content)
        if content_type is None:
            raise GoogleApiError("La miniatura recibida no es una imagen válida.")
        self._write_cache(file_id, response.content)
        return Thumbnail(response.content, content_type)
