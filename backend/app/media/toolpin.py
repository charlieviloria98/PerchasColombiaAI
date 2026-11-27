"""Huella SHA-256 fijada de ``ffmpeg.exe`` y ``ffprobe.exe`` (P-02, F4-04).

La instalación registra la huella del binario instalado en
``<carpeta de datos>\\config\\ffmpeg-sha256.json`` (carpeta de datos = ``PERCHAS_DATA_DIR`` o
``%LOCALAPPDATA%\\PerchasColombiaAI``, protegida con ACL por ``install.ps1``)::

    cd backend
    .venv\\Scripts\\python.exe -m app.media.toolpin --registrar      # tras instalar/actualizar
    .venv\\Scripts\\python.exe -m app.media.toolpin --comprobar      # solo informa

El backend usa SOLO las rutas registradas (no vuelve a buscar en el PATH), comprueba la
huella al localizar las herramientas y, antes de CADA ejecución, compara tamaño, fecha de
modificación e identificador del archivo con los de la última verificación completa; si algo
cambió vuelve a calcular el SHA-256. Si no coincide (o no hay huella registrada) no se
ejecuta: se registra en el log (``app.media.integrity``), se avisa a los oyentes registrados
(``add_integrity_listener``) y el archivo queda "no adaptable" con el motivo.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import re
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

from app.core.config import default_data_dir
from app.media.errors import MediaToolError

logger = logging.getLogger("app.media.integrity")

PIN_FILE_NAME: Final[str] = "ffmpeg-sha256.json"
PIN_VERSION: Final[int] = 1
TOOL_NAMES: Final[tuple[str, str]] = ("ffmpeg", "ffprobe")
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
_MAX_PIN_BYTES = 16 * 1024


class MediaIntegrityError(MediaToolError):
    """La huella de FFmpeg/FFprobe no coincide (o no está registrada): no se ejecuta."""

    code = "herramienta_no_verificada"
    message = (
        "La herramienta de video no superó la verificación de integridad y no se ejecutó. "
        "Vuelve a registrar FFmpeg (python -m app.media.toolpin --registrar)."
    )


@dataclass(frozen=True)
class ToolPin:
    """Ruta absoluta del binario y su SHA-256 esperado."""

    path: Path
    sha256: str


@dataclass(frozen=True)
class IntegrityEvent:
    """Aviso de verificación fallida (para notificaciones del panel)."""

    tool: str
    path: str
    reason: str


def sha256_file(path: Path, chunk: int = 1024 * 1024) -> str:
    """SHA-256 hexadecimal de un archivo."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while block := fh.read(chunk):
            digest.update(block)
    return digest.hexdigest()


# ------------------------------------------------------------------ oyentes
_listeners: list[Callable[[IntegrityEvent], None]] = []
_listeners_lock = threading.Lock()


def add_integrity_listener(listener: Callable[[IntegrityEvent], None]) -> Callable[[], None]:
    """Registra un oyente (p. ej. notificaciones); devuelve la función para quitarlo."""
    with _listeners_lock:
        _listeners.append(listener)

    def remove() -> None:
        with _listeners_lock:
            if listener in _listeners:
                _listeners.remove(listener)

    return remove


def report_integrity_failure(tool: str, path: Path | str, reason: str) -> MediaIntegrityError:
    """Registra y notifica el fallo; devuelve el error para lanzarlo."""
    event = IntegrityEvent(tool=tool, path=str(path), reason=reason)
    logger.error("integridad_ffmpeg herramienta=%s ruta=%s motivo=%s", tool, path, reason)
    with _listeners_lock:
        listeners = list(_listeners)
    for listener in listeners:
        try:
            listener(event)
        except Exception:  # un oyente roto no debe impedir el bloqueo
            logger.exception("Falló un oyente de integridad de FFmpeg")
    return MediaIntegrityError()


# ------------------------------------------------------------- verificación
_Signature = tuple[int, int, int, int]
_verified: dict[Path, tuple[_Signature, str]] = {}
_verified_lock = threading.Lock()


def _signature(path: Path) -> _Signature:
    st = path.stat()
    return (st.st_size, st.st_mtime_ns, st.st_ino, st.st_dev)


def verify_executable(tool: str, path: Path, expected: str | None) -> Path:
    """Devuelve la ruta real verificada de ``tool`` o lanza ``MediaIntegrityError``."""
    if not expected or not _SHA_RE.match(expected.lower()):
        raise report_integrity_failure(tool, path, "sin huella SHA-256 registrada")
    try:
        real = path.resolve(strict=True)
        signature = _signature(real)
    except OSError as exc:
        raise report_integrity_failure(tool, path, "el ejecutable no existe") from exc
    expected = expected.lower()
    with _verified_lock:
        cached = _verified.get(real)
    if cached == (signature, expected):
        return real
    try:
        actual = sha256_file(real)
        unchanged = _signature(real) == signature
    except OSError as exc:
        raise report_integrity_failure(tool, real, "no se pudo leer el ejecutable") from exc
    if actual != expected or not unchanged:
        with _verified_lock:
            _verified.pop(real, None)
        raise report_integrity_failure(tool, real, "el SHA-256 no coincide con el registrado")
    with _verified_lock:
        _verified[real] = (signature, expected)
    return real


def forget_verifications() -> None:
    """Olvida la caché de verificaciones (obliga a recalcular el SHA-256)."""
    with _verified_lock:
        _verified.clear()


# --------------------------------------------------------------- archivo
def data_dir() -> Path:
    env = os.environ.get("PERCHAS_DATA_DIR")
    return Path(env) if env else default_data_dir()


def default_pin_file() -> Path:
    return data_dir() / "config" / PIN_FILE_NAME


def load_pins(path: Path | None = None) -> dict[str, ToolPin]:
    """Lee y valida el archivo de huellas; si falta o es inválido lanza ``MediaIntegrityError``."""
    pin_file = path or default_pin_file()
    try:
        raw = pin_file.read_bytes()[: _MAX_PIN_BYTES + 1]
    except OSError as exc:
        raise report_integrity_failure(
            "ffmpeg", pin_file, "no existe el archivo de huellas"
        ) from exc
    try:
        data = json.loads(raw.decode("utf-8")) if len(raw) <= _MAX_PIN_BYTES else None
    except (UnicodeDecodeError, ValueError) as exc:
        raise report_integrity_failure("ffmpeg", pin_file, "archivo de huellas ilegible") from exc
    tools = data.get("herramientas") if isinstance(data, dict) else None
    if (
        not isinstance(data, dict)
        or data.get("version") != PIN_VERSION
        or not isinstance(tools, dict)
    ):
        raise report_integrity_failure("ffmpeg", pin_file, "archivo de huellas no válido")
    pins: dict[str, ToolPin] = {}
    for name in TOOL_NAMES:
        entry = tools.get(name)
        if not isinstance(entry, dict):
            raise report_integrity_failure(name, pin_file, "falta la huella")
        route, digest = entry.get("ruta"), entry.get("sha256")
        if (
            not isinstance(route, str)
            or not isinstance(digest, str)
            or not _SHA_RE.match(digest.lower())
            or not Path(route).is_absolute()
        ):
            raise report_integrity_failure(name, pin_file, "huella o ruta no válidas")
        pins[name] = ToolPin(Path(route), digest.lower())
    return pins


def write_pins(paths: dict[str, Path], path: Path | None = None) -> dict[str, ToolPin]:
    """Calcula el SHA-256 de cada binario (ruta real) y escribe el archivo de huellas."""
    pin_file = path or default_pin_file()
    pins = {}
    for name in TOOL_NAMES:
        real = paths[name].resolve(strict=True)
        pins[name] = ToolPin(real, sha256_file(real))
    payload = {
        "version": PIN_VERSION,
        "registrado": datetime.now(UTC).isoformat(timespec="seconds"),
        "herramientas": {
            name: {"ruta": str(pin.path), "sha256": pin.sha256} for name, pin in pins.items()
        },
    }
    pin_file.parent.mkdir(parents=True, exist_ok=True)
    tmp = pin_file.with_name(pin_file.name + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, pin_file)
    forget_verifications()
    return pins


# ------------------------------------------------------------------- CLI
def main(argv: list[str] | None = None) -> int:
    from app.media.process import MediaTools

    parser = argparse.ArgumentParser(
        prog="python -m app.media.toolpin",
        description="Registra o comprueba la huella SHA-256 de ffmpeg.exe y ffprobe.exe.",
    )
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--registrar", action="store_true", help="calcula y guarda la huella")
    action.add_argument("--comprobar", action="store_true", help="solo comprueba (sin cambios)")
    parser.add_argument("--archivo", type=Path, default=None, help="archivo de huellas")
    parser.add_argument("--dir-ffmpeg", type=Path, default=None, help="carpeta de ffmpeg.exe")
    args = parser.parse_args(argv)
    pin_file: Path = args.archivo or default_pin_file()
    try:
        if args.registrar:
            found = MediaTools.find(extra_dir=args.dir_ffmpeg)
            pins = write_pins({"ffmpeg": found.ffmpeg, "ffprobe": found.ffprobe}, pin_file)
            print(f"Huellas registradas en {pin_file}")
        else:
            pins = load_pins(pin_file)
            for name, pin in pins.items():
                verify_executable(name, pin.path, pin.sha256)
            print(f"Huellas correctas ({pin_file})")
    except (MediaToolError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    for name, pin in pins.items():
        print(f"  {name}: {pin.path}  sha256={pin.sha256}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
