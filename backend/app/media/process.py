"""Ejecución segura de subprocesos (FFmpeg/FFprobe).

Sin shell, argumentos en lista, ``stdin`` cerrado, prioridad baja, timeout y matado
del árbol de procesos (F4-04, F4-06).
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import shutil
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from app.media.errors import MediaTimeoutError, MediaToolError

_WIN = sys.platform == "win32"
_BELOW_NORMAL = 0x00004000
_NO_WINDOW = 0x08000000
_MAX_CAPTURE = 4 * 1024 * 1024


@dataclass(frozen=True)
class ProcessResult:
    """Resultado de un subproceso."""

    returncode: int
    stdout: bytes
    stderr: bytes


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


def run_process(args: Sequence[str], *, timeout: float) -> ProcessResult:
    """Ejecuta ``args`` (lista, ``shell=False``) con timeout; mata el árbol al vencer."""
    kwargs: dict[str, Any] = {}
    if _WIN:
        kwargs["creationflags"] = _BELOW_NORMAL | _NO_WINDOW
    try:
        proc = subprocess.Popen(  # noqa: S603 - lista fija, sin shell, rutas absolutas
            list(args),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            shell=False,
            **kwargs,
        )
    except OSError as exc:
        raise MediaToolError("No se pudo iniciar la herramienta de video.") from exc
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        _kill_tree(proc)
        with contextlib.suppress(subprocess.SubprocessError):
            proc.communicate(timeout=10)
        raise MediaTimeoutError(
            f"El procesamiento superó el tiempo máximo ({timeout:.0f} s) y fue cancelado."
        ) from exc
    return ProcessResult(proc.returncode, out[:_MAX_CAPTURE], err[:_MAX_CAPTURE])


def sha256_file(path: Path, chunk: int = 1024 * 1024) -> str:
    """SHA-256 hexadecimal de un archivo (trazabilidad, F4-04)."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while block := fh.read(chunk):
            digest.update(block)
    return digest.hexdigest()


@dataclass(frozen=True)
class MediaTools:
    """Rutas absolutas de FFmpeg y FFprobe."""

    ffmpeg: Path
    ffprobe: Path

    @classmethod
    def locate(
        cls,
        *,
        extra_dir: Path | None = None,
        expected_sha256: dict[str, str] | None = None,
    ) -> MediaTools:
        """Localiza los ejecutables (``extra_dir``, ``PERCHAS_FFMPEG_DIR`` o PATH).

        Si ``expected_sha256`` trae ``{"ffmpeg": ..., "ffprobe": ...}`` se verifica el hash.
        """
        env_dir = os.environ.get("PERCHAS_FFMPEG_DIR")
        directory = extra_dir or (Path(env_dir) if env_dir else None)
        found: dict[str, Path] = {}
        for name in ("ffmpeg", "ffprobe"):
            exe = shutil.which(name, path=str(directory)) if directory else None
            exe = exe or shutil.which(name)
            if exe is None:
                raise MediaToolError(f"No se encontró {name}. Instala FFmpeg y ponlo en el PATH.")
            found[name] = Path(exe).resolve()
        for name, expected in (expected_sha256 or {}).items():
            if name in found and sha256_file(found[name]) != expected.lower():
                raise MediaToolError(f"El ejecutable {name} no coincide con el hash esperado.")
        return cls(ffmpeg=found["ffmpeg"], ffprobe=found["ffprobe"])
