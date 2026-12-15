"""Copias adaptadas persistentes (P-32, P-21): vista previa, aprobación y publicación.

El procesador multimedia (Fase 4) deja la copia adaptada en un directorio de trabajo y la Fase 6
solo guarda sus metadatos (``posts.extra.redes[red].adaptacion.sha256``). Esta pieza:

* registra cada copia adaptada en una carpeta propia (``<datos>/adaptadas``) con nombre
  ``<sha256>.<ext>`` y un archivo ``<sha256>.json`` (tipo, perfil, caducidad). El nombre sale del
  hash, nunca de datos de Drive: no hay rutas controladas por terceros (T-26);
* implementa ``AdaptedMediaPort`` de aprobaciones (``locate``) y ``PublishMediaPort`` de Composio
  (``resolve``): ambos ENCUENTRAN la copia por la huella que el planificador guardó en el post y,
  al publicar, vuelven a calcular el hash y exigen que coincida con esa huella (lo que el dueño
  vio y aprobó es EXACTAMENTE lo que se envía);
* borra por caducidad (TTL) con ``sweep``.
"""

from __future__ import annotations

import contextlib
import dataclasses
import hashlib
import json
import logging
import os
import re
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Final, Literal

from sqlalchemy.orm import Session, sessionmaker

from app.core.clock import Clock
from app.integrations.base import PermanentPublishError, PublishRequest
from app.integrations.composio.ports import PublishMedia
from app.media.results import AdaptationResult
from app.models.enums import Platform
from app.models.publishing import Post

logger = logging.getLogger(__name__)

#: Cuánto vive una copia adaptada (cubre la anticipación de aprobación y los reintentos).
DEFAULT_TTL: Final[timedelta] = timedelta(days=7)
_SHA = re.compile(r"^[0-9a-f]{64}$")
_EXT_BY_MIME: Final[dict[str, str]] = {"image/jpeg": "jpg", "video/mp4": "mp4"}
_REEL_PROFILES: Final[frozenset[str]] = frozenset({"instagram_reel"})
_CHUNK = 1024 * 1024


@dataclass(frozen=True)
class StoredCopy:
    path: Path
    sha256: str
    mime_type: str
    kind: Literal["image", "video"]
    profile: str | None
    expires_at: datetime


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


class AdaptedMediaStore:
    """Registro en disco de las copias adaptadas. Hilos seguros (un candado por proceso)."""

    def __init__(
        self,
        root: Path,
        clock: Clock,
        session_factory: sessionmaker[Session],
        *,
        ttl: timedelta = DEFAULT_TTL,
    ) -> None:
        self._root = root
        self._clock = clock
        self._factory = session_factory
        self._ttl = ttl
        self._lock = threading.Lock()
        root.mkdir(parents=True, exist_ok=True)

    @property
    def root(self) -> Path:
        return self._root

    # ------------------------------------------------------------------ registrar
    def register(self, result: AdaptationResult) -> AdaptationResult:
        """Mueve la copia a ``<sha256>.<ext>`` y la deja registrada. Devuelve el resultado nuevo.

        Si algo falla se devuelve el resultado original (la copia temporal sigue donde estaba).
        """
        if not result.ok or result.output_path is None or not result.sha256:
            return result
        if not _SHA.match(result.sha256) or result.mime_type not in _EXT_BY_MIME:
            return result
        ext = _EXT_BY_MIME[result.mime_type]
        kind: Literal["image", "video"] = "image" if result.mime_type == "image/jpeg" else "video"
        target = self._root / f"{result.sha256}.{ext}"
        try:
            with self._lock:
                source = result.output_path
                if source.resolve() != target.resolve():
                    os.replace(source, target)
                meta = {
                    "mime": result.mime_type,
                    "kind": kind,
                    "perfil": result.profile_key,
                    "expira": (self._clock.now() + self._ttl).isoformat(),
                }
                tmp = self._root / f"{result.sha256}.json.tmp"
                tmp.write_text(json.dumps(meta), encoding="utf-8")
                os.replace(tmp, self._root / f"{result.sha256}.json")
        except OSError:
            logger.warning("No se pudo registrar la copia adaptada")
            return result
        return dataclasses.replace(result, output_path=target)

    # ------------------------------------------------------------------ buscar
    def find(self, sha256: str) -> StoredCopy | None:
        """Copia vigente con esa huella (sin recalcular el hash), o ``None``."""
        if not _SHA.match(sha256):
            return None
        meta_path = self._root / f"{sha256}.json"
        try:
            meta: dict[str, Any] = json.loads(meta_path.read_text(encoding="utf-8"))
            mime = str(meta["mime"])
            expires = datetime.fromisoformat(str(meta["expira"]))
        except (OSError, ValueError, KeyError):
            return None
        ext = _EXT_BY_MIME.get(mime)
        if ext is None or self._clock.now() >= expires:
            return None
        path = self._root / f"{sha256}.{ext}"
        if not path.is_file() or path.is_symlink():
            return None
        kind: Literal["image", "video"] = "image" if mime == "image/jpeg" else "video"
        profile = meta.get("perfil")
        return StoredCopy(
            path, sha256, mime, kind, profile if isinstance(profile, str) else None, expires
        )

    def keep_alive(self, sha256: str) -> bool:
        """Renueva la caducidad de una copia vigente (la copia SIN música de un video al que se le
        puso música: así el dueño puede quitarla mientras la publicación siga pendiente)."""
        if self.find(sha256) is None:
            return False
        meta_path = self._root / f"{sha256}.json"
        try:
            with self._lock:
                meta: dict[str, Any] = json.loads(meta_path.read_text(encoding="utf-8"))
                meta["expira"] = (self._clock.now() + self._ttl).isoformat()
                tmp = self._root / f"{sha256}.json.tmp"
                tmp.write_text(json.dumps(meta), encoding="utf-8")
                os.replace(tmp, meta_path)
        except (OSError, ValueError):
            logger.warning("No se pudo renovar la caducidad de una copia adaptada")
            return False
        return True

    def discard(self, sha256: str) -> None:
        """Borra una copia que ya nadie usa. No lanza (si está abierta, caduca sola)."""
        if not _SHA.match(sha256):
            return
        with self._lock:
            for ext in (*_EXT_BY_MIME.values(), "json"):
                try:
                    (self._root / f"{sha256}.{ext}").unlink(missing_ok=True)
                except OSError:
                    logger.warning("No se pudo borrar una copia adaptada sin uso")
                    return

    def expected_sha(self, post_id: int, platform: Platform) -> str | None:
        """Huella de la copia de esa red guardada por el planificador en ``posts.extra``."""
        with self._factory() as session:
            post = session.get(Post, post_id)
            extra = post.extra if post is not None and isinstance(post.extra, dict) else {}
        redes = extra.get("redes")
        meta = redes.get(platform.value) if isinstance(redes, dict) else None
        adapt = meta.get("adaptacion") if isinstance(meta, dict) else None
        sha = adapt.get("sha256") if isinstance(adapt, dict) else None
        return sha if isinstance(sha, str) and _SHA.match(sha) else None

    # ------------------------------------------------------------------ AdaptedMediaPort
    def locate(self, post_id: int, platform: Platform) -> Path | None:
        """Ruta de la copia adaptada para la vista previa y el paquete asistido."""
        sha = self.expected_sha(post_id, platform)
        found = self.find(sha) if sha else None
        return found.path if found is not None else None

    # ------------------------------------------------------------------ PublishMediaPort
    def resolve(self, request: PublishRequest) -> PublishMedia:
        """Copia adaptada APROBADA, con el hash verificado contra la huella (P-21)."""
        sha = self.expected_sha(request.post_id, request.platform)
        if sha is None:
            raise PermanentPublishError("La publicación no tiene una copia adaptada registrada.")
        found = self.find(sha)
        if found is None:
            raise PermanentPublishError(
                "La copia adaptada caducó o no está en este equipo; hay que prepararla de nuevo."
            )
        if _sha256_file(found.path) != sha:
            raise PermanentPublishError(
                "El archivo adaptado no coincide con el que se aprobó; no se publica."
            )
        return PublishMedia(
            path=found.path,
            mime_type=found.mime_type,
            kind=found.kind,
            reel=found.kind == "video" and (found.profile in _REEL_PROFILES),
        )

    # ------------------------------------------------------------------ mantenimiento
    def sweep(self) -> int:
        """Borra las copias caducadas (y metadatos huérfanos). Devuelve cuántas quitó."""
        now = self._clock.now()
        removed = 0
        with self._lock:
            for meta_path in self._root.glob("*.json"):
                sha = meta_path.stem
                if not _SHA.match(sha):
                    continue
                try:
                    meta = json.loads(meta_path.read_text(encoding="utf-8"))
                    expired = now >= datetime.fromisoformat(str(meta["expira"]))
                except (OSError, ValueError, KeyError):
                    expired = True
                if not expired:
                    continue
                for ext in _EXT_BY_MIME.values():
                    with contextlib.suppress(OSError):
                        (self._root / f"{sha}.{ext}").unlink(missing_ok=True)
                with contextlib.suppress(OSError):
                    meta_path.unlink(missing_ok=True)
                removed += 1
        return removed
