"""Cliente del trabajador aislado de imágenes (P-01).

El backend NUNCA decodifica imágenes no confiables: copia el archivo a una carpeta de llamada
(``<directorio de trabajo>/<uuid4>/``), escribe la petición, lanza ``image_worker.py`` con el
intérprete base de Python dentro de un Job Object (1 GB, 1 proceso, tiempo máximo) y valida la
respuesta JSON antes de usarla. Si el trabajador muere (memoria, tiempo, fallo) el archivo se
trata como "no adaptable"; el backend sigue en pie.

Por qué el intérprete BASE y no ``sys.executable``: en un venv de Windows ``python.exe`` es un
lanzador que crea un segundo proceso con el intérprete real, y el Job solo admite 1 proceso.
Por qué un script y no ``-m app.media...``: con ``-I`` el directorio actual no está en
``sys.path`` (no se puede importar ``app``) y así el trabajador no carga nada del backend.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from app.media import image_worker as proto
from app.media.errors import (
    MediaError,
    MediaRejectedError,
    MediaToolError,
    NotAdaptableError,
)
from app.media.limits import MediaLimits
from app.media.sandbox import ProcessResult, minimal_env, run_in_job

WORKER_PATH: Final[Path] = Path(proto.__file__).resolve()
_FORMATS: Final[frozenset[str]] = frozenset({"jpeg", "png", "webp"})
_MODES: Final[frozenset[str]] = frozenset(
    {"1", "L", "LA", "La", "P", "PA", "RGB", "RGBA", "RGBa", "RGBX", "CMYK", "YCbCr", "LAB",
     "HSV", "I", "I;16", "I;16B", "I;16L", "I;16N", "F"}
)  # fmt: skip
_INFO_KEYS: Final[frozenset[str]] = frozenset(
    {"format", "width", "height", "mode", "has_icc", "has_alpha", "has_exif", "orientation"}
)


def base_python() -> Path:
    """Intérprete real (no el lanzador del venv)."""
    return Path(getattr(sys, "_base_executable", None) or sys.executable).resolve()


def pillow_site_dir() -> Path:
    """Carpeta ``site-packages`` de la que se importa Pillow en el backend."""
    import PIL

    return Path(PIL.__file__).resolve().parent.parent


@dataclass(frozen=True)
class ImageFacts:
    """Datos que devuelve la inspección aislada (ya validados)."""

    format: str
    width: int
    height: int
    mode: str
    has_icc: bool
    has_alpha: bool
    has_exif: bool
    orientation: int

    @property
    def oriented_size(self) -> tuple[int, int]:
        """Tamaño tras aplicar la orientación EXIF (5 a 8 giran 90 grados)."""
        if self.orientation in (5, 6, 7, 8):
            return self.height, self.width
        return self.width, self.height


@dataclass(frozen=True)
class AdaptOutcome:
    """Intento y calidad elegidos por el trabajador, y operaciones de color aplicadas."""

    attempt: int
    quality: int
    ops: tuple[str, ...]


def _bad() -> MediaToolError:
    return MediaToolError("El procesador de imágenes devolvió una respuesta no válida.")


def _strict_int(value: object, low: int, high: int) -> int:
    if type(value) is not int or not low <= value <= high:
        raise _bad()
    return value


def _strict_bool(value: object) -> bool:
    if type(value) is not bool:
        raise _bad()
    return value


def parse_response(raw: bytes) -> dict[str, Any]:
    """Valida la envoltura de la respuesta (tamaño, JSON, versión, ``ok``, código)."""
    if len(raw) > proto.MAX_RESPONSE_BYTES:
        raise _bad()
    try:
        data = json.loads(raw.decode("ascii"))
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise _bad() from exc
    if not isinstance(data, dict) or type(data.get("v")) is not int:
        raise _bad()
    if data["v"] != proto.PROTOCOL_VERSION:
        raise _bad()
    ok = _strict_bool(data.get("ok"))
    if not ok:
        allowed = {"v", "ok", "code", "width", "height"}
        if set(data) - allowed or data.get("code") not in proto.ERROR_CODES:
            raise _bad()
        for key in ("width", "height"):
            if key in data:
                _strict_int(data[key], 1, 10**7)
    return data


def parse_info(data: dict[str, Any]) -> ImageFacts:
    if set(data) != {"v", "ok", "info"}:
        raise _bad()
    info = data["info"]
    if not isinstance(info, dict) or set(info) != _INFO_KEYS:
        raise _bad()
    if info["format"] not in _FORMATS or info["mode"] not in _MODES:
        raise _bad()
    return ImageFacts(
        format=str(info["format"]),
        width=_strict_int(info["width"], 1, proto.SIDE_CAP * 10),
        height=_strict_int(info["height"], 1, proto.SIDE_CAP * 10),
        mode=str(info["mode"]),
        has_icc=_strict_bool(info["has_icc"]),
        has_alpha=_strict_bool(info["has_alpha"]),
        has_exif=_strict_bool(info["has_exif"]),
        orientation=_strict_int(info["orientation"], 1, 8),
    )


def parse_adapt(data: dict[str, Any], attempts: int, qualities: list[int]) -> AdaptOutcome:
    if set(data) != {"v", "ok", "attempt", "quality", "ops"}:
        raise _bad()
    ops = data["ops"]
    if (
        not isinstance(ops, list)
        or len(ops) > len(proto.WORKER_OPS)
        or any(op not in proto.WORKER_OPS for op in ops)
    ):
        raise _bad()
    quality = _strict_int(data["quality"], 1, 95)
    if quality not in qualities:
        raise _bad()
    return AdaptOutcome(
        attempt=_strict_int(data["attempt"], 0, attempts - 1),
        quality=quality,
        ops=tuple(str(op) for op in ops),
    )


class ImageSandbox:
    """Lanza el trabajador aislado y traduce sus respuestas a errores del dominio."""

    def __init__(self, limits: MediaLimits, *, workdir_root: Path | None = None) -> None:
        self.limits = limits
        self._root = workdir_root

    # ------------------------------------------------------------------ API
    def inspect(self, source: Path) -> ImageFacts:
        request = {
            "v": proto.PROTOCOL_VERSION,
            "op": "inspeccionar",
            "max_pixels": self.limits.max_pixels,
            "min_side": self.limits.min_side_px,
        }
        with self._call_dir() as folder:
            data = self._call(source, folder, request)
            return parse_info(data)

    def adapt(
        self,
        source: Path,
        destination: Path,
        *,
        src_size: tuple[int, int],
        attempts: list[dict[str, int]],
        qualities: list[int],
        max_bytes: int,
        pad: str,
        background: tuple[int, int, int],
    ) -> AdaptOutcome:
        """Produce ``destination`` (JPEG sRGB sin metadatos) con el primer intento que cabe."""
        request = {
            "v": proto.PROTOCOL_VERSION,
            "op": "adaptar",
            "max_pixels": self.limits.max_pixels,
            "src_w": src_size[0],
            "src_h": src_size[1],
            "max_bytes": max_bytes,
            "pad": pad,
            "background": list(background),
            "qualities": qualities,
            "attempts": attempts,
        }
        with self._call_dir() as folder:
            data = self._call(source, folder, request)
            outcome = parse_adapt(data, len(attempts), qualities)
            produced = folder / proto.OUTPUT_NAME
            if produced.is_symlink() or not produced.is_file():
                raise _bad()
            produced.replace(destination)
        return outcome

    # ------------------------------------------------------------ internals
    @contextmanager
    def _call_dir(self) -> Iterator[Path]:
        if self._root is not None:
            folder = self._root / str(uuid.uuid4())  # nombre UUID: lo limpia WorkDir/sweep
            folder.mkdir()
            try:
                yield folder
            finally:
                shutil.rmtree(folder, ignore_errors=True)
            return
        with tempfile.TemporaryDirectory(prefix="perchas-img-") as tmp:
            yield Path(tmp)

    def _call(self, source: Path, folder: Path, request: dict[str, Any]) -> dict[str, Any]:
        try:
            shutil.copyfile(source, folder / proto.INPUT_NAME)  # ruta ya validada (sin enlaces)
            (folder / proto.REQUEST_NAME).write_text(json.dumps(request), encoding="utf-8")
        except OSError as exc:
            raise MediaRejectedError("No se pudo leer el archivo.") from exc
        args = [
            str(base_python()),
            "-I",
            "-S",
            "-B",
            str(WORKER_PATH),
            str(pillow_site_dir()),
            str(folder),
        ]
        result = run_in_job(
            args,
            timeout=self.limits.image_timeout_s,
            memory_limit_bytes=self.limits.image_memory_bytes,
            env=minimal_env({"TEMP": str(folder), "TMP": str(folder)}),
            cwd=folder,
        )
        return self._interpret(folder, result)

    def _interpret(self, folder: Path, result: ProcessResult) -> dict[str, Any]:
        response = folder / proto.RESPONSE_NAME
        raw: bytes | None = None
        try:
            if response.is_file() and not response.is_symlink():
                with response.open("rb") as fh:  # lectura acotada: nunca más de 16 KB + 1
                    raw = fh.read(proto.MAX_RESPONSE_BYTES + 1)
        except OSError:
            raw = None
        if raw is None:
            # Murió sin responder (fallo de memoria fuera de Python, cierre forzado, etc.).
            raise NotAdaptableError(
                "El procesador aislado de imágenes se detuvo sin terminar (posible imagen "
                "maliciosa o falta de memoria); se omite esta red.",
                code="imagen_no_procesable",
            )
        data = parse_response(raw)
        if data["ok"] is not True:
            raise self._rejection(data)
        if result.returncode != 0:
            raise _bad()
        return data

    def _memory_error(self) -> MediaError:
        return NotAdaptableError(
            "Procesar la imagen exigía más memoria de la permitida "
            f"({self.limits.image_memory_bytes // 2**20} MB) y se canceló.",
            code="memoria_excedida",
        )

    def _rejection(self, data: dict[str, Any]) -> MediaError:
        code = data["code"]
        lim = self.limits
        if code == "demasiados_pixeles":
            pixels = int(data.get("width", 0)) * int(data.get("height", 0))
            return MediaRejectedError(
                f"La imagen tiene {pixels / 1e6:.0f} megapíxeles; "
                f"el máximo es {lim.max_pixels / 1e6:.0f}.",
                code="demasiados_pixeles",
            )
        if code == "bomba_descompresion":
            return MediaRejectedError(
                "La imagen declara un tamaño desproporcionado (posible bomba de "
                "descompresión) y se rechazó.",
                code="bomba_descompresion",
            )
        if code == "imagen_danada":
            return MediaRejectedError(
                "La imagen está dañada, incompleta o no es un formato permitido.",
                code="imagen_danada",
            )
        if code == "demasiado_pequena":
            return MediaRejectedError("La imagen es demasiado pequeña.")
        if code == "animada":
            return MediaRejectedError("No se aceptan imágenes animadas.", code="animada")
        if code == "imagen_cambio":
            return MediaRejectedError(
                "La imagen cambió mientras se procesaba.", code="original_cambio"
            )
        if code == "no_comprimible":
            return NotAdaptableError("No cabe en el tamaño permitido.", code="no_comprimible")
        if code == "memoria_agotada":
            return self._memory_error()
        return _bad()


__all__ = [
    "WORKER_PATH",
    "AdaptOutcome",
    "ImageFacts",
    "ImageSandbox",
    "base_python",
    "parse_response",
]
