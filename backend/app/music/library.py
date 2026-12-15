"""Biblioteca de canciones del cliente (``<datos>/musica``).

Cada canción se guarda como ``<sha256>.<mp3|m4a>`` (el nombre sale del hash del archivo YA
limpio, nunca del nombre que subió el usuario: T-26) junto a ``<sha256>.json`` con el nombre
para mostrar, el formato, la duración y la fecha. Cada cliente tiene su propia carpeta de datos,
así que su biblioteca es solo suya.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import math
import os
import re
import shutil
import threading
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Final

from app.core.clock import Clock
from app.core.errors import ConflictError, NotFoundError, ValidationAppError
from app.media.errors import MediaError
from app.media.limits import GB, MediaLimits
from app.media.music import AudioFormat, MusicProcessor, detect_audio_format
from app.media.workdir import sanitize_display_name

logger = logging.getLogger(__name__)

SONG_ID: Final[re.Pattern[str]] = re.compile(r"^[0-9a-f]{64}$")
MAX_SONGS: Final[int] = 200
#: Cuota total de la biblioteca de un cliente.
MAX_TOTAL_BYTES: Final[int] = 1 * GB
MAX_NAME_CHARS: Final[int] = 120
_CHUNK: Final[int] = 1024 * 1024
_HEAD: Final[int] = 64
_EXT: Final[dict[str, AudioFormat]] = {"mp3": "mp3", "m4a": "m4a"}
_MIME: Final[dict[AudioFormat, str]] = {"mp3": "audio/mpeg", "m4a": "audio/mp4"}


@dataclass(frozen=True)
class Song:
    id: str
    nombre: str
    formato: AudioFormat
    duracion_s: float
    bytes: int
    subida_en: str
    path: Path

    @property
    def mime_type(self) -> str:
        return _MIME[self.formato]


def _display_name(filename: str | None) -> str:
    raw = (filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    stem = raw.rsplit(".", 1)[0] if "." in raw else raw
    clean = sanitize_display_name(unicodedata.normalize("NFC", stem)).strip()
    clean = re.sub(r"\s+", " ", clean)
    return clean[:MAX_NAME_CHARS] or "Canción sin nombre"


class MusicLibrary:
    """Canciones guardadas en disco. Seguro entre hilos (un candado por proceso)."""

    def __init__(self, root: Path, processor: MusicProcessor, clock: Clock) -> None:
        self._root = root
        self._processor = processor
        self._clock = clock
        self._lock = threading.Lock()
        self._upload_lock = threading.Lock()  # una subida a la vez: topes exactos

    @property
    def root(self) -> Path:
        return self._root

    @property
    def max_bytes(self) -> int:
        return self._processor.limits.max_bytes

    # ------------------------------------------------------------------ lectura
    def list(self) -> list[Song]:
        if not self._root.is_dir():
            return []
        songs = [s for meta in self._root.glob("*.json") if (s := self._load(meta.stem))]
        return sorted(songs, key=lambda s: (s.nombre.casefold(), s.id))

    def get(self, song_id: str) -> Song | None:
        return self._load(song_id) if SONG_ID.match(song_id or "") else None

    def require(self, song_id: str) -> Song:
        song = self.get(song_id)
        if song is None:
            raise NotFoundError("Esa canción ya no está en la biblioteca.")
        return song

    def _load(self, song_id: str) -> Song | None:
        if not SONG_ID.match(song_id):
            return None
        try:
            meta = json.loads((self._root / f"{song_id}.json").read_text(encoding="utf-8"))
            fmt = _EXT[str(meta["formato"])]
            path = self._root / f"{song_id}.{fmt}"
            if not path.is_file() or path.is_symlink():
                return None
            duration = float(meta["duracion_s"])
            if not math.isfinite(duration):
                return None
            return Song(
                id=song_id,
                nombre=str(meta["nombre"])[:MAX_NAME_CHARS],
                formato=fmt,
                duracion_s=duration,
                bytes=int(meta["bytes"]),
                subida_en=str(meta["subida_en"]),
                path=path,
            )
        except (OSError, ValueError, KeyError, TypeError):
            return None

    # ------------------------------------------------------------------ subir
    def add(self, source: BinaryIO, filename: str | None) -> Song:
        """Guarda una canción subida (MP3 o M4A). Si ya estaba, devuelve la existente."""
        if not self._upload_lock.acquire(blocking=False):
            raise ConflictError(
                "Ya se está subiendo otra canción. Espere a que termine e inténtelo de nuevo.",
                code="subida_ocupada",
            )
        try:
            self._check_room()
            return self._add(source, filename)
        finally:
            self._upload_lock.release()

    def _check_room(self) -> None:
        self._root.mkdir(parents=True, exist_ok=True)
        songs = self.list()
        used = sum(s.path.stat().st_size for s in songs)
        if len(songs) >= MAX_SONGS or used + self.max_bytes > MAX_TOTAL_BYTES:
            raise ConflictError(
                "La biblioteca de canciones está llena. Quite alguna antes de subir otra.",
                code="biblioteca_llena",
            )
        if shutil.disk_usage(self._root).free < MediaLimits().min_free_bytes:
            raise ConflictError(
                "Queda poco espacio libre en el equipo; no se puede guardar la canción.",
                code="sin_espacio",
            )

    def _add(self, source: BinaryIO, filename: str | None) -> Song:
        token = os.urandom(8).hex()
        raw = self._root / f"subida-{token}.part"
        clean: Path | None = None
        try:
            fmt = self._receive(source, raw)
            clean = self._root / f"limpia-{token}.{fmt}"
            try:
                info = self._processor.normalize(raw, fmt, clean)
            except MediaError as exc:
                raise ValidationAppError(exc.message, code="cancion_invalida") from exc
            song_id = _sha256(clean)
            with self._lock:
                existing = self._load(song_id)
                if existing is not None:
                    return existing
                final = self._root / f"{song_id}.{fmt}"
                os.replace(clean, final)
                clean = None
                meta = {
                    "nombre": _display_name(filename),
                    "formato": fmt,
                    "duracion_s": round(info.duration_s, 3),
                    "bytes": final.stat().st_size,
                    "subida_en": self._clock.now().isoformat(),
                }
                tmp = self._root / f"{song_id}.json.tmp"
                tmp.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
                os.replace(tmp, self._root / f"{song_id}.json")
            song = self._load(song_id)
            if song is None:  # pragma: no cover - acaba de escribirse
                raise ConflictError("No se pudo guardar la canción. Inténtelo de nuevo.")
            return song
        finally:
            raw.unlink(missing_ok=True)
            if clean is not None:
                clean.unlink(missing_ok=True)

    def _receive(self, source: BinaryIO, dest: Path) -> AudioFormat:
        limit = self.max_bytes
        total = 0
        head = b""
        with dest.open("xb") as out:
            while chunk := source.read(_CHUNK):
                if len(head) < _HEAD:
                    head += chunk[: _HEAD - len(head)]
                total += len(chunk)
                if total > limit:
                    raise ValidationAppError(
                        f"La canción pesa más de {limit // (1024 * 1024)} MB.",
                        code="cancion_grande",
                    )
                out.write(chunk)
        if total == 0:
            raise ValidationAppError("El archivo está vacío.", code="cancion_invalida")
        fmt = detect_audio_format(head)
        if fmt is None:
            raise ValidationAppError(
                "Solo se aceptan canciones en MP3 o M4A.", code="formato_no_permitido"
            )
        return fmt

    # ------------------------------------------------------------------ quitar
    def delete(self, song_id: str) -> None:
        song = self.require(song_id)
        with self._lock:
            try:
                song.path.unlink(missing_ok=True)
            except OSError as exc:  # Windows: FFmpeg o el reproductor la tienen abierta
                raise ConflictError(
                    "La canción se está usando en este momento. Inténtelo de nuevo en un momento.",
                    code="cancion_en_uso",
                ) from exc
            with contextlib.suppress(OSError):
                (self._root / f"{song.id}.json").unlink(missing_ok=True)

    def sweep_partials(self) -> None:
        """Borra subidas a medias que hayan quedado de un cierre inesperado."""
        if not self._root.is_dir():
            return
        for pattern in ("subida-*.part", "limpia-*", "*.json.tmp"):
            for leftover in self._root.glob(pattern):
                with contextlib.suppress(OSError):
                    if not leftover.is_symlink():
                        leftover.unlink()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()
