"""Pone una canción de la biblioteca en la copia adaptada de un video (P-21, P-32).

La copia con música es una copia adaptada NUEVA (``<sha256>.mp4`` en el almacén de copias): la
huella del archivo cambia, así que lo aprobado antes deja de valer y el dueño debe aprobar de
nuevo lo que ve. La copia sin música se conserva (se renueva su caducidad) para poder quitar la
música mientras la publicación siga pendiente.
"""

from __future__ import annotations

import contextlib
import logging
import threading
from dataclasses import dataclass
from typing import Protocol

from app.core.errors import ConflictError, ValidationAppError
from app.media.errors import MediaError, MediaToolError
from app.media.inspector import MediaInspector
from app.media.music import MusicProcessor
from app.media.process import sha256_file
from app.media.profiles import MediaKind, get_profile
from app.media.results import AdaptationResult, AdaptStatus
from app.media.workdir import WorkDir
from app.music.library import MusicLibrary, Song
from app.wiring.media_store import AdaptedMediaStore

logger = logging.getLogger(__name__)

_DEFAULT_AUDIO_KBPS = 128


@dataclass(frozen=True)
class MixResult:
    sha256: str
    bytes: int


class BackgroundMusicPort(Protocol):
    """Lo que la aprobación necesita para poner o quitar la música de un video."""

    @property
    def turn(self) -> threading.Lock:
        """Turno del cliente: un solo cambio de música a la vez."""
        ...

    @property
    def library(self) -> MusicLibrary: ...

    def is_video(self, sha256: str) -> bool:
        """¿Hay una copia vigente con esa huella y es un video?"""
        ...

    def discard(self, sha256: str) -> None:
        """Borra una copia con música que ya no usa ninguna publicación (no lanza)."""
        ...

    def mix(
        self,
        base_sha256: str,
        song: Song,
        *,
        profile_key: str | None,
        volume: int,
        keep_original: bool,
    ) -> MixResult:
        """Crea y registra la copia con música. Lanza ``AppError`` con el motivo en español."""
        ...


class BackgroundMusic:
    """Implementación real: FFmpeg sobre el almacén de copias adaptadas."""

    def __init__(
        self,
        store: AdaptedMediaStore,
        library: MusicLibrary,
        processor: MusicProcessor,
    ) -> None:
        self._store = store
        self._turn = threading.Lock()
        self._library = library
        self._processor = processor
        self._workdir = WorkDir(store.root)

    @property
    def turn(self) -> threading.Lock:
        return self._turn

    @property
    def library(self) -> MusicLibrary:
        return self._library

    def is_video(self, sha256: str) -> bool:
        found = self._store.find(sha256)
        return found is not None and found.kind == "video"

    def discard(self, sha256: str) -> None:
        self._store.discard(sha256)

    def mix(
        self,
        base_sha256: str,
        song: Song,
        *,
        profile_key: str | None,
        volume: int,
        keep_original: bool,
    ) -> MixResult:
        base = self._store.find(base_sha256)
        if base is None or base.kind != "video":
            raise ConflictError(
                "La copia del video ya no está disponible en este equipo; no se puede cambiar "
                "la música. Rechace la publicación y vuelva a prepararla.",
                code="copia_no_disponible",
            )
        try:
            profile = get_profile(profile_key) if profile_key else None
        except KeyError:
            profile = None
        inspector = MediaInspector(
            self._processor.tools,
            allowed_roots=[self._store.root],
            workdir_root=self._store.root,
        )
        out = self._workdir.new_path("mp4")
        try:
            self._workdir.check_capacity(inspector.limits)  # cuota y espacio libre (F4-02)
            info = inspector.inspect(base.path)
            if info.kind is not MediaKind.VIDEO or info.duration_s is None:
                raise ValidationAppError("La música solo se puede poner en videos.")
            self._processor.mix(
                base.path,
                song.path,
                song.formato,
                out,
                duration_s=info.duration_s,
                video_has_audio=info.has_audio,
                volume=volume,
                keep_original=keep_original,
                audio_kbps=profile.audio_kbps if profile is not None else _DEFAULT_AUDIO_KBPS,
            )
            result = inspector.inspect(out)
            if profile is not None and result.size_bytes > profile.max_bytes:
                raise ValidationAppError(
                    "Con la música el video supera el tamaño permitido para esta red.",
                    code="demasiado_grande",
                )
            digest = sha256_file(out)
            registered = self._store.register(
                AdaptationResult(
                    status=AdaptStatus.ADAPTED,
                    profile_key=profile_key or base.profile or "video",
                    output_path=out,
                    sha256=digest,
                    size_bytes=result.size_bytes,
                    width=result.width,
                    height=result.height,
                    duration_s=result.duration_s,
                    mime_type="video/mp4",
                )
            )
            if registered.output_path == out:  # no se pudo mover al almacén
                raise MediaToolError("No se pudo guardar el video con música.")
        except MediaError as exc:
            with contextlib.suppress(OSError):
                out.unlink(missing_ok=True)
            raise ValidationAppError(
                f"No se pudo poner la música: {exc.message}", code="musica_fallo"
            ) from exc
        except Exception:
            with contextlib.suppress(OSError):
                out.unlink(missing_ok=True)
            raise
        self._store.keep_alive(base_sha256)
        return MixResult(digest, result.size_bytes)
