"""Perfiles de plataforma: DATOS, no código.

Cada perfil lista sus límites y, en ``unconfirmed``, los campos que NO están confirmados
en los informes de investigación (se usó un valor conservador). Fuentes: informes
``Meta - Instagram y Facebook``, ``TikTok Content Posting API`` y ``WhatsApp Business``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Final

from app.media.limits import GB, MB


class MediaKind(StrEnum):
    """Tipo de medio."""

    IMAGE = "imagen"
    VIDEO = "video"


@dataclass(frozen=True)
class PlatformProfile:
    """Requisitos de una plataforma para un tipo de pieza.

    ``min_aspect``/``max_aspect`` son ancho/alto. Si son iguales, la proporción es exacta
    (p. ej. 9:16). Los límites ``None``/0 significan "sin límite conocido".
    """

    key: str
    platform: str
    label: str
    kind: MediaKind
    max_bytes: int
    min_aspect: float
    max_aspect: float
    min_width: int = 0
    max_width: int | None = None
    min_short_side: int = 0
    max_long_side: int | None = None
    min_duration_s: float = 0.0
    max_duration_s: float | None = None
    min_fps: float | None = None
    max_fps: float | None = None
    max_video_kbps: int | None = None
    audio_kbps: int = 128
    unconfirmed: frozenset[str] = field(default_factory=frozenset)
    notes: str = ""

    @property
    def is_exact_aspect(self) -> bool:
        return self.min_aspect == self.max_aspect


_NR9_16 = 9 / 16
_NR16_9 = 16 / 9

PROFILES: Final[dict[str, PlatformProfile]] = {
    p.key: p
    for p in (
        PlatformProfile(
            key="instagram_feed_image",
            platform="instagram",
            label="Instagram: foto de feed",
            kind=MediaKind.IMAGE,
            max_bytes=8 * MB,
            min_aspect=4 / 5,
            max_aspect=1.91,
            min_width=320,
            max_width=1440,
            notes="Solo JPEG sRGB. Proporción 4:5 a 1.91:1. Ancho 320-1440 px.",
        ),
        PlatformProfile(
            key="instagram_reel",
            platform="instagram",
            label="Instagram: reel / video",
            kind=MediaKind.VIDEO,
            max_bytes=300 * MB,
            min_aspect=0.01,
            max_aspect=10.0,
            max_width=1920,
            min_duration_s=3.0,
            max_duration_s=900.0,
            min_fps=23.0,
            max_fps=60.0,
            max_video_kbps=25_000,
            audio_kbps=128,
            notes="MP4 H.264/AAC con moov al inicio. Recomendado 9:16.",
        ),
        PlatformProfile(
            key="facebook_photo",
            platform="facebook",
            label="Facebook: foto de Página",
            kind=MediaKind.IMAGE,
            max_bytes=4 * MB,
            min_aspect=4 / 5,
            max_aspect=1.91,
            min_width=320,
            max_width=2048,
            unconfirmed=frozenset({"proporcion", "ancho_minimo", "ancho_maximo"}),
            notes="Tope de 4 MB confirmado. Proporción y anchos NO confirmados: se usó el "
            "rango de Instagram y 2048 px como valor conservador.",
        ),
        PlatformProfile(
            key="facebook_video",
            platform="facebook",
            label="Facebook: video de Página",
            kind=MediaKind.VIDEO,
            max_bytes=100 * MB,
            min_aspect=_NR9_16,
            max_aspect=_NR16_9,
            max_width=1920,
            min_duration_s=3.0,
            max_duration_s=90.0,
            min_fps=23.0,
            max_fps=60.0,
            max_video_kbps=25_000,
            unconfirmed=frozenset({"tamano_maximo", "duracion_maxima", "proporcion"}),
            notes="Tamaño y duración del video normal NO confirmados: se usó un tope de "
            "100 MB y 90 s (compatible con reels de Página, 3-90 s confirmado).",
        ),
        PlatformProfile(
            key="tiktok_video",
            platform="tiktok",
            label="TikTok: video (borrador)",
            kind=MediaKind.VIDEO,
            max_bytes=4 * GB,
            min_aspect=_NR9_16,
            max_aspect=_NR16_9,
            min_short_side=360,
            max_long_side=4096,
            max_width=1920,
            min_duration_s=3.0,
            max_duration_s=180.0,
            min_fps=23.0,
            max_fps=60.0,
            unconfirmed=frozenset({"proporcion", "duracion_minima", "ancho_maximo"}),
            notes="Lados 360-4096 px, 23-60 fps, hasta 4 GB y 3 min (límite que todas las "
            "cuentas pueden publicar; el real viene en creator info). Proporción y duración "
            "mínima NO confirmadas.",
        ),
        PlatformProfile(
            key="whatsapp_status_image",
            platform="whatsapp",
            label="WhatsApp Estado: imagen",
            kind=MediaKind.IMAGE,
            max_bytes=5 * MB,
            min_aspect=_NR9_16,
            max_aspect=_NR9_16,
            min_width=360,
            max_width=1080,
            unconfirmed=frozenset({"tamano_maximo", "ancho_minimo"}),
            notes="9:16 (1080x1920) según el informe. El Estado se publica a mano; los "
            "límites de tamaño no están confirmados (valor conservador).",
        ),
        PlatformProfile(
            key="whatsapp_status_video",
            platform="whatsapp",
            label="WhatsApp Estado: video",
            kind=MediaKind.VIDEO,
            max_bytes=16 * MB,
            min_aspect=_NR9_16,
            max_aspect=_NR9_16,
            max_width=720,
            min_duration_s=1.0,
            max_duration_s=30.0,
            max_fps=30.0,
            unconfirmed=frozenset(
                {"tamano_maximo", "duracion_maxima", "duracion_minima", "ancho_maximo", "fps"}
            ),
            notes="9:16 según el informe. Tamaño (16 MB), duración (30 s) y resolución "
            "NO están en los informes: valores conservadores.",
        ),
    )
}


def get_profile(key: str) -> PlatformProfile:
    """Devuelve el perfil ``key`` o lanza ``KeyError`` con un mensaje claro."""
    try:
        return PROFILES[key]
    except KeyError:
        raise KeyError(f"Perfil de plataforma desconocido: {key!r}") from None
