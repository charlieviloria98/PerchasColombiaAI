"""Respuesta de ScrapeCreators (vía Composio) -> ``SourcePost``. Funciones puras y tolerantes.

La forma de ``data`` NO está documentada: se lee con ``tools.find_value``/``dict_items``. Las URL
de CDN viven solo en memoria (``MediaRef``); nunca se guardan ni se registran.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Final, Literal

from app.fuentes.constants import SOURCE_TEXT_MAX_CHARS
from app.integrations.composio.tools import find_str, find_value

ID_PATTERN: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9_.:\-]{1,100}$")
_CONTROL: Final[re.Pattern[str]] = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")
_LIST_KEYS: Final[tuple[str, ...]] = ("items", "posts", "aweme_list", "videos", "edges", "data")
_MAX_URL: Final[int] = 2000
_MAX_ITEMS: Final[int] = 50
_MAX_CAROUSEL: Final[int] = 20

MediaKind = Literal["image", "video"]
PostType = Literal["IMAGEN", "VIDEO", "CARRUSEL"]


@dataclass(frozen=True)
class MediaRef:
    url: str
    kind: MediaKind


@dataclass(frozen=True)
class SourcePost:
    """Publicación de origen en memoria (no se guarda tal cual)."""

    id_origen: str
    fecha: datetime | None
    tipo: PostType
    media: tuple[MediaRef, ...]
    texto: str
    enlace: str | None = None


def _clean_url(value: Any) -> str | None:
    if isinstance(value, list) and value:
        value = value[0]
    if not isinstance(value, str):
        return None
    url = value.strip()
    if not url.lower().startswith("https://") or len(url) > _MAX_URL or _CONTROL.search(url):
        return None
    return url


def _date(value: Any) -> datetime | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        seconds = float(value) / 1000 if value > 10_000_000_000 else float(value)
        try:
            return datetime.fromtimestamp(seconds, tz=UTC)
        except (OverflowError, OSError, ValueError):
            return None
    if isinstance(value, str) and value.strip():
        text = value.strip()
        if text.isdigit():
            return _date(int(text))
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    return None


def _text(value: Any) -> str:
    if isinstance(value, dict):
        value = value.get("text")
    if not isinstance(value, str):
        return ""
    return _CONTROL.sub("", value).strip()[:SOURCE_TEXT_MAX_CHARS]


def _post_dicts(data: Any) -> list[dict[str, Any]] | None:
    """Lista de publicaciones de la respuesta; ``None`` si no hay ninguna lista reconocible."""
    for key in _LIST_KEYS:
        found = find_value(data, (key,))
        if isinstance(found, dict):  # p. ej. {"data": {"items": [...]}}
            found = find_value(found, _LIST_KEYS[:-1])
        if isinstance(found, list):
            return [
                x["node"] if isinstance(x.get("node"), dict) else x
                for x in found[:_MAX_ITEMS]
                if isinstance(x, dict)
            ]
    if isinstance(data, dict) and not data:
        return []
    return None


def _valid_id(raw: str | None) -> str | None:
    return raw if raw is not None and ID_PATTERN.fullmatch(raw) else None


# --- Instagram ---------------------------------------------------------------------------------
def _ig_media(node: dict[str, Any]) -> MediaRef | None:
    video = _clean_url(find_value(node.get("video_versions"), ("url",))) or _clean_url(
        node.get("video_url")
    )
    if video:
        return MediaRef(video, "video")
    image = (
        _clean_url(find_value(node.get("image_versions2"), ("url",)))
        or _clean_url(node.get("display_url"))
        or _clean_url(node.get("image_url"))
    )
    return MediaRef(image, "image") if image else None


def _parse_instagram(item: dict[str, Any]) -> SourcePost | None:
    post_id = _valid_id(find_str(item, ("code", "id", "pk")))
    if post_id is None:
        return None
    children = item.get("carousel_media")
    media: list[MediaRef] = []
    if isinstance(children, list) and children:
        media = [m for c in children[:_MAX_CAROUSEL] if isinstance(c, dict) and (m := _ig_media(c))]
    else:
        single = _ig_media(item)
        media = [single] if single else []
    if not media:
        return None
    tipo: PostType = (
        "CARRUSEL" if len(media) > 1 else ("VIDEO" if media[0].kind == "video" else "IMAGEN")
    )
    return SourcePost(
        id_origen=post_id,
        fecha=_date(find_value(item, ("taken_at", "taken_at_timestamp", "timestamp"))),
        tipo=tipo,
        media=tuple(media),
        texto=_text(item.get("caption") or item.get("text")),
        enlace=None,
    )


# --- Facebook ----------------------------------------------------------------------------------
def _fb_url(value: Any) -> str | None:
    """URL de un valor de PRIMER NIVEL: texto o diccionario con ``url``/``uri`` propios."""
    if isinstance(value, dict):
        value = value.get("url") or value.get("uri")
    return _clean_url(value)


def _parse_facebook(item: dict[str, Any]) -> SourcePost | None:
    """Solo claves de primer nivel de la publicación: nunca ``author``, ``attached_post``,
    ``shared_*`` ni fotos de perfil (la lectura recursiva podía tomar medios o ids ajenos)."""
    raw_id = item.get("post_id") or item.get("id") or item.get("postId")
    if isinstance(raw_id, bool) or not isinstance(raw_id, str | int):
        return None
    post_id = _valid_id(str(raw_id).strip())
    if post_id is None:
        return None
    raw_video = item.get("video")
    video_src: dict[str, Any] = raw_video if isinstance(raw_video, dict) else item
    video = _clean_url(
        video_src.get("hd_url")
        or video_src.get("sd_url")
        or video_src.get("playable_url")
        or item.get("video_url")
    )
    attachments = item.get("images") or item.get("photos")
    media: list[MediaRef] = []
    if video:
        media = [MediaRef(video, "video")]
    elif isinstance(attachments, list) and len(attachments) > 1:
        for att in attachments[:_MAX_CAROUSEL]:
            url = _fb_url(att)
            if url:
                media.append(MediaRef(url, "image"))
    else:
        image = (
            _fb_url(item.get("image_url"))
            or _fb_url(item.get("full_picture"))
            or _fb_url(item.get("image"))
            or _fb_url(item.get("photo_image"))
        )
        if image:
            media = [MediaRef(image, "image")]
    if not media:
        return None
    tipo: PostType = (
        "CARRUSEL" if len(media) > 1 else ("VIDEO" if media[0].kind == "video" else "IMAGEN")
    )
    raw_date = (
        item.get("creation_time")
        or item.get("created_time")
        or item.get("publishedTime")
        or item.get("timestamp")
    )
    return SourcePost(
        id_origen=post_id,
        fecha=_date(raw_date),
        tipo=tipo,
        media=tuple(media),
        texto=_text(item.get("text") or item.get("message")),
        enlace=None,
    )


# --- TikTok ------------------------------------------------------------------------------------
def _parse_tiktok(item: dict[str, Any]) -> SourcePost | None:
    post_id = _valid_id(find_str(item, ("aweme_id", "id")))
    if post_id is None:
        return None
    raw_video = item.get("video")
    video_node: dict[str, Any] = raw_video if isinstance(raw_video, dict) else {}
    # Sin marca de agua: ``play_addr`` antes que ``download_addr``.
    video = _clean_url(find_value(video_node.get("play_addr"), ("url_list",))) or _clean_url(
        find_value(video_node.get("download_addr"), ("url_list",))
    )
    images_raw = find_value(item.get("image_post_info"), ("images",))
    media: list[MediaRef] = []
    if video:
        media = [MediaRef(video, "video")]
    elif isinstance(images_raw, list):
        for img in images_raw[:_MAX_CAROUSEL]:
            url = _clean_url(find_value(img, ("url_list",)))
            if url:
                media.append(MediaRef(url, "image"))
    if not media:
        return None
    tipo: PostType = (
        "CARRUSEL" if len(media) > 1 else ("VIDEO" if media[0].kind == "video" else "IMAGEN")
    )
    return SourcePost(
        id_origen=post_id,
        fecha=_date(item.get("create_time")),
        tipo=tipo,
        media=tuple(media),
        texto=_text(item.get("desc")),
        enlace=None,
    )


_PARSERS: Final[dict[str, Any]] = {
    "INSTAGRAM": _parse_instagram,
    "FACEBOOK": _parse_facebook,
    "TIKTOK": _parse_tiktok,
}


def parse_posts(red: str, data: Any) -> list[SourcePost] | None:
    """Publicaciones reconocidas, o ``None`` si el formato del proveedor no se reconoce.

    ``[]`` significa «la lista llegó vacía» (cuenta sin publicaciones nuevas). Las publicaciones
    con id malicioso o sin medios descargables se omiten una a una.
    """
    parser = _PARSERS.get(red.upper())
    if parser is None:
        return None
    items = _post_dicts(data)
    if items is None:
        return None
    posts = [post for item in items if (post := parser(item)) is not None]
    if items and not posts:
        return None  # había elementos pero ninguno con la forma esperada: formato cambiado
    return posts
