"""Validación del destino del respaldo (F9-04, T-56).

El dueño puede elegir una carpeta local (un USB, otra unidad, una carpeta sincronizada), pero
nunca una ruta de sistema, una carpeta de datos internos de la app, un enlace simbólico o de
unión, un flujo alterno de NTFS ni un nombre de dispositivo. Las rutas de red (UNC) solo con
confirmación explícita. El NOMBRE del archivo lo genera siempre la app y jamás se sobrescribe.
"""

from __future__ import annotations

import os
import secrets
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path, PureWindowsPath
from typing import Final

from app.core.clock import to_local
from app.core.errors import ValidationAppError

MAX_PATH_CHARS: Final[int] = 400
_RESERVED_NAMES: Final[frozenset[str]] = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)
_POSIX_FORBIDDEN: Final[tuple[str, ...]] = (
    "/etc", "/usr", "/bin", "/sbin", "/lib", "/lib64", "/boot", "/dev", "/proc", "/sys",
    "/var", "/root", "/System", "/Library", "/private/etc",
)  # fmt: skip
_WINDOWS_ENV_FORBIDDEN: Final[tuple[str, ...]] = (
    "SystemRoot", "WINDIR", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "ProgramData",
)  # fmt: skip
NETWORK_MESSAGE: Final[str] = (
    "Las carpetas de red no se admiten como destino de respaldos (P-01). Use una carpeta de "
    "este equipo o una unidad USB y copie el archivo a la red a mano si lo necesita."
)
DRIVE_REMOVABLE: Final[int] = 2
DRIVE_REMOTE: Final[int] = 4
FILE_PREFIX: Final[str] = "perchas-respaldo"
FILE_SUFFIX: Final[str] = ".pcbk"


def drive_kind(path: str) -> int:
    """Tipo de unidad de Windows de ``path`` (2 extraíble, 4 de red); 0 si no se sabe."""
    if os.name != "nt":
        return 0
    import ctypes

    drive = os.path.splitdrive(path)[0]
    if not drive:
        return 0
    try:
        return int(ctypes.windll.kernel32.GetDriveTypeW(drive + "\\"))
    except (OSError, AttributeError):
        return 0


def _key(path: Path | str) -> str:
    return os.path.normcase(os.path.normpath(str(path)))


def _is_inside(path: Path, parent: Path) -> bool:
    child, base = _key(path), _key(parent)
    return child == base or child.startswith(base.rstrip("\\/") + os.sep)


def _forbidden_roots(extra: Iterable[Path]) -> list[Path]:
    roots: list[Path] = [Path(p) for p in _POSIX_FORBIDDEN]
    for name in _WINDOWS_ENV_FORBIDDEN:
        value = os.environ.get(name)
        if value:
            roots.append(Path(value))
    if os.name == "nt":
        drive = os.environ.get("SYSTEMDRIVE", "C:") + "\\"
        roots += [Path(drive) / "Windows", Path(drive) / "Recovery", Path(drive) / "$Recycle.Bin"]
    roots.extend(extra)
    return roots


def resolve_destination(
    raw: str | None,
    *,
    default_dir: Path,
    allow_network: bool = False,
    protected_dirs: Iterable[Path] = (),
) -> Path:
    """Devuelve la carpeta de destino ya validada y resuelta (sin crear nada fuera del default)."""
    if raw is None or not raw.strip():
        default_dir.mkdir(parents=True, exist_ok=True)
        return default_dir.resolve(strict=True)
    value = raw.strip()
    if len(value) > MAX_PATH_CHARS or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValidationAppError("La carpeta de destino no es válida.")
    win = PureWindowsPath(value)
    if ".." in win.parts or ".." in Path(value).parts:
        raise ValidationAppError("La carpeta de destino no puede contener «..».")
    if value.startswith(("\\\\?\\", "\\\\.\\", "//?/", "//./")):
        raise ValidationAppError("No se permiten rutas de dispositivo.")
    is_unc = value.startswith(("\\\\", "//"))
    if is_unc and not allow_network:
        raise ValidationAppError(NETWORK_MESSAGE)
    drive_len = len(win.drive)
    if ":" in value[drive_len:] and not (is_unc and ":" not in value[2:]):
        raise ValidationAppError("La carpeta de destino no puede contener «:» ni flujos alternos.")
    path = Path(value)
    if not path.is_absolute():
        raise ValidationAppError("La carpeta de destino debe ser una ruta absoluta.")
    parts = win.parts[1:] if win.anchor else win.parts
    for part in parts:
        stem = part.split(".")[0].strip().upper()
        if stem in _RESERVED_NAMES or part != part.rstrip(". "):
            raise ValidationAppError("La carpeta de destino contiene un nombre no permitido.")
    try:
        resolved = path.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise ValidationAppError("La carpeta de destino no existe o no se puede abrir.") from exc
    if not resolved.is_dir():
        raise ValidationAppError("El destino debe ser una carpeta.")
    if not allow_network and (
        str(resolved).startswith("\\\\") or drive_kind(str(resolved)) == DRIVE_REMOTE
    ):
        raise ValidationAppError(NETWORK_MESSAGE)
    for candidate in (path, *path.parents):
        if candidate.is_symlink() or os.path.isjunction(candidate):
            raise ValidationAppError("No se permiten enlaces simbólicos ni uniones en el destino.")
    if resolved == Path(resolved.anchor):
        raise ValidationAppError("Elija una carpeta, no la raíz de una unidad.")
    for root in _forbidden_roots(protected_dirs):
        if _is_inside(resolved, root):
            raise ValidationAppError("Esa carpeta es del sistema o de la app; elija otra.")
    return resolved


def new_backup_path(directory: Path, moment: datetime) -> Path:
    """Nombre generado por la app: fecha local + sufijo aleatorio (no se adivina ni se pisa)."""
    stamp = to_local(moment).strftime("%Y%m%d-%H%M%S")
    return directory / f"{FILE_PREFIX}-{stamp}-{secrets.token_hex(3)}{FILE_SUFFIX}"
