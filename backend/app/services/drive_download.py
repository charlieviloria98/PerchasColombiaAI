"""Descarga de archivos de Drive al directorio de trabajo (F3-06, T-26, T-29, T-30, P-04).

- El tamaño se comprueba ANTES (campo ``size`` fresco de Drive) y DURANTE la descarga: se baja por
  rangos y se corta por bytes acumulados aunque Drive declare menos de lo que entrega.
- El destino es ``<WorkDir>/<uuid4>.<ext>``; el nombre de Drive nunca forma parte de la ruta.
- Al terminar se verifica el MD5 local contra el de Drive y contra el planificado.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from app.core.errors import ValidationAppError
from app.integrations.google.api import GoogleApi, check_id
from app.integrations.google.constants import (
    DOWNLOAD_CHUNK_BYTES,
    IMAGE_MIMES,
    SCOPE_DRIVE_READONLY,
    VIDEO_MIMES,
)
from app.integrations.google.errors import (
    DriveFileChangedError,
    DriveFileTooLargeError,
    DriveNotFoundError,
)
from app.integrations.google.runtime import GoogleRuntime
from app.media.workdir import WorkDir
from app.models.enums import MediaStatus, MediaType
from app.repositories.drive_inventory_repository import DriveInventoryRepository
from app.repositories.google_state_repository import GoogleStateRepository
from app.services.drive_sync import classify, unfit_reason
from app.services.drive_tree import DriveTree


@dataclass(frozen=True)
class DownloadedFile:
    path: Path
    md5: str
    size: int
    media_type: MediaType
    mime: str


class DriveDownloader:
    def __init__(self, runtime: GoogleRuntime, *, chunk_bytes: int = DOWNLOAD_CHUNK_BYTES) -> None:
        self._rt = runtime
        self._chunk = chunk_bytes

    def _authorize(self, file_id: str) -> None:
        check_id(file_id)
        with self._rt.session_factory() as session:
            DriveTree.load(GoogleStateRepository(session)).check_file(file_id)  # sin HTTP
            row = DriveInventoryRepository(session).get_by_drive_id(file_id)
        if row is None or row.status != MediaStatus.ACTIVO:
            raise DriveNotFoundError("El archivo no está disponible en el inventario.")

    async def download(
        self, file_id: str, workdir: WorkDir, *, expected_md5: str | None = None
    ) -> DownloadedFile:
        self._authorize(file_id)
        self._rt.auth.require_scope(SCOPE_DRIVE_READONLY)
        limits = self._rt.limits
        async with self._rt.open_http() as http:
            api = GoogleApi(http, self._rt.auth, self._rt.sleep)
            item = await api.get_file(file_id)
            kind = classify(item)
            if item.trashed or kind is None:
                raise DriveNotFoundError("El archivo ya no está disponible en Drive.")
            reason = unfit_reason(item, kind, limits)
            if reason == "tamano":
                raise DriveFileTooLargeError()  # ANTES de descargar (campo size)
            if reason is not None:
                raise ValidationAppError("El archivo no cumple los límites de contenido.")
            if expected_md5 and item.md5 and item.md5 != expected_md5.lower():
                raise DriveFileChangedError()  # T-30: cambió desde la planificación
            workdir.check_capacity(limits)
            cap = limits.max_image_bytes if kind == "image" else limits.max_video_bytes
            ext = (IMAGE_MIMES if kind == "image" else VIDEO_MIMES)[item.mime]
            dest = workdir.new_path(ext)
            hasher = hashlib.md5(usedforsecurity=False)  # MD5 de Drive: integridad, no seguridad
            written = 0
            try:
                with dest.open("wb") as handle:
                    start = 0
                    while True:
                        chunk = await api.download_range(file_id, start, start + self._chunk - 1)
                        written += len(chunk.data)
                        if written > cap:
                            raise DriveFileTooLargeError()  # DURANTE: corte por bytes (P-04)
                        if chunk.data:
                            handle.write(chunk.data)
                            hasher.update(chunk.data)
                        if chunk.end_of_file or not chunk.data:
                            break
                        start += len(chunk.data)
                digest = hasher.hexdigest()
                if item.size is not None and written != item.size:
                    raise DriveFileChangedError("La descarga quedó incompleta; se descartó.")
                if item.md5 and digest != item.md5:
                    raise DriveFileChangedError("El contenido descargado no coincide con Drive.")
                if expected_md5 and digest != expected_md5.lower():
                    raise DriveFileChangedError()
            except BaseException:
                workdir.discard(dest)  # nunca queda un parcial
                raise
        return DownloadedFile(
            path=dest,
            md5=digest,
            size=written,
            media_type=MediaType.IMAGEN if kind == "image" else MediaType.VIDEO,
            mime=item.mime,
        )

    async def verify_unchanged(self, file_id: str, expected_md5: str) -> bool:
        """¿Sigue el archivo igual que cuando se planificó? (revalidación antes de publicar)."""
        self._authorize(file_id)
        self._rt.auth.require_scope(SCOPE_DRIVE_READONLY)
        async with self._rt.open_http() as http:
            item = await GoogleApi(http, self._rt.auth, self._rt.sleep).get_file(file_id)
        return not item.trashed and item.md5 is not None and item.md5 == expected_md5.lower()
