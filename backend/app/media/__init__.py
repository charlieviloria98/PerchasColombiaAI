"""Procesador multimedia (Fase 4): inspección, perfiles por plataforma y adaptación."""

from app.media.adapter import MediaAdapter
from app.media.errors import (
    MediaError,
    MediaRejectedError,
    MediaTimeoutError,
    MediaToolError,
    NotAdaptableError,
    PathConfinementError,
)
from app.media.inspector import MediaInfo, MediaInspector
from app.media.limits import MediaLimits
from app.media.process import MediaTools
from app.media.profiles import PROFILES, MediaKind, PlatformProfile, get_profile
from app.media.results import AdaptationResult, AdaptStatus, PadStyle
from app.media.workdir import WorkDir, sanitize_display_name, sweep_orphans

__all__ = [
    "PROFILES",
    "AdaptStatus",
    "AdaptationResult",
    "MediaAdapter",
    "MediaError",
    "MediaInfo",
    "MediaInspector",
    "MediaKind",
    "MediaLimits",
    "MediaRejectedError",
    "MediaTimeoutError",
    "MediaToolError",
    "MediaTools",
    "NotAdaptableError",
    "PadStyle",
    "PathConfinementError",
    "PlatformProfile",
    "WorkDir",
    "get_profile",
    "sanitize_display_name",
    "sweep_orphans",
]
