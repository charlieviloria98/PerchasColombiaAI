"""Directorio de trabajo confinado, nombres UUID y limpieza de temporales (F4-01, F4-02)."""

from __future__ import annotations

import re
import shutil
import unicodedata
import uuid
from datetime import timedelta
from pathlib import Path
from types import TracebackType

from app.core.clock import Clock, SystemClock
from app.media.errors import MediaRejectedError, PathConfinementError
from app.media.limits import ALLOWED_EXTENSIONS, MediaLimits

_UUID_NAME = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}"
    r"(\.(?:jpg|png|webp|mp4|mov))?$"
)
_BIDI_AND_CONTROL = re.compile(
    "[\u0000-\u001f\u007f-\u009f\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]"
)


def sanitize_display_name(name: str, *, max_length: int = 255) -> str:
    """Normaliza un nombre original SOLO para mostrarlo (NFC, sin control/bidi, <= 255).

    Nunca se usa para construir rutas (T-26).
    """
    cleaned = _BIDI_AND_CONTROL.sub("", unicodedata.normalize("NFC", name))
    return cleaned[:max_length]


class WorkDir:
    """Directorio de trabajo: todas las copias nacen aquí con nombre UUID.

    Uso: ``with WorkDir.session(base) as wd:`` crea un subdirectorio único bajo ``base``
    y lo borra al salir (también si hubo excepción).
    """

    def __init__(self, root: Path, *, owned: bool = False) -> None:
        root.mkdir(parents=True, exist_ok=True)
        self._root = root.resolve()
        self._owned = owned

    @classmethod
    def session(cls, base: Path) -> WorkDir:
        """Crea ``base/<uuid4>/`` y devuelve un WorkDir que se limpia al cerrar."""
        base.mkdir(parents=True, exist_ok=True)
        return cls(base.resolve() / str(uuid.uuid4()), owned=True)

    @property
    def root(self) -> Path:
        return self._root

    def __enter__(self) -> WorkDir:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.cleanup()

    def resolve_inside(self, path: Path | str) -> Path:
        """Resuelve ``path`` y exige que quede dentro del directorio de trabajo."""
        try:
            resolved = Path(path).resolve()
        except (OSError, ValueError) as exc:
            raise PathConfinementError() from exc
        if not resolved.is_relative_to(self._root):
            raise PathConfinementError()
        return resolved

    def new_path(self, ext: str) -> Path:
        """Ruta nueva ``<root>/<uuid4>.<ext>``; ``ext`` debe estar en la lista blanca."""
        ext = ext.lower().lstrip(".")
        if ext not in ALLOWED_EXTENSIONS:
            raise MediaRejectedError("Extensión de salida no permitida.")
        return self.resolve_inside(self._root / f"{uuid.uuid4()}.{ext}")

    def discard(self, path: Path) -> None:
        """Borra un archivo de trabajo (debe estar dentro del directorio)."""
        self.resolve_inside(path).unlink(missing_ok=True)

    def usage_bytes(self) -> int:
        """Bytes ocupados por el directorio de trabajo."""
        return sum(p.stat().st_size for p in self._root.rglob("*") if p.is_file())

    def check_capacity(self, limits: MediaLimits) -> None:
        """Comprueba cuota y espacio libre antes de producir una copia (F4-02)."""
        if self.usage_bytes() >= limits.workdir_quota_bytes:
            raise MediaRejectedError("Se alcanzó la cuota de archivos temporales; se aplaza.")
        if shutil.disk_usage(self._root).free < limits.min_free_bytes:
            raise MediaRejectedError("Queda poco espacio libre en disco; se aplaza.")

    def cleanup(self) -> None:
        """Elimina las copias. Si el directorio es propio, lo borra completo."""
        if self._owned:
            shutil.rmtree(self._root, ignore_errors=True)
            return
        for child in self._root.iterdir():
            if _UUID_NAME.match(child.name) and not child.is_symlink():
                if child.is_dir():
                    shutil.rmtree(child, ignore_errors=True)
                else:
                    child.unlink(missing_ok=True)


def sweep_orphans(
    base: Path,
    *,
    max_age: timedelta = timedelta(hours=24),
    clock: Clock | None = None,
) -> list[Path]:
    """Borra temporales huérfanos (nombre UUID) de más de ``max_age`` bajo ``base``.

    Solo toca entradas directas con nombre UUID; ignora enlaces y cualquier otra cosa.
    """
    if not base.is_dir():
        return []
    now = (clock or SystemClock()).now().timestamp()
    removed: list[Path] = []
    for child in base.iterdir():
        if not _UUID_NAME.match(child.name) or child.is_symlink() or child.is_junction():
            continue
        try:
            age = now - child.stat().st_mtime
            if age < max_age.total_seconds():
                continue
            if child.is_dir():
                shutil.rmtree(child, ignore_errors=True)
            else:
                child.unlink(missing_ok=True)
            removed.append(child)
        except OSError:
            continue
    return removed
