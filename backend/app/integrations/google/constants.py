"""Constantes de la integración con Google: hosts, scopes (lista blanca), claves y límites."""

from __future__ import annotations

from typing import Final

# --- Red (F1-14, T-33): lista blanca exacta de hosts de la API --------------------------------
OAUTH_AUTH_HOST: Final[str] = "accounts.google.com"
OAUTH_TOKEN_HOST: Final[str] = "oauth2.googleapis.com"  # noqa: S105 - host, no secreto
API_HOST: Final[str] = "www.googleapis.com"
#: Miniaturas de Drive (``thumbnailLink``). Cliente aparte, solo para ese host (ver docs).
THUMBNAIL_HOSTS: Final[frozenset[str]] = frozenset({"lh3.googleusercontent.com"})
GOOGLE_API_HOSTS: Final[frozenset[str]] = frozenset({OAUTH_TOKEN_HOST, OAUTH_AUTH_HOST, API_HOST})

AUTH_URL: Final[str] = f"https://{OAUTH_AUTH_HOST}/o/oauth2/v2/auth"
TOKEN_ENDPOINT: Final[str] = f"https://{OAUTH_TOKEN_HOST}/token"
REVOKE_ENDPOINT: Final[str] = f"https://{OAUTH_TOKEN_HOST}/revoke"
DRIVE_BASE: Final[str] = f"https://{API_HOST}/drive/v3"
CALENDAR_BASE: Final[str] = f"https://{API_HOST}/calendar/v3"

# --- Scopes (T-20, F3-02): lista blanca EN CÓDIGO; nunca ``drive`` ni ``calendar`` -------------
SCOPE_DRIVE_READONLY: Final[str] = "https://www.googleapis.com/auth/drive.readonly"
SCOPE_DRIVE_FILE: Final[str] = "https://www.googleapis.com/auth/drive.file"
SCOPE_CALENDAR_APP: Final[str] = "https://www.googleapis.com/auth/calendar.app.created"
ALLOWED_SCOPES: Final[frozenset[str]] = frozenset(
    {SCOPE_DRIVE_READONLY, SCOPE_DRIVE_FILE, SCOPE_CALENDAR_APP}
)
BASE_SCOPES: Final[tuple[str, ...]] = (SCOPE_DRIVE_READONLY, SCOPE_DRIVE_FILE)

# --- Nombres de secretos (el valor solo vive en el SecretStore) --------------------------------
SECRET_CLIENT_ID: Final[str] = "google.client_id"  # noqa: S105 - nombre, no valor
SECRET_CLIENT_SECRET: Final[str] = "google.client_secret"  # noqa: S105 - nombre, no valor
SECRET_REFRESH_TOKEN: Final[str] = "google.refresh_token"  # noqa: S105 - nombre, no valor

# --- Claves de la tabla ``settings`` (JSON) ----------------------------------------------------
KEY_CONNECTION: Final[str] = "google.connection"
KEY_DRIVE_ROOT: Final[str] = "google.drive.root"
KEY_DRIVE_FOLDERS: Final[str] = "google.drive.folders"
KEY_DRIVE_FILE_INDEX: Final[str] = "google.drive.file_index"
KEY_DRIVE_SYNC: Final[str] = "google.drive.sync"
KEY_CATEGORY_MAP: Final[str] = "google.drive.category_map"
KEY_CAMPAIGN_FOLDERS: Final[str] = "google.drive.campaign_folders"
KEY_MASTER_DOC: Final[str] = "google.master_doc"
KEY_CALENDAR: Final[str] = "google.calendar"

# --- OAuth ---------------------------------------------------------------------------------------
STATE_TTL_SECONDS: Final[int] = 600  # 10 min (T-19)
STATE_MAX_PENDING: Final[int] = 20
CALLBACK_PATH: Final[str] = "/api/oauth/google/callback"
ACCESS_TOKEN_SAFETY_SECONDS: Final[int] = 90

# --- Drive ---------------------------------------------------------------------------------------
FOLDER_MIME: Final[str] = "application/vnd.google-apps.folder"
SHORTCUT_MIME: Final[str] = "application/vnd.google-apps.shortcut"
DOC_MIME: Final[str] = "application/vnd.google-apps.document"

IMAGE_MIMES: Final[dict[str, str]] = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
}
VIDEO_MIMES: Final[dict[str, str]] = {
    "video/mp4": "mp4",
    "video/quicktime": "mov",
}

MAX_ATTEMPTS: Final[int] = 5
MAX_BACKOFF_SECONDS: Final[float] = 32.0
RATE_LIMIT_REASONS: Final[frozenset[str]] = frozenset(
    {
        "ratelimitexceeded",
        "userratelimitexceeded",
        "sharingratelimitexceeded",
        "quotaexceeded",
        "dailylimitexceeded",
    }
)
DOWNLOAD_CHUNK_BYTES: Final[int] = 8 * 1024 * 1024
MAX_FILES_PER_CYCLE: Final[int] = 20_000
LIST_PAGE_SIZE: Final[int] = 200

FILE_FIELDS: Final[str] = (
    "id,name,mimeType,md5Checksum,size,modifiedTime,parents,trashed,"
    "imageMediaMetadata(width,height),videoMediaMetadata(width,height,durationMillis),"
    "shortcutDetails(targetId)"
)

# --- Documento maestro ----------------------------------------------------------------------------
MASTER_DOC_MAX_BYTES: Final[int] = 200_000  # 200 kB de texto (T-36)
EXPORT_HARD_CAP_BYTES: Final[int] = 10 * 1024 * 1024  # límite de Google para files.export

# --- Miniaturas ------------------------------------------------------------------------
THUMBNAIL_TTL_SECONDS: Final[int] = 6 * 3600
THUMBNAIL_MAX_BYTES: Final[int] = 2 * 1024 * 1024

# --- Calendar --------------------------------------------------------------------------
CALENDAR_SUMMARY: Final[str] = "Perchas – Publicaciones"
