"""Clasificación de errores y reintentos con backoff exponencial + jitter (con tope)."""

from __future__ import annotations

import enum
import random
from collections.abc import Callable
from datetime import timedelta

from app.automation.constants import (
    BACKOFF_BASE_SECONDS,
    BACKOFF_CAP_SECONDS,
    RATE_LIMIT_MAX_SECONDS,
    RATE_LIMIT_MIN_SECONDS,
)
from app.integrations.base import (
    AmbiguousPublishError,
    PermanentPublishError,
    RateLimitedError,
    TransientPublishError,
)


class ErrorClass(enum.StrEnum):
    TRANSITORIO = "TRANSITORIO"
    PERMANENTE = "PERMANENTE"
    AMBIGUO = "AMBIGUO"
    RATE_LIMIT = "RATE_LIMIT"


def classify(exc: BaseException) -> ErrorClass:
    """Clasifica un error de publicación.

    Todo lo desconocido se trata como AMBIGUO: es la clase segura (obliga a comprobar el
    estado remoto antes de reintentar, nunca a ciegas).
    """
    if isinstance(exc, RateLimitedError):
        return ErrorClass.RATE_LIMIT
    if isinstance(exc, PermanentPublishError):
        return ErrorClass.PERMANENTE
    if isinstance(exc, TransientPublishError):
        return ErrorClass.TRANSITORIO
    if isinstance(exc, AmbiguousPublishError):
        return ErrorClass.AMBIGUO
    if isinstance(exc, ConnectionRefusedError):
        return ErrorClass.TRANSITORIO  # no llegó a conectarse: no pudo publicar
    return ErrorClass.AMBIGUO


Jitter = Callable[[], float]
_SYSTEM_RANDOM = random.SystemRandom()


def system_jitter() -> float:
    """Fracción aleatoria en [0, 1)."""
    return _SYSTEM_RANDOM.random()


def backoff_delay(
    attempt: int,
    *,
    jitter: Jitter = system_jitter,
    base: float = BACKOFF_BASE_SECONDS,
    cap: float = BACKOFF_CAP_SECONDS,
) -> timedelta:
    """Espera antes del siguiente intento: ``min(cap, base * 2^(n-1))`` con jitter en [50 %, 100 %].

    ``attempt`` es el número de intentos ya hechos (1 = el primero falló). El jitter evita que
    varios trabajos fallidos reintenten a la vez; el tope evita esperas absurdas.
    """
    exponent = max(0, attempt - 1)
    raw = min(cap, base * (2**exponent))
    return timedelta(seconds=raw * (0.5 + 0.5 * jitter()))


def rate_limit_delay(retry_after_seconds: float, *, jitter: Jitter = system_jitter) -> timedelta:
    """Respeta ``Retry-After`` (acotado) y añade hasta un 10 % de jitter."""
    bounded = min(RATE_LIMIT_MAX_SECONDS, max(RATE_LIMIT_MIN_SECONDS, retry_after_seconds))
    return timedelta(seconds=bounded * (1.0 + 0.1 * jitter()))
