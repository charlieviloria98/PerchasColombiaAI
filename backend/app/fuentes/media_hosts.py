"""Hosts de CDN permitidos por red de origen (forma exacta, además del sufijo).

Estas formas NO están confirmadas contra el proveedor real: se ajustan después del piloto. Se
excluyen ``external.*.fbcdn.net`` (proxy de contenido externo) y ``*.tiktok.com``.
"""

from __future__ import annotations

import re
from typing import Final

from app.fuentes.constants import CDN_SUFFIXES

_META_CDN: Final[re.Pattern[str]] = re.compile(
    r"^(scontent|instagram)[a-z0-9.\-]*\.(cdninstagram\.com|fbcdn\.net)$"
)
_FB_VIDEO: Final[re.Pattern[str]] = re.compile(r"^video[a-z0-9.\-]*\.fbcdn\.net$")
_TT_CDN: Final[re.Pattern[str]] = re.compile(
    r"^[pv]\d+[a-z0-9\-]*(\.[a-z0-9\-]+)*\.tiktokcdn(-us|-eu)?\.com$"
)
_TT_API: Final[re.Pattern[str]] = re.compile(r"^api\d+-[a-z0-9\-]+\.tiktokv\.com$")
_TT_IMG: Final[re.Pattern[str]] = re.compile(r"^p\d+-[a-z0-9\-]+\.ibyteimg\.com$")

_PATTERNS: Final[dict[str, tuple[re.Pattern[str], ...]]] = {
    "INSTAGRAM": (_META_CDN,),
    "FACEBOOK": (_META_CDN, _FB_VIDEO),
    "TIKTOK": (_TT_CDN, _TT_API, _TT_IMG),
}


def is_allowed_media_host(host: str, red: str) -> bool:
    """``True`` solo si ``host`` tiene el sufijo Y la forma exacta de un CDN de ``red``."""
    clean = host.strip().lower().rstrip(".")
    if any(label.startswith("external") for label in clean.split(".")):
        return False  # proxy de contenido externo (M1)
    if not clean or not any(clean.endswith(s) and len(clean) > len(s) for s in CDN_SUFFIXES):
        return False
    return any(p.fullmatch(clean) for p in _PATTERNS.get(red.upper(), ()))
