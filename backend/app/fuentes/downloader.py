"""``MediaDownloader``: descarga un medio de un CDN autorizado con ``SafeHttpClient``.

* Solo HTTPS al puerto 443, sin credenciales, solo IP públicas fijadas y revalidando cada
  redirección (lo hace ``core/http.py``); además, el host inicial debe tener la forma exacta de
  un CDN de su red (``media_hosts``).
* Al CDN no se envía ninguna credencial ni cookie: solo ``Accept`` y un User-Agent genérico.
* Los nombres locales son UUID (``WorkDir.new_path``). El tipo sale de los bytes, no de la URL.
* Nunca se registra la URL: en los logs va solo el host.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import httpx

from app.core.http import BlockedRequestError, SafeHttpClient
from app.fuentes import constants as k
from app.fuentes.media_hosts import is_allowed_media_host
from app.integrations.composio.runtime import run_sync
from app.media.inspector import detect_format
from app.media.workdir import WorkDir

logger = logging.getLogger(__name__)

_EXT_BY_FORMAT: Final[dict[str, str]] = {
    "jpeg": "jpg",
    "png": "png",
    "webp": "webp",
    "mp4": "mp4",
    "mov": "mov",
}
_IMAGE_FORMATS: Final[frozenset[str]] = frozenset({"jpeg", "png", "webp"})


class DownloadError(Exception):
    """Fallo de descarga con un código estable (``codigo``) y un motivo en español."""

    def __init__(self, codigo: str, motivo: str, *, retryable: bool = False) -> None:
        super().__init__(motivo)
        self.codigo = codigo
        self.motivo = motivo
        #: ``True``: la URL pudo caducar; se reintenta si la publicación vuelve a aparecer.
        self.retryable = retryable


@dataclass(frozen=True)
class DownloadedFile:
    path: Path
    size_bytes: int
    sha256: str
    format: str

    @property
    def is_image(self) -> bool:
        return self.format in _IMAGE_FORMATS


def default_http_factory() -> SafeHttpClient:
    return SafeHttpClient(
        (),
        allowed_host_suffixes=k.CDN_SUFFIXES,
        timeout=k.DOWNLOAD_TIMEOUT,
        max_redirects=k.DOWNLOAD_MAX_REDIRECTS,
        max_response_bytes=k.MAX_VIDEO_BYTES,
    )


class MediaDownloader:
    def __init__(
        self,
        workdir: WorkDir,
        http_factory: Callable[[], SafeHttpClient] = default_http_factory,
    ) -> None:
        self._workdir = workdir
        self._http_factory = http_factory

    def download(self, url: str, red: str, kind: str) -> DownloadedFile:
        """Descarga ``url`` (síncrono; el worker no tiene bucle propio)."""
        return run_sync(self.download_async(url, red, kind))

    async def download_async(self, url: str, red: str, kind: str) -> DownloadedFile:
        try:
            host = httpx.URL(url).host
        except httpx.InvalidURL as exc:
            raise DownloadError("url_invalida", "El enlace del medio no es válido.") from exc
        if not is_allowed_media_host(host, red):
            logger.warning("Fuentes: host de medio no permitido (%s)", host)
            raise DownloadError("host_no_permitido", "El medio no está en un servidor permitido.")
        limit = k.MAX_IMAGE_BYTES if kind == "image" else k.MAX_VIDEO_BYTES
        client = self._http_factory()
        try:
            response = await client.request(
                "GET",
                url,
                headers={"Accept": "*/*", "User-Agent": k.DOWNLOAD_USER_AGENT},
                max_bytes=limit,
            )
        except BlockedRequestError as exc:
            message = str(exc)
            logger.warning("Fuentes: descarga bloqueada (%s)", host)
            if "redirecciones" in message:
                raise DownloadError(
                    "host_no_permitido", "El medio redirige a otro servidor."
                ) from exc
            if "tamaño" in message:
                raise DownloadError(
                    "demasiado_grande", "El medio supera el tamaño permitido."
                ) from exc
            raise DownloadError(
                "descarga_bloqueada", "La descarga fue bloqueada por seguridad."
            ) from exc
        except httpx.HTTPError as exc:
            logger.warning("Fuentes: fallo de red al descargar (%s)", host)
            raise DownloadError("red", "No se pudo descargar el medio.", retryable=True) from exc
        finally:
            await client.aclose()
        final_host = response.url.host
        if not is_allowed_media_host(final_host, red):  # M1: también el host FINAL
            logger.warning("Fuentes: la descarga terminó en un host no permitido (%s)", final_host)
            raise DownloadError("host_no_permitido", "El medio no está en un servidor permitido.")
        if response.status_code in (401, 403, 404, 410):
            raise DownloadError(
                f"cdn_{response.status_code}",
                "El enlace del medio caducó o ya no está disponible.",
                retryable=True,
            )
        if response.status_code != 200:
            raise DownloadError(
                "cdn_error", "El servidor del medio respondió con un error.", retryable=True
            )
        content = response.content
        if not content:
            raise DownloadError("vacio", "El medio descargado está vacío.")
        fmt = detect_format(content[:64])
        if fmt is None:
            raise DownloadError(
                "formato_no_permitido", "El medio no es una imagen ni un video permitido."
            )
        if len(content) > (k.MAX_IMAGE_BYTES if fmt in _IMAGE_FORMATS else k.MAX_VIDEO_BYTES):
            raise DownloadError("demasiado_grande", "El medio supera el tamaño permitido.")
        path = self._workdir.new_path(_EXT_BY_FORMAT[fmt])
        path.write_bytes(content)
        return DownloadedFile(path, len(content), hashlib.sha256(content).hexdigest(), fmt)
