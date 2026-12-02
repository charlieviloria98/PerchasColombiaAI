"""Constantes de la integración con Composio: hosts, herramientas, claves y límites."""

from __future__ import annotations

import re
from datetime import timedelta
from typing import Final

# --- Red (lista blanca de core/http.py) ---------------------------------------------------------
API_HOST: Final[str] = "backend.composio.dev"
BASE_URL: Final[str] = f"https://{API_HOST}/api/v3.1"
COMPOSIO_HOSTS: Final[frozenset[str]] = frozenset({API_HOST})

#: Almacenamiento con URL prefirmada para ``/files/upload/request``. El host exacto cambia en
#: cada respuesta (informe: S3, Azure o R2), así que se valida por SUFIJO de proveedor conocido.
#: Se usa solo en el cliente de subida, que NUNCA recibe la clave de Composio.
STORAGE_HOST_SUFFIXES: Final[tuple[str, ...]] = (
    ".amazonaws.com",
    ".r2.cloudflarestorage.com",
    ".blob.core.windows.net",
)

#: F-09: además del sufijo, el host de la URL prefirmada debe tener la FORMA EXACTA de un host de
#: almacenamiento de cada proveedor (no vale cualquier ``algo.amazonaws.com``):
#: S3 (``bucket.s3.region.amazonaws.com`` o ``s3.region.amazonaws.com``), R2
#: (``[bucket.]<cuenta de 32 hex>.r2.cloudflarestorage.com``) y Azure
#: (``cuenta.blob.core.windows.net``). Fijar el bucket concreto queda para el piloto P-23.
STORAGE_HOST_PATTERNS: Final[tuple[re.Pattern[str], ...]] = (
    re.compile(
        r"^(?:[a-z0-9][a-z0-9.\-]{1,61}[a-z0-9]\.)?s3[.\-](?:dualstack\.)?"
        r"(?:[a-z]{2}(?:-[a-z]+)+-\d\.)?amazonaws\.com$"
    ),
    re.compile(
        r"^(?:[a-z0-9][a-z0-9\-]{1,61}[a-z0-9]\.)?[0-9a-f]{32}\.r2\.cloudflarestorage\.com$"
    ),
    re.compile(r"^[a-z0-9]{3,24}\.blob\.core\.windows\.net$"),
)


def is_allowed_storage_host(host: str) -> bool:
    """``True`` solo si ``host`` tiene la forma exacta de un host de almacenamiento conocido."""
    clean = host.strip().lower().rstrip(".")
    return any(p.fullmatch(clean) for p in STORAGE_HOST_PATTERNS)


# --- Versión de las herramientas (fijada con fecha; configurable en ``settings``) ---------------
#: Ejemplo del informe (docs de Composio). NO CONFIRMADO que sea la versión vigente de los
#: toolkits de Instagram y Facebook: el dueño/soporte puede ajustarla sin tocar código.
DEFAULT_TOOLKIT_VERSION: Final[str] = "20250909_00"

#: Versión fijada POR TOOLKIT, comprobada contra Composio el 2026-11-28: todas las herramientas
#: que usa la app existen en estas versiones. ``20250909_00`` ya no las tiene (404
#: ``Tool_ToolNotFound``). Se usa cuando el dueño no configuró otra versión en ``settings``.
TOOLKIT_VERSIONS: Final[dict[str, str]] = {
    "FACEBOOK_": "20261116_01",
    "INSTAGRAM_": "20261125_00",
    # ScrapeCreators (módulo Fuentes autorizadas, ADR-025): versión confirmada el 2026-12-01.
    "SCRAPECREATORS_": "20261113_00",
}

#: Prefijos cuya versión SIEMPRE es la fijada: la versión configurada en ``composio.config`` es de
#: Facebook/Instagram y daría 404 en ScrapeCreators.
LOCKED_TOOLKIT_PREFIXES: Final[tuple[str, ...]] = ("SCRAPECREATORS_",)


def pinned_version_for(slug: str, configured: str) -> str:
    """Versión a enviar para ``slug``: la configurada por el dueño o, si es la de fábrica, la fijada
    para su toolkit."""
    for locked in LOCKED_TOOLKIT_PREFIXES:
        if slug.startswith(locked):
            return TOOLKIT_VERSIONS[locked]
    if configured != DEFAULT_TOOLKIT_VERSION:
        return configured
    for prefix, version in TOOLKIT_VERSIONS.items():
        if slug.startswith(prefix):
            return version
    return configured


# --- Secretos y claves de ``settings`` ----------------------------------------------------------
SECRET_API_KEY: Final[str] = "composio.api_key"  # noqa: S105 - nombre, no valor
KEY_ACCOUNTS: Final[str] = "composio.accounts"
KEY_CONFIG: Final[str] = "composio.config"
KEY_PUB_PREFIX: Final[str] = "composio.pub."
KEY_ASSISTED_PREFIX: Final[str] = "assisted.pkg."

# --- Herramientas (slugs) -----------------------------------------------------------------------
FB_PHOTO: Final[str] = "FACEBOOK_CREATE_PHOTO_POST"
FB_VIDEO: Final[str] = "FACEBOOK_CREATE_VIDEO_POST"
FB_REEL: Final[str] = "FACEBOOK_PUBLISH_PAGE_REEL"
FB_GET_POST: Final[str] = "FACEBOOK_GET_POST"
FB_PAGE_POSTS: Final[str] = "FACEBOOK_GET_PAGE_POSTS"
FB_LIST_PAGES: Final[str] = "FACEBOOK_LIST_MANAGED_PAGES"
FB_POST_INSIGHTS: Final[str] = "FACEBOOK_GET_POST_INSIGHTS"
IG_CREATE: Final[str] = "INSTAGRAM_POST_IG_USER_MEDIA"
IG_PUBLISH: Final[str] = "INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH"
IG_GET_MEDIA: Final[str] = "INSTAGRAM_GET_IG_MEDIA"
IG_USER_MEDIA: Final[str] = "INSTAGRAM_GET_IG_USER_MEDIA"
IG_LIMIT: Final[str] = "INSTAGRAM_GET_IG_USER_CONTENT_PUBLISHING_LIMIT"
IG_INSIGHTS: Final[str] = "INSTAGRAM_GET_IG_MEDIA_INSIGHTS"
IG_USER_INFO: Final[str] = "INSTAGRAM_GET_USER_INFO"
#: Lecturas de ScrapeCreators (Fuentes autorizadas, ADR-025): solo lectura de datos públicos.
SC_IG_POSTS: Final[str] = "SCRAPECREATORS_LIST_INSTAGRAM_USER_POSTS"
SC_FB_POSTS: Final[str] = "SCRAPECREATORS_LIST_FACEBOOK_PROFILE_POSTS"
SC_TT_VIDEOS: Final[str] = "SCRAPECREATORS_LIST_TIKTOK_PROFILE_VIDEOS"

#: Herramientas obsoletas según el informe: no se usan nunca.
DEPRECATED_TOOLS: Final[frozenset[str]] = frozenset(
    {
        "INSTAGRAM_CREATE_MEDIA_CONTAINER",
        "INSTAGRAM_CREATE_POST",
        "INSTAGRAM_GET_POST_STATUS",
        "INSTAGRAM_GET_POST_INSIGHTS",
        "INSTAGRAM_GET_USER_MEDIA",
        "FACEBOOK_UPLOAD_PHOTO",
    }
)

# --- Tiempos y límites --------------------------------------------------------------------------
READ_TIMEOUT: Final[float] = 20.0
WRITE_TIMEOUT: Final[float] = 90.0
VIDEO_PUBLISH_TIMEOUT: Final[float] = 330.0
UPLOAD_TIMEOUT: Final[float] = 300.0
MAX_UPLOAD_BYTES: Final[int] = 100 * 1024 * 1024
MAX_RESPONSE_BYTES: Final[int] = 2 * 1024 * 1024
READ_ATTEMPTS: Final[int] = 3
MAX_BACKOFF_SECONDS: Final[float] = 16.0
MAX_RETRY_AFTER_SECONDS: Final[float] = 3600.0
#: Los contenedores de Instagram caducan en menos de 24 h: se usa un margen.
CONTAINER_TTL: Final[timedelta] = timedelta(hours=23)
#: Tras un envío dudoso, los logs de Composio pueden tardar en aparecer.
LOG_LAG_GRACE: Final[timedelta] = timedelta(minutes=5)
LOG_WINDOW_SKEW: Final[timedelta] = timedelta(minutes=2)
#: Como mucho DOS envíos de escritura por publicación (el original y un reintento confirmado).
MAX_WRITE_ATTEMPTS: Final[int] = 2
#: Comprobaciones sin respuesta antes de avisar al dueño.
NOTIFY_AFTER_UNKNOWN_CHECKS: Final[int] = 3
IG_PUBLISH_WAIT_IMAGE: Final[int] = 60
IG_PUBLISH_WAIT_VIDEO: Final[int] = 300
