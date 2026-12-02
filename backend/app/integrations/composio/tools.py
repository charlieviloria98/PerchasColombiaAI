"""Argumentos de cada herramienta de Composio: lista blanca de claves y constructores.

Todo lo que se envía a Composio pasa por ``check_arguments``: solo claves conocidas de cada
herramienta (nunca datos de clientes ni secretos, T-37/ADR-023) y ninguna herramienta obsoleta.
Los nombres de parámetros salen de la documentación pública de Composio; los marcados
"NO CONFIRMADO" en ``docs/integracion-composio.md`` se ajustan SOLO aquí (y en la prueba de
contrato ``tests/composio/test_contrato_herramientas.py``).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from app.integrations.composio import constants as c
from app.integrations.composio.errors import UnsafeArgumentsError

FILE_KEYS: Final[frozenset[str]] = frozenset({"name", "mimetype", "s3key"})

ALLOWED_ARGS: Final[dict[str, frozenset[str]]] = {
    c.FB_PHOTO: frozenset({"page_id", "message", "photo", "published"}),
    c.FB_VIDEO: frozenset({"page_id", "video", "title", "description", "published"}),
    c.FB_REEL: frozenset({"page_id", "video", "description", "video_state"}),
    c.FB_GET_POST: frozenset({"post_id", "fields"}),
    c.FB_PAGE_POSTS: frozenset({"page_id", "limit", "fields"}),
    c.FB_LIST_PAGES: frozenset({"limit", "fields"}),
    c.FB_POST_INSIGHTS: frozenset({"post_id", "metric"}),
    c.IG_CREATE: frozenset(
        {"ig_user_id", "caption", "image_file", "video_file", "media_type", "share_to_feed"}
    ),
    c.IG_PUBLISH: frozenset(
        {"ig_user_id", "creation_id", "max_wait_seconds", "poll_interval_seconds"}
    ),
    c.IG_GET_MEDIA: frozenset({"ig_media_id", "fields"}),
    c.IG_USER_MEDIA: frozenset({"ig_user_id", "limit", "fields"}),
    c.IG_LIMIT: frozenset({"ig_user_id", "fields"}),
    c.IG_INSIGHTS: frozenset({"ig_media_id", "metric", "period"}),
    c.IG_USER_INFO: frozenset({"ig_user_id", "fields"}),
    # Lecturas de ScrapeCreators (ADR-025): sin cursores; nunca van en ``WRITE_TOOLS``.
    c.SC_IG_POSTS: frozenset({"handle", "trim"}),
    c.SC_FB_POSTS: frozenset({"url"}),
    c.SC_TT_VIDEOS: frozenset({"handle", "trim", "region", "sort_by"}),
}

#: Herramientas que ESCRIBEN (no se reintentan nunca).
WRITE_TOOLS: Final[frozenset[str]] = frozenset(
    {c.FB_PHOTO, c.FB_VIDEO, c.FB_REEL, c.IG_CREATE, c.IG_PUBLISH}
)


def check_arguments(slug: str, arguments: Mapping[str, Any]) -> None:
    """Rechaza herramientas obsoletas o desconocidas y claves fuera de la lista blanca."""
    if slug in c.DEPRECATED_TOOLS or slug not in ALLOWED_ARGS:
        raise UnsafeArgumentsError("Herramienta de Composio no permitida.")
    extra = set(arguments) - ALLOWED_ARGS[slug]
    if extra:
        raise UnsafeArgumentsError("Se intentó enviar un argumento no permitido a Composio.")
    for value in arguments.values():
        if isinstance(value, dict) and set(value) - FILE_KEYS:
            raise UnsafeArgumentsError("Objeto de archivo con campos no permitidos.")
        if not isinstance(value, str | int | bool | dict):
            raise UnsafeArgumentsError("Tipo de argumento no permitido.")


def file_object(name: str, mimetype: str, s3key: str) -> dict[str, str]:
    """Objeto de archivo de Composio (NO CONFIRMADO: ``name``/``mimetype``/``s3key``)."""
    return {"name": name, "mimetype": mimetype, "s3key": s3key}


def compose_text(caption: str | None, hashtags: tuple[str, ...]) -> str:
    """Texto final: leyenda + etiquetas (cada una con un solo ``#``)."""
    tags = [f"#{tag.strip().lstrip('#')}" for tag in hashtags if tag.strip().lstrip("#")]
    parts = [(caption or "").strip(), " ".join(tags)]
    return "\n\n".join(p for p in parts if p)


def fb_photo_args(page_id: str, text: str, photo: dict[str, str]) -> dict[str, Any]:
    return {"page_id": page_id, "message": text, "photo": photo, "published": True}


def fb_video_args(page_id: str, text: str, video: dict[str, str]) -> dict[str, Any]:
    return {"page_id": page_id, "video": video, "description": text, "published": True}


def fb_reel_args(page_id: str, text: str, video: dict[str, str]) -> dict[str, Any]:
    return {"page_id": page_id, "video": video, "description": text, "video_state": "PUBLISHED"}


def ig_create_image_args(ig_user_id: str, text: str, image: dict[str, str]) -> dict[str, Any]:
    return {"ig_user_id": ig_user_id, "caption": text, "image_file": image}


def ig_create_reel_args(ig_user_id: str, text: str, video: dict[str, str]) -> dict[str, Any]:
    return {
        "ig_user_id": ig_user_id,
        "caption": text,
        "video_file": video,
        "media_type": "REELS",
        "share_to_feed": True,
    }


def ig_publish_args(ig_user_id: str, creation_id: str, *, video: bool) -> dict[str, Any]:
    wait = c.IG_PUBLISH_WAIT_VIDEO if video else c.IG_PUBLISH_WAIT_IMAGE
    return {"ig_user_id": ig_user_id, "creation_id": creation_id, "max_wait_seconds": wait}


# --- lectura de respuestas (la forma de ``data`` NO está documentada: búsqueda tolerante) ---------
def find_value(data: Any, keys: tuple[str, ...], *, depth: int = 6) -> Any:
    """Primer valor de alguna de ``keys`` (en ese orden de prioridad) dentro de ``data``."""
    for key in keys:
        found = _find_key(data, key, depth)
        if found is not None:
            return found
    return None


def _find_key(data: Any, key: str, depth: int) -> Any:
    if depth < 0:
        return None
    if isinstance(data, dict):
        if key in data and data[key] not in (None, "", [], {}):
            return data[key]
        for value in data.values():
            found = _find_key(value, key, depth - 1)
            if found is not None:
                return found
    elif isinstance(data, list):
        for item in data[:50]:
            found = _find_key(item, key, depth - 1)
            if found is not None:
                return found
    return None


def find_str(data: Any, keys: tuple[str, ...]) -> str | None:
    value = find_value(data, keys)
    if isinstance(value, str | int) and not isinstance(value, bool) and str(value).strip():
        return str(value).strip()
    return None


def dict_items(data: Any, *, depth: int = 5) -> list[dict[str, Any]]:
    """Diccionarios con ``id`` dentro de las listas de una respuesta (forma no documentada)."""
    found: list[dict[str, Any]] = []
    if depth < 0:
        return found
    if isinstance(data, dict):
        for value in data.values():
            found.extend(dict_items(value, depth=depth - 1))
    elif isinstance(data, list):
        for item in data[:50]:
            if isinstance(item, dict) and "id" in item:
                found.append(item)
            else:
                found.extend(dict_items(item, depth=depth - 1))
    return found
