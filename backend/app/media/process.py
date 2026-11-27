"""Ejecución segura de subprocesos (FFmpeg/FFprobe).

Sin shell, argumentos en lista, ``stdin`` cerrado, prioridad baja, ``CREATE_NO_WINDOW``,
entorno mínimo, Job Object de 2 GB con un solo proceso y matado al cerrar, y timeout que
termina el Job entero (F4-04, F4-06, P-02). Los ejecutables se verifican con su SHA-256
registrado antes de cada uso (``MediaTools.executable``, P-02).
"""

from __future__ import annotations

import contextlib
import os
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

from app.media.errors import MediaToolError
from app.media.limits import FFMPEG_MEMORY_LIMIT
from app.media.sandbox import ProcessResult, run_in_job
from app.media.toolpin import load_pins, sha256_file, verify_executable

_WIN = sys.platform == "win32"
_NO_WINDOW = 0x08000000

__all__ = ["MediaTools", "ProcessResult", "ProcessRunner", "run_process", "sha256_file"]


class ProcessRunner(Protocol):
    """Puerto para ejecutar subprocesos (permite simularlos en pruebas)."""

    def __call__(self, args: Sequence[str], *, timeout: float) -> ProcessResult: ...


def _kill_tree(proc: subprocess.Popen[bytes]) -> None:
    """Mata el proceso y todos sus descendientes."""
    if _WIN:
        root = os.environ.get("SYSTEMROOT", r"C:\Windows")
        taskkill = Path(root) / "System32" / "taskkill.exe"
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            subprocess.run(  # noqa: S603 - ruta fija del sistema, sin shell
                [str(taskkill), "/F", "/T", "/PID", str(proc.pid)],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=15,
                check=False,
                creationflags=_NO_WINDOW,
            )
    # En otros sistemas (solo desarrollo) basta con matar al proceso directo.
    with contextlib.suppress(OSError):
        proc.kill()


def run_process(
    args: Sequence[str], *, timeout: float, memory_limit_bytes: int = FFMPEG_MEMORY_LIMIT
) -> ProcessResult:
    """Ejecuta ``args`` (lista, ``shell=False``) dentro de un Job Object con límite de memoria
    (2 GB por defecto) y timeout; al vencer se termina el Job entero (sin huérfanos)."""
    return run_in_job(args, timeout=timeout, memory_limit_bytes=memory_limit_bytes)


def _search_dirs(directory: Path | None) -> list[Path]:
    """Carpetas absolutas donde buscar, sin el directorio actual ni rutas relativas."""
    cwd = Path.cwd().resolve()
    candidates: list[Path] = [directory] if directory is not None else []
    candidates += [Path(p) for p in os.environ.get("PATH", "").split(os.pathsep) if p]
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidates.append(Path(local) / "Microsoft" / "WinGet" / "Links")
    result: list[Path] = []
    for cand in candidates:
        if not cand.is_absolute():
            continue
        try:
            resolved = cand.resolve()
        except OSError:
            continue
        if resolved != cwd and resolved not in result:
            result.append(resolved)
    return result


def _find_executable(name: str, directory: Path | None) -> Path | None:
    """Busca ``name`` en carpetas absolutas. ``shutil.which`` no sirve: en Windows mira primero
    el directorio actual (un ``ffmpeg.exe`` plantado ahí se ejecutaría)."""
    suffixes = (".exe",) if _WIN else ("",)
    for folder in _search_dirs(directory):
        for suffix in suffixes:
            candidate = folder / f"{name}{suffix}"
            if candidate.is_file():
                return candidate
    return None


@dataclass(frozen=True)
class MediaTools:
    """Rutas absolutas de FFmpeg y FFprobe y su SHA-256 esperado (P-02).

    ``executable(nombre)`` verifica la huella antes de CADA ejecución (caché por tamaño, fecha
    e identificador del archivo). Sin huella no se ejecuta nada. ``verify_integrity=False`` solo
    existe para pruebas con ejecutables simulados; el código de producción usa ``locate``.
    """

    ffmpeg: Path
    ffprobe: Path
    ffmpeg_sha256: str | None = None
    ffprobe_sha256: str | None = None
    verify_integrity: bool = True

    def executable(self, name: Literal["ffmpeg", "ffprobe"]) -> Path:
        """Ruta real verificada de ``name``; lanza ``MediaIntegrityError`` si no coincide."""
        path, expected = (
            (self.ffmpeg, self.ffmpeg_sha256)
            if name == "ffmpeg"
            else (self.ffprobe, self.ffprobe_sha256)
        )
        if not self.verify_integrity:
            return path
        return verify_executable(name, path, expected)

    @classmethod
    def find(cls, *, extra_dir: Path | None = None) -> MediaTools:
        """Busca los ejecutables (``extra_dir``, ``PERCHAS_FFMPEG_DIR``, el PATH absoluto o la
        carpeta de enlaces de WinGet), NUNCA en el directorio actual. Sin huella: sirve para
        registrarla (``app.media.toolpin``), no para ejecutar."""
        env_dir = os.environ.get("PERCHAS_FFMPEG_DIR")
        directory = extra_dir or (Path(env_dir) if env_dir else None)
        found: dict[str, Path] = {}
        for name in ("ffmpeg", "ffprobe"):
            exe = _find_executable(name, directory)
            if exe is None:
                raise MediaToolError(
                    f"No se encontró {name}. Instala FFmpeg (WinGet) o define PERCHAS_FFMPEG_DIR."
                )
            found[name] = exe.resolve()
        return cls(ffmpeg=found["ffmpeg"], ffprobe=found["ffprobe"])

    @classmethod
    def locate(
        cls,
        *,
        extra_dir: Path | None = None,
        expected_sha256: dict[str, str] | None = None,
        pin_file: Path | None = None,
    ) -> MediaTools:
        """Herramientas verificadas.

        Sin ``expected_sha256`` usa las rutas y huellas del archivo de huellas de la
        instalación (``app.media.toolpin``); si no existe, lanza ``MediaIntegrityError``.
        Con ``expected_sha256`` (``{"ffmpeg": ..., "ffprobe": ...}``) busca con ``find`` y
        exige esas huellas. En los dos casos verifica ambos binarios antes de devolverlos.
        """
        if expected_sha256 is None:
            pins = load_pins(pin_file)
            tools = cls(
                ffmpeg=pins["ffmpeg"].path,
                ffprobe=pins["ffprobe"].path,
                ffmpeg_sha256=pins["ffmpeg"].sha256,
                ffprobe_sha256=pins["ffprobe"].sha256,
            )
        else:
            found = cls.find(extra_dir=extra_dir)
            tools = cls(
                ffmpeg=found.ffmpeg,
                ffprobe=found.ffprobe,
                ffmpeg_sha256=expected_sha256.get("ffmpeg"),
                ffprobe_sha256=expected_sha256.get("ffprobe"),
            )
        tools.executable("ffmpeg")
        tools.executable("ffprobe")
        return tools
