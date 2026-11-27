"""Constantes del motor de automatización.

Los LÍMITES DUROS (T-41, F2-02) viven en el código: la configuración de la BD solo puede
bajarlos, nunca superarlos. Cambiarlos exige un commit y un ADR, no un ajuste del panel.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Final

# --- Límites duros (F2-02) ---------------------------------------------------------------
HARD_MAX_CONTENTS_PER_DAY: Final[int] = 4  # contenidos originales por día local (Bogotá)
HARD_MAX_PER_PLATFORM_24H: Final[int] = 3  # publicaciones por plataforma en 24 h móviles
HARD_MIN_SEPARATION: Final[timedelta] = timedelta(minutes=60)  # misma plataforma
HARD_MAX_OVERDUE_AT_START: Final[int] = 1  # atrasadas por plataforma al arrancar

# --- Disyuntor (F2-03) -------------------------------------------------------------------
BREAKER_MAX_ATTEMPTS_PER_HOUR: Final[int] = 5  # el sexto intento en 60 min dispara el disyuntor
BREAKER_WINDOW: Final[timedelta] = timedelta(minutes=60)
BREAKER_CONSECUTIVE_FAILURES: Final[int] = 3
CLOCK_JUMP_THRESHOLD: Final[timedelta] = timedelta(hours=6)
CLOCK_BACKWARD_TOLERANCE: Final[timedelta] = timedelta(minutes=10)

# --- Cola y reintentos --------------------------------------------------------------------
LOCK_LEASE: Final[timedelta] = timedelta(minutes=5)
DEFAULT_MAX_ATTEMPTS: Final[int] = 3
MAX_VERIFY_ATTEMPTS: Final[int] = (
    5  # comprobaciones de estado sin respuesta antes de pedir revisión
)
MAX_RATE_LIMIT_HITS: Final[int] = 8
MAX_RESCHEDULES: Final[int] = 20
BACKOFF_BASE_SECONDS: Final[float] = 30.0
BACKOFF_CAP_SECONDS: Final[float] = 3600.0
RATE_LIMIT_MIN_SECONDS: Final[float] = 5.0
RATE_LIMIT_MAX_SECONDS: Final[float] = 6 * 3600.0
PAUSE_RECHECK: Final[timedelta] = timedelta(minutes=1)

# --- Recuperación (sección 12) ------------------------------------------------------------
OVERDUE_GRACE: Final[timedelta] = timedelta(minutes=10)  # menos que esto no es "vencida"
STALE_AFTER: Final[timedelta] = timedelta(hours=48)  # más atrasada que esto: ya no tiene sentido
RECOVERY_HORIZON_DAYS: Final[int] = 7
RECOVERY_START_DELAY: Final[timedelta] = timedelta(minutes=1)

# --- Planificación ------------------------------------------------------------------------
WORKER_TICK_SECONDS: Final[int] = 15
SLOT_MISFIRE_GRACE_SECONDS: Final[int] = 600

# --- Claves de la tabla settings que usa el motor (NO están en SETTINGS_REGISTRY: el panel
# --- no puede escribirlas con PUT /api/settings/{clave}) ---------------------------------
KEY_PAUSE: Final[str] = "automation.pause"
KEY_BREAKERS: Final[str] = "automation.breakers"
KEY_HEARTBEAT: Final[str] = "automation.heartbeat"

#: Setting del dueño (ADR-021): ``true`` por defecto; solo se desactiva con el código de F7-04.
SETTING_APPROVAL: Final[str] = "aprobacion_por_publicacion"
APPROVAL_OMIT_REASON: Final[str] = "sin aprobación del dueño"

SENTINEL_NAME: Final[str] = "PAUSA"
ACTOR_ENGINE: Final[str] = "motor"
