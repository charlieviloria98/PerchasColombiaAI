"""Adaptación del archivo elegido a cada red (usa el procesador multimedia de la Fase 4).

Si una red no puede recibir el archivo, ESA red queda OMITIDA con el motivo registrado. Jamás se
sustituye el archivo por otro dentro de esta función: la sustitución (si ocurre) la decide y la
registra el planificador.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Final

from app.media.results import AdaptationResult
from app.models.enums import MediaType, Platform
from app.planning.ports import MediaAdapterPort, MediaSourcePort

logger = logging.getLogger(__name__)

PLATFORM_LABELS: Final[dict[Platform, str]] = {
    Platform.INSTAGRAM: "Instagram",
    Platform.FACEBOOK: "Facebook",
    Platform.TIKTOK: "TikTok",
    Platform.WHATSAPP: "WhatsApp",
}

#: Perfil del procesador multimedia por (red, tipo de archivo). ``None`` = la red no lo admite.
PROFILE_KEYS: Final[dict[tuple[Platform, MediaType], str]] = {
    (Platform.INSTAGRAM, MediaType.IMAGEN): "instagram_feed_image",
    (Platform.INSTAGRAM, MediaType.VIDEO): "instagram_reel",
    (Platform.FACEBOOK, MediaType.IMAGEN): "facebook_photo",
    (Platform.FACEBOOK, MediaType.VIDEO): "facebook_video",
    (Platform.TIKTOK, MediaType.VIDEO): "tiktok_video",
    (Platform.WHATSAPP, MediaType.IMAGEN): "whatsapp_status_image",
    (Platform.WHATSAPP, MediaType.VIDEO): "whatsapp_status_video",
}


@dataclass(frozen=True)
class AdaptOutcome:
    """Resultado de preparar el archivo para UNA red."""

    platform: Platform
    ok: bool
    profile_key: str | None
    reason: str | None = None
    reason_code: str | None = None
    meta: dict[str, Any] | None = None


def _meta(result: AdaptationResult) -> dict[str, Any]:
    return {
        "perfil": result.profile_key,
        "sha256": result.sha256,
        "bytes": result.size_bytes,
        "ancho": result.width,
        "alto": result.height,
        "duracion_s": result.duration_s,
        "relleno": result.padded,
        "operaciones": list(result.operations),
        "limites_sin_confirmar": list(result.unconfirmed_limits),
    }


def adapt_for_platforms(
    *,
    source: MediaSourcePort,
    adapter: MediaAdapterPort,
    drive_file_id: str,
    media_type: MediaType,
    platforms: Sequence[Platform],
    original_name: str | None = None,
) -> dict[Platform, AdaptOutcome]:
    """Adapta el archivo a cada red. Nunca lanza: lo que falla queda como red omitida."""
    outcomes: dict[Platform, AdaptOutcome] = {}
    runnable: list[tuple[Platform, str]] = []
    for platform in platforms:
        key = PROFILE_KEYS.get((platform, media_type))
        label = PLATFORM_LABELS[platform]
        if key is None:
            kind = "imágenes" if media_type is MediaType.IMAGEN else "videos"
            outcomes[platform] = AdaptOutcome(
                platform,
                False,
                None,
                f"{label} no admite {kind} en esta versión.",
                "tipo_no_admitido",
            )
        else:
            runnable.append((platform, key))
    if not runnable:
        return outcomes
    path = source.fetch(drive_file_id)
    if path is None:
        for platform, key in runnable:
            outcomes[platform] = AdaptOutcome(
                platform,
                False,
                key,
                f"{PLATFORM_LABELS[platform]}: el archivo no está disponible en este equipo "
                "(no se pudo descargar de Drive).",
                "archivo_no_disponible",
            )
        return outcomes
    for platform, key in runnable:
        label = PLATFORM_LABELS[platform]
        try:
            result = adapter.adapt(path, key, original_name=original_name)
        except Exception:
            logger.exception("Falló el procesador multimedia", extra={"perfil": key})
            outcomes[platform] = AdaptOutcome(
                platform,
                False,
                key,
                f"{label}: no se pudo preparar el archivo (error del procesador multimedia).",
                "error_inesperado",
            )
            continue
        if result.ok:
            outcomes[platform] = AdaptOutcome(platform, True, key, meta=_meta(result))
        else:
            outcomes[platform] = AdaptOutcome(
                platform,
                False,
                key,
                f"{label}: {result.reason or 'el archivo no se puede adaptar.'}",
                result.reason_code or "no_adaptable",
                _meta(result),
            )
    return outcomes
