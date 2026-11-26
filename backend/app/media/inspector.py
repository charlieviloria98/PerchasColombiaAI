"""Inspector: valida un archivo por su CONTENIDO (no por la extensión).

Detecta tipo por firma de bytes, comprueba límites (tamaño, píxeles, duración, fps,
códecs) y rechaza lo no permitido con un motivo comprensible en español.
"""

from __future__ import annotations

import json
import math
import warnings
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

from PIL import Image, ImageFile, UnidentifiedImageError

from app.media.errors import MediaRejectedError, MediaToolError
from app.media.limits import (
    ALLOWED_AUDIO_CODECS,
    ALLOWED_VIDEO_CODECS,
    CODEC_WHITELIST,
    FORMAT_WHITELIST,
    MAX_STREAMS,
    PILLOW_FORMATS,
    PROBE_ANALYZE_US,
    PROBE_SIZE,
    MediaLimits,
)
from app.media.process import MediaTools, ProcessRunner, run_process
from app.media.profiles import MediaKind

_HEAD_BYTES = 64
_EXTENSION_ALIASES: dict[str, frozenset[str]] = {
    "jpeg": frozenset({"jpg", "jpeg", "jpe"}),
    "png": frozenset({"png"}),
    "webp": frozenset({"webp"}),
    "mp4": frozenset({"mp4", "m4v"}),
    "mov": frozenset({"mov", "qt"}),
}
_SAVE_EXT = {"jpeg": "jpg", "png": "png", "webp": "webp", "mp4": "mp4", "mov": "mov"}
_KNOWN_FORBIDDEN: tuple[tuple[bytes, str], ...] = (
    (b"GIF8", "GIF"),
    (b"MZ", "ejecutable de Windows"),
    (b"%PDF", "PDF"),
    (b"%!PS", "PostScript/EPS"),
    (b"II*\x00", "TIFF"),
    (b"MM\x00*", "TIFF"),
    (b"BM", "BMP"),
    (b"\x00\x00\x01\x00", "icono (ICO)"),
    (b"8BPS", "Photoshop (PSD)"),
    (b"PK\x03\x04", "archivo comprimido ZIP"),
    (b"#EXTM3U", "lista de reproducción HLS"),
    (b"<svg", "SVG"),
    (b"<?xml", "XML/SVG"),
    (b"L\x00\x00\x00\x01\x14\x02\x00", "acceso directo de Windows (.lnk)"),
)


@dataclass(frozen=True)
class MediaInfo:
    """Datos verificados de un archivo multimedia."""

    path: Path
    kind: MediaKind
    format: str  # jpeg | png | webp | mp4 | mov
    size_bytes: int
    width: int
    height: int
    extension_matches: bool
    duration_s: float | None = None
    fps: float | None = None
    video_codec: str | None = None
    audio_codec: str | None = None
    pix_fmt: str | None = None
    video_kbps: float | None = None
    audio_sample_rate: int | None = None
    color_mode: str | None = None
    has_alpha: bool = False
    has_icc: bool = False
    has_exif: bool = False
    rotation: int = 0

    @property
    def aspect(self) -> float:
        return self.width / self.height

    @property
    def has_audio(self) -> bool:
        return self.audio_codec is not None

    @property
    def save_extension(self) -> str:
        return _SAVE_EXT[self.format]


def configure_pillow(limits: MediaLimits | None = None) -> None:
    """Endurece Pillow (F4-03): tope de píxeles y sin imágenes truncadas."""
    Image.MAX_IMAGE_PIXELS = (limits or MediaLimits()).max_pixels
    ImageFile.LOAD_TRUNCATED_IMAGES = False


def detect_format(head: bytes) -> str | None:
    """Tipo por firma de bytes: ``jpeg|png|webp|mp4|mov`` o ``None`` si no está permitido."""
    if head.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head[4:8] == b"ftyp":
        return "mov" if head[8:12] == b"qt  " else "mp4"
    return None


def _describe_unknown(head: bytes) -> str:
    for magic, name in _KNOWN_FORBIDDEN:
        if head.startswith(magic):
            return f"El contenido real es {name}, un tipo que no se permite."
    return "El contenido no es una imagen JPEG, PNG o WebP ni un video MP4 o MOV."


def _parse_rate(value: object) -> float | None:
    try:
        frac = Fraction(str(value))
    except (ValueError, ZeroDivisionError):
        return None
    return float(frac) if frac > 0 else None


class MediaInspector:
    """Valida archivos por contenido."""

    def __init__(
        self,
        tools: MediaTools | None = None,
        *,
        limits: MediaLimits | None = None,
        runner: ProcessRunner = run_process,
        allowed_roots: Sequence[Path] = (),
    ) -> None:
        self._tools = tools
        self.limits = limits or MediaLimits()
        self._runner = runner
        self._roots = tuple(r.resolve() for r in allowed_roots)
        configure_pillow(self.limits)

    @property
    def tools(self) -> MediaTools:
        if self._tools is None:
            self._tools = MediaTools.locate()
        return self._tools

    def inspect(self, path: Path) -> MediaInfo:
        """Valida ``path``. Lanza ``MediaRejectedError`` con el motivo en español."""
        resolved = self._check_path(path)
        try:
            with resolved.open("rb") as fh:
                head = fh.read(_HEAD_BYTES)
            size = resolved.stat().st_size
        except OSError as exc:
            raise MediaRejectedError("No se pudo leer el archivo.") from exc
        if size == 0:
            raise MediaRejectedError("El archivo está vacío.")
        fmt = detect_format(head)
        if fmt is None:
            raise MediaRejectedError(_describe_unknown(head), code="formato_no_permitido")
        matches = resolved.suffix.lower().lstrip(".") in _EXTENSION_ALIASES[fmt]
        if fmt in ("jpeg", "png", "webp"):
            return self._inspect_image(resolved, fmt, size, matches)
        return self._inspect_video(resolved, fmt, size, matches)

    def check_path(self, path: Path) -> Path:
        """Comprueba enlace, tipo de archivo y carpetas permitidas SIN leer el contenido (B-05)."""
        return self._check_path(path)

    def _check_path(self, path: Path) -> Path:
        try:
            if path.is_symlink():
                raise MediaRejectedError("No se aceptan enlaces simbólicos.")
            resolved = path.resolve(strict=True)
        except (OSError, ValueError) as exc:
            raise MediaRejectedError("El archivo no existe o no se puede leer.") from exc
        if not resolved.is_file():
            raise MediaRejectedError("La ruta no es un archivo.")
        if self._roots and not any(resolved.is_relative_to(r) for r in self._roots):
            raise MediaRejectedError(
                "El archivo está fuera de las carpetas permitidas.", code="ruta_no_permitida"
            )
        return resolved

    def _inspect_image(self, path: Path, fmt: str, size: int, matches: bool) -> MediaInfo:
        lim = self.limits
        if size > lim.max_image_bytes:
            raise MediaRejectedError(
                f"La imagen pesa {size / 2**20:.1f} MB; el máximo es "
                f"{lim.max_image_bytes // 2**20} MB.",
                code="demasiado_grande",
            )
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(path, formats=list(PILLOW_FORMATS)) as im:
                    width, height = im.size
                    if width * height > lim.max_pixels:
                        raise MediaRejectedError(
                            f"La imagen tiene {width * height / 1e6:.0f} megapíxeles; "
                            f"el máximo es {lim.max_pixels / 1e6:.0f}.",
                            code="demasiados_pixeles",
                        )
                    if min(width, height) < lim.min_side_px:
                        raise MediaRejectedError("La imagen es demasiado pequeña.")
                    if getattr(im, "n_frames", 1) > 1 or getattr(im, "is_animated", False):
                        raise MediaRejectedError("No se aceptan imágenes animadas.", code="animada")
                    mode = im.mode
                    has_icc = bool(im.info.get("icc_profile"))
                    has_alpha = "A" in im.getbands() or "transparency" in im.info
                    has_exif = bool(im.getexif())
                    im.load()  # decodifica todo: detecta archivos truncados/corruptos
        except MediaRejectedError:
            raise
        except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
            raise MediaRejectedError(
                "La imagen declara un tamaño desproporcionado (posible bomba de "
                "descompresión) y se rechazó.",
                code="bomba_descompresion",
            ) from exc
        except (UnidentifiedImageError, OSError, SyntaxError, ValueError, EOFError) as exc:
            raise MediaRejectedError(
                "La imagen está dañada, incompleta o no es un formato permitido.",
                code="imagen_danada",
            ) from exc
        return MediaInfo(
            path=path,
            kind=MediaKind.IMAGE,
            format=fmt,
            size_bytes=size,
            width=width,
            height=height,
            extension_matches=matches,
            color_mode=mode,
            has_alpha=has_alpha,
            has_icc=has_icc,
            has_exif=has_exif,
        )

    def _probe(self, path: Path) -> dict[str, Any]:
        args = [
            str(self.tools.ffprobe),
            "-v",
            "error",
            "-protocol_whitelist",
            "file",
            "-format_whitelist",
            FORMAT_WHITELIST,
            "-codec_whitelist",
            CODEC_WHITELIST,
            "-probesize",
            PROBE_SIZE,
            "-analyzeduration",
            PROBE_ANALYZE_US,
            "-f",
            "mov",
            "-show_format",
            "-show_streams",
            "-of",
            "json",
            "-i",
            str(path),
        ]
        result = self._runner(args, timeout=self.limits.probe_timeout_s)
        if result.returncode != 0:
            raise MediaRejectedError(
                "El video está dañado o no es un MP4/MOV válido.", code="video_invalido"
            )
        try:
            data = json.loads(result.stdout.decode("utf-8", errors="replace"))
        except ValueError as exc:
            raise MediaToolError("FFprobe devolvió una respuesta ilegible.") from exc
        if not isinstance(data, dict):
            raise MediaToolError("FFprobe devolvió una respuesta ilegible.")
        return data

    def _inspect_video(self, path: Path, fmt: str, size: int, matches: bool) -> MediaInfo:
        lim = self.limits
        if size > lim.max_video_bytes:
            raise MediaRejectedError(
                f"El video pesa {size / 2**30:.2f} GB; el máximo es "
                f"{lim.max_video_bytes // 2**30} GB.",
                code="demasiado_grande",
            )
        data = self._probe(path)
        fmt_info = data.get("format") or {}
        names = {n for n in str(fmt_info.get("format_name", "")).split(",") if n}
        if not names or not names <= set(FORMAT_WHITELIST.split(",")):
            raise MediaRejectedError(
                "El contenedor del video no está permitido (solo MP4/MOV).",
                code="contenedor_no_permitido",
            )
        streams = data.get("streams") or []
        if not isinstance(streams, list) or len(streams) > MAX_STREAMS:
            raise MediaRejectedError("El video tiene demasiadas pistas.", code="video_invalido")
        video, audio = self._select_tracks(streams)
        vcodec = str(video.get("codec_name", ""))
        acodec = str(audio.get("codec_name", "")) if audio else None
        try:
            width, height = int(video["width"]), int(video["height"])
        except (KeyError, ValueError, TypeError) as exc:
            raise MediaRejectedError("El video no declara sus dimensiones.") from exc
        rotation = self._rotation(video)
        if rotation in (90, 270):
            width, height = height, width
        if max(width, height) > lim.max_video_side_px:
            raise MediaRejectedError(
                f"El video mide {width}x{height}; el máximo es "
                f"{lim.max_video_side_px}x{lim.max_video_side_px}.",
                code="resolucion_excedida",
            )
        if min(width, height) < lim.min_side_px:
            raise MediaRejectedError("El video es demasiado pequeño.")
        fps = _parse_rate(video.get("avg_frame_rate")) or _parse_rate(video.get("r_frame_rate"))
        if fps is not None and fps > lim.max_fps:
            raise MediaRejectedError(
                f"El video va a {fps:.0f} fps; el máximo es {lim.max_fps:.0f}.",
                code="fps_excedidos",
            )
        duration = self._duration(fmt_info, video)
        if duration is None or duration <= 0:
            raise MediaRejectedError("No se pudo determinar la duración del video.")
        if duration > lim.max_duration_s:
            raise MediaRejectedError(
                f"El video dura {duration / 60:.1f} min; el máximo es "
                f"{lim.max_duration_s / 60:.0f} min.",
                code="demasiado_largo",
            )
        return MediaInfo(
            path=path,
            kind=MediaKind.VIDEO,
            format=fmt,
            size_bytes=size,
            width=width,
            height=height,
            extension_matches=matches,
            duration_s=duration,
            fps=fps,
            video_codec=vcodec,
            audio_codec=acodec,
            pix_fmt=str(video["pix_fmt"]) if video.get("pix_fmt") else None,
            video_kbps=self._kbps(video, fmt_info),
            audio_sample_rate=self._int(audio.get("sample_rate")) if audio else None,
            rotation=rotation,
        )

    @staticmethod
    def _select_tracks(streams: list[Any]) -> tuple[dict[str, Any], dict[str, Any] | None]:
        """Revisa TODAS las pistas (M-03): una de video, como mucho una de audio, todas con
        códec permitido. Datos (``-dn``) y subtítulos (``-sn``) se descartan al convertir."""
        videos = [s for s in streams if isinstance(s, dict) and s.get("codec_type") == "video"]
        audios = [s for s in streams if isinstance(s, dict) and s.get("codec_type") == "audio"]
        if not videos:
            raise MediaRejectedError("El archivo no contiene una pista de video.")
        if len(videos) > 1 or len(audios) > 1:
            raise MediaRejectedError(
                "El video trae pistas adicionales de video o audio (o una carátula): "
                "solo se acepta una pista de cada tipo.",
                code="pistas_extra",
            )
        video = videos[0]
        if (video.get("disposition") or {}).get("attached_pic"):
            raise MediaRejectedError("El archivo no contiene una pista de video.")
        for kind, group, allowed in (
            ("video", videos, ALLOWED_VIDEO_CODECS),
            ("audio", audios, ALLOWED_AUDIO_CODECS),
        ):
            for track in group:
                codec = str(track.get("codec_name", ""))
                if codec not in allowed:
                    raise MediaRejectedError(
                        f"El códec de {kind} {codec} no está permitido "
                        f"(se aceptan {', '.join(sorted(allowed))}).",
                        code="codec_no_permitido",
                    )
        return video, (audios[0] if audios else None)

    @staticmethod
    def _int(value: object) -> int | None:
        try:
            return int(str(value))
        except ValueError:
            return None

    @staticmethod
    def _rotation(video: dict[str, Any]) -> int:
        raw: object = (video.get("tags") or {}).get("rotate")
        for side in video.get("side_data_list") or []:
            if isinstance(side, dict) and "rotation" in side:
                raw = side["rotation"]
        try:
            return int(float(str(raw))) % 360 if raw is not None else 0
        except ValueError:
            return 0

    @staticmethod
    def _duration(fmt_info: dict[str, Any], video: dict[str, Any]) -> float | None:
        for raw in (fmt_info.get("duration"), video.get("duration")):
            try:
                value = float(str(raw))
            except ValueError:
                continue
            if math.isfinite(value):
                return value
        return None

    @staticmethod
    def _kbps(video: dict[str, Any], fmt_info: dict[str, Any]) -> float | None:
        for raw in (video.get("bit_rate"), fmt_info.get("bit_rate")):
            try:
                return float(str(raw)) / 1000.0
            except ValueError:
                continue
        return None
