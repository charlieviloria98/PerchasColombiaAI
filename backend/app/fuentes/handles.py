"""Normaliza la cuenta de una fuente por red. NUNCA abre el enlace (solo analiza el texto)."""

from __future__ import annotations

import re
from typing import Final
from urllib.parse import urlsplit

MAX_INPUT_CHARS: Final[int] = 200

_FORBIDDEN_CHARS = re.compile("[\x00-\x20\x7f-\x9f\\\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")
_IG_HANDLE = re.compile(r"^[a-z0-9._]{1,30}$")
_TT_HANDLE = re.compile(r"^[a-z0-9._]{2,24}$")
_FB_SLUG = re.compile(r"^[a-z0-9.\-]{3,100}$")
_FB_ID = re.compile(r"^[0-9]{5,25}$")
_IG_HOSTS: Final[frozenset[str]] = frozenset({"instagram.com", "www.instagram.com"})
_TT_HOSTS: Final[frozenset[str]] = frozenset({"tiktok.com", "www.tiktok.com"})
_FB_HOSTS: Final[frozenset[str]] = frozenset(
    {"facebook.com", "www.facebook.com", "m.facebook.com", "web.facebook.com"}
)
_IG_RESERVED: Final[frozenset[str]] = frozenset(
    {"p", "reel", "reels", "explore", "stories", "accounts", "tv", "direct", "about", "legal"}
)
_FB_RESERVED: Final[frozenset[str]] = frozenset(
    {
        "p",
        "pages",
        "groups",
        "watch",
        "reel",
        "reels",
        "share",
        "sharer",
        "sharer.php",
        "photo",
        "photo.php",
        "photos",
        "permalink.php",
        "story.php",
        "login",
        "events",
        "marketplace",
        "gaming",
        "people",
        "hashtag",
        "stories",
        "video",
        "videos",
        "dialog",
        "plugins",
    }
)


class InvalidAccountError(ValueError):
    """La cuenta indicada no tiene un formato válido para esa red (mensaje en español)."""


def _check_text(raw: str) -> str:
    if not isinstance(raw, str):  # defensa: el esquema ya lo exige
        raise InvalidAccountError("La cuenta debe ser un texto.")
    value = raw.strip()
    if not value:
        raise InvalidAccountError("Indique la cuenta.")
    if len(value) > MAX_INPUT_CHARS:
        raise InvalidAccountError("La cuenta es demasiado larga.")
    if _FORBIDDEN_CHARS.search(value):
        raise InvalidAccountError("La cuenta contiene espacios o caracteres no permitidos.")
    return value


def _single_segment_url(value: str, hosts: frozenset[str], *, allow_query: bool = False) -> str:
    """Segmento único de una URL de perfil (sin credenciales, puerto, query ni fragmento)."""
    candidate = value if "://" in value else f"https://{value}"
    try:
        parts = urlsplit(candidate)
        port = parts.port
    except ValueError as exc:
        raise InvalidAccountError("El enlace no es válido.") from exc
    if parts.scheme not in ("http", "https") or parts.username or parts.password or port:
        raise InvalidAccountError("El enlace no es válido.")
    if (parts.hostname or "").lower() not in hosts:
        raise InvalidAccountError("El enlace no es de la red indicada.")
    if (parts.query and not allow_query) or parts.fragment:
        raise InvalidAccountError("El enlace no puede llevar parámetros.")
    segments = [s for s in parts.path.split("/") if s]
    if len(segments) != 1 or "//" in parts.path.strip("/"):
        raise InvalidAccountError("Use el enlace del perfil, no el de una publicación.")
    return segments[0]


def _instagram(value: str) -> str:
    handle = _single_segment_url(value, _IG_HOSTS) if "/" in value else value
    handle = handle.lstrip("@").lower()
    if handle in _IG_RESERVED or not _IG_HANDLE.fullmatch(handle):
        raise InvalidAccountError("El usuario de Instagram no es válido.")
    return handle


def _tiktok(value: str) -> str:
    handle = _single_segment_url(value, _TT_HOSTS) if "/" in value else value
    if "/" in value and not handle.startswith("@"):
        raise InvalidAccountError("Use el enlace del perfil de TikTok (con @).")
    handle = handle.lstrip("@").lower()
    if not _TT_HANDLE.fullmatch(handle) or handle.endswith("."):
        raise InvalidAccountError("El usuario de TikTok no es válido.")
    return handle


def _facebook(value: str) -> str:
    candidate = value if "://" in value else f"https://{value}"
    try:
        parts = urlsplit(candidate)
        port = parts.port
    except ValueError as exc:
        raise InvalidAccountError("El enlace de Facebook no es válido.") from exc
    host = (parts.hostname or "").lower()
    if (
        parts.scheme not in ("http", "https")
        or parts.username
        or parts.password
        or port
        or host not in _FB_HOSTS
        or parts.fragment
    ):
        raise InvalidAccountError("Use el enlace del perfil o página de Facebook.")
    segments = [s for s in parts.path.split("/") if s]
    if len(segments) == 1 and segments[0].lower() == "profile.php":
        query = dict(q.split("=", 1) for q in parts.query.split("&") if "=" in q)
        if set(query) != {"id"} or not _FB_ID.fullmatch(query["id"]):
            raise InvalidAccountError("El enlace de Facebook no es válido.")
        return f"https://www.facebook.com/profile.php?id={query['id']}"
    if parts.query or len(segments) != 1:
        raise InvalidAccountError("Use el enlace del perfil o página, sin parámetros.")
    slug = segments[0].lower()
    if slug in _FB_RESERVED or not _FB_SLUG.fullmatch(slug):
        raise InvalidAccountError("El enlace de Facebook no es válido.")
    return f"https://www.facebook.com/{slug}"


def normalize_account(red: str, raw: str) -> str:
    """Identificador canónico de la cuenta (IG/TT: usuario en minúsculas sin ``@``; FB: URL)."""
    value = _check_text(raw)
    network = red.upper()
    if network == "INSTAGRAM":
        return _instagram(value)
    if network == "TIKTOK":
        return _tiktok(value)
    if network == "FACEBOOK":
        return _facebook(value)
    raise InvalidAccountError("Red no admitida.")


def display_account(red: str, identificador: str) -> str:
    """Cuenta legible: ``@usuario`` o la parte final de la URL de Facebook."""
    if red.upper() == "FACEBOOK":
        return identificador.removeprefix("https://www.facebook.com/")
    return f"@{identificador}"


def folder_account(red: str, identificador: str) -> str:
    """Texto de la cuenta para el nombre de carpeta de Drive (sin ``@`` ni barras)."""
    if red.upper() == "FACEBOOK":
        return identificador.removeprefix("https://www.facebook.com/").replace("/", "-")
    return identificador
