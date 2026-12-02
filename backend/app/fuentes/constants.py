"""Constantes de «Fuentes autorizadas» (ADR-025). Este archivo no importa nada del proyecto."""

from __future__ import annotations

from typing import Final

#: Carpeta de primer nivel en Drive; NO es contenido (``services/drive_tree.py`` la excluye).
FUENTES_FOLDER: Final[str] = "Fuentes autorizadas"
ACTOR: Final[str] = "fuentes"

# --- Redes de origen y destino ---------------------------------------------------------------
SOURCE_NETWORKS: Final[tuple[str, ...]] = ("INSTAGRAM", "FACEBOOK", "TIKTOK")
DEST_NETWORKS: Final[tuple[str, ...]] = ("INSTAGRAM", "FACEBOOK", "TIKTOK", "WHATSAPP")
DEFAULT_DEST_NETWORKS: Final[tuple[str, ...]] = ("INSTAGRAM", "FACEBOOK")
CATEGORIES: Final[tuple[str, ...]] = ("bordados", "estampados", "dotaciones", "camisas_polos")

# --- Alta y declaración ----------------------------------------------------------------------
DECLARATION_VERSION: Final[str] = "v1"
MAX_FUENTES: Final[int] = 20
MAX_IMPORT_DAYS: Final[int] = 30

# --- Acciones con código F7-04 -----------------------------------------------------------------
ACTION_REGISTER: Final[str] = "registrar_fuente"
ACTION_RAISE_BUDGET: Final[str] = "subir_presupuesto_fuentes"

# --- Estados -----------------------------------------------------------------------------------
SOURCE_ACTIVE: Final[str] = "ACTIVA"
SOURCE_PAUSED: Final[str] = "PAUSADA"
SOURCE_DELETED: Final[str] = "ELIMINADA"
SOURCE_STATES: Final[tuple[str, ...]] = (SOURCE_ACTIVE, SOURCE_PAUSED, SOURCE_DELETED)

PUB_DETECTED: Final[str] = "DETECTADA"
PUB_OLD: Final[str] = "ANTERIOR"
PUB_DOWNLOADED: Final[str] = "DESCARGADA"
PUB_IN_DRIVE: Final[str] = "EN_DRIVE"
PUB_TEXT_READY: Final[str] = "TEXTO_LISTO"
PUB_QUEUED: Final[str] = "EN_COLA"
PUB_DISCARDED: Final[str] = "DESCARTADA"
PUB_ERROR: Final[str] = "ERROR"
PUB_STATES: Final[tuple[str, ...]] = (
    PUB_DETECTED,
    PUB_OLD,
    PUB_DOWNLOADED,
    PUB_IN_DRIVE,
    PUB_TEXT_READY,
    PUB_QUEUED,
    PUB_DISCARDED,
    PUB_ERROR,
)
PUB_TYPES: Final[tuple[str, ...]] = ("IMAGEN", "VIDEO", "CARRUSEL")

READ_PROGRAMMED: Final[str] = "PROGRAMADA"
READ_MANUAL: Final[str] = "MANUAL"
READ_RESULTS: Final[tuple[str, ...]] = ("RESERVADA", "OK", "ERROR", "SIN_CONEXION")

# --- Configuración (``settings["fuentes.config"]``) --------------------------------------------
KEY_CONFIG: Final[str] = "fuentes.config"
KEY_NOTICE_PREFIX: Final[str] = "fuentes.aviso."
TOOLKIT_SLUG: Final[str] = "scrapecreators"

# --- Lectura -----------------------------------------------------------------------------------
LIST_MAX_RESPONSE_BYTES: Final[int] = 8 * 1024 * 1024
LIST_TIMEOUT: Final[float] = 60.0
TIKTOK_REGION: Final[str] = "CO"
JOB_DAILY_ID: Final[str] = "fuentes-lectura-diaria"
JOB_NOW_PREFIX: Final[str] = "fuentes-leer-ahora-"
MANUAL_MIN_HOURS: Final[int] = 6
MANUAL_MAX_PER_DAY: Final[int] = 5
CONNECTION_CACHE_SECONDS: Final[int] = 600
CONNECTION_MIN_INTERVAL_SECONDS: Final[int] = 30
BUDGET_WARN_RATIO: Final[float] = 0.8
MAX_ERRORS_BEFORE_PAUSE: Final[int] = 3
MAX_PIECE_ATTEMPTS: Final[int] = 3
DETECTED_EXPIRY_DAYS: Final[int] = 7
SOURCE_TEXT_MAX_CHARS: Final[int] = 1000
SOURCE_TEXT_TO_AI_CHARS: Final[int] = 500
SOURCE_TEXT_KEEP_DAYS: Final[int] = 30

# --- Descargas ---------------------------------------------------------------------------------
CDN_SUFFIXES: Final[tuple[str, ...]] = (
    ".cdninstagram.com",
    ".fbcdn.net",
    ".tiktokcdn.com",
    ".tiktokcdn-us.com",
    ".tiktokcdn-eu.com",
    ".tiktokv.com",
    ".ibyteimg.com",
)
DOWNLOAD_TIMEOUT: Final[float] = 120.0
#: Sin redirecciones hasta el piloto (M1): un CDN legítimo responde directo.
DOWNLOAD_MAX_REDIRECTS: Final[int] = 0
MAX_IMAGE_BYTES: Final[int] = 30 * 1024 * 1024
MAX_VIDEO_BYTES: Final[int] = 100 * 1024 * 1024
DOWNLOAD_USER_AGENT: Final[str] = "Mozilla/5.0 (compatible; navegador)"

# --- Programación de piezas --------------------------------------------------------------------
SLOT_OFFSET_MINUTES: Final[int] = 90
MIN_LEAD_HOURS_DEFAULT: Final[int] = 12
EXTRA_ORIGIN: Final[str] = "fuente_autorizada"
