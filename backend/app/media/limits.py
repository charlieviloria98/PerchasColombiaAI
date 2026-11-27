"""Límites de seguridad y de recursos del procesador multimedia (F4-02, F4-03)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

MB: Final[int] = 1024 * 1024
GB: Final[int] = 1024 * MB

#: Extensiones de archivos temporales (lista blanca; salen del tipo detectado).
ALLOWED_EXTENSIONS: Final[frozenset[str]] = frozenset({"jpg", "png", "webp", "mp4", "mov"})
#: Formatos de Pillow permitidos (F4-03).
PILLOW_FORMATS: Final[tuple[str, ...]] = ("JPEG", "PNG", "WEBP")
#: Demuxers aceptados por FFprobe/FFmpeg (F4-04).
FORMAT_WHITELIST: Final[str] = "mov,mp4,m4a,3gp,3g2,mj2"
#: Códecs permitidos en la entrada (F4-04).
ALLOWED_VIDEO_CODECS: Final[frozenset[str]] = frozenset({"h264", "hevc", "vp9"})
ALLOWED_AUDIO_CODECS: Final[frozenset[str]] = frozenset({"aac", "mp3"})
MAX_STREAMS: Final[int] = 8
#: Códecs que FFprobe/FFmpeg pueden abrir (``-codec_whitelist``, M-03): los aceptados y nada más.
CODEC_WHITELIST: Final[str] = ",".join(sorted(ALLOWED_VIDEO_CODECS | ALLOWED_AUDIO_CODECS))
#: Acota el sondeo de FFprobe (bytes y microsegundos).
PROBE_SIZE: Final[str] = str(10 * MB)
PROBE_ANALYZE_US: Final[str] = "10000000"
#: Memoria máxima por proceso de FFmpeg/FFprobe en su Job Object (P-02, F4-04).
FFMPEG_MEMORY_LIMIT: Final[int] = 2 * GB
#: Memoria máxima del trabajador de imágenes (Pillow) en su Job Object (P-01, F4-03).
IMAGE_MEMORY_LIMIT: Final[int] = 1 * GB


@dataclass(frozen=True)
class MediaLimits:
    """Topes de entrada. Los valores por defecto son los del modelo de amenazas."""

    max_image_bytes: int = 30 * MB
    max_video_bytes: int = 1 * GB
    max_pixels: int = 40_000_000
    min_side_px: int = 16
    max_video_side_px: int = 4096
    max_duration_s: float = 600.0
    max_fps: float = 120.0
    probe_timeout_s: float = 30.0
    ffmpeg_timeout_cap_s: float = 1200.0
    #: Cuota del directorio de trabajo y espacio libre mínimo (F4-02).
    workdir_quota_bytes: int = 5 * GB
    min_free_bytes: int = 2 * GB
    #: Trabajador aislado de imágenes (P-01): tiempo máximo y memoria del Job Object.
    image_timeout_s: float = 30.0
    image_memory_bytes: int = IMAGE_MEMORY_LIMIT

    def ffmpeg_timeout(self, duration_s: float) -> float:
        """``min(3 x duración + 60 s, tope)`` (F4-04)."""
        return min(3.0 * max(duration_s, 0.0) + 60.0, self.ffmpeg_timeout_cap_s)
