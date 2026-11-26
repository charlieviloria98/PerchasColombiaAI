"""Disyuntor (circuit breaker) por plataforma (T-41, F2-03).

Se dispara cuando:

* ya hubo 5 intentos de publicación en los últimos 60 min y se pide un sexto, o
* hay 3 fallos seguidos (no cuentan los rate limits: la red pidió esperar, no falló).

Al dispararse pausa SOLO esa plataforma (persistente), crea una notificación crítica y un error
legible, y lo audita. Reanudar exige la confirmación del propietario (``POST /resume``).
El estado vive en la tabla ``settings`` (clave ``automation.breakers``): sobrevive a reinicios.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session, sessionmaker

from app.automation.constants import (
    ACTOR_ENGINE,
    BREAKER_CONSECUTIVE_FAILURES,
    BREAKER_MAX_ATTEMPTS_PER_HOUR,
    BREAKER_WINDOW,
    KEY_BREAKERS,
)
from app.automation.db import read_session, write_session
from app.automation.pause import PauseController, parse_iso
from app.core.clock import Clock
from app.models.config_models import Setting
from app.models.enums import NotificationLevel, Platform
from app.services.error_log_service import record_error
from app.services.notification_service import create_notification


class BreakerEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    consecutive_failures: int = 0
    attempts: list[str] = Field(default_factory=list)
    tripped_at: str | None = None
    reason: str = ""


BreakerState = dict[str, BreakerEntry]


@dataclass(frozen=True)
class BreakerDecision:
    allowed: bool
    reason: str = ""


class CircuitBreaker:
    def __init__(
        self,
        factory: sessionmaker[Session],
        clock: Clock,
        pause: PauseController,
        audit_key_provider: Callable[[], bytes | None] = lambda: None,
    ) -> None:
        self._factory = factory
        self._clock = clock
        self._pause = pause
        self._audit_key = audit_key_provider  # reservado para auditar con la misma clave

    # ------------------------------------------------------------------ persistencia
    @staticmethod
    def _load(session: Session) -> BreakerState:
        row = session.get(Setting, KEY_BREAKERS)
        raw: Any = row.value if row is not None and isinstance(row.value, dict) else {}
        state: BreakerState = {}
        for name, value in raw.items():
            try:
                state[name] = BreakerEntry.model_validate(value)
            except ValueError:
                state[name] = BreakerEntry()
        return state

    @staticmethod
    def _save(session: Session, state: BreakerState) -> None:
        value = {name: entry.model_dump(mode="json") for name, entry in state.items()}
        row = session.get(Setting, KEY_BREAKERS)
        if row is None:
            session.add(
                Setting(key=KEY_BREAKERS, value=value, description="Estado de los disyuntores")
            )
        else:
            row.value = value

    # ------------------------------------------------------------------ API
    def before_attempt(self, platform: Platform) -> BreakerDecision:
        """Registra un intento de publicación o dispara el disyuntor si ya hubo demasiados."""
        now = self._clock.now()
        with write_session(self._factory) as session:
            state = self._load(session)
            entry = state.setdefault(platform.value, BreakerEntry())
            recent = [
                a
                for a in entry.attempts
                if (parsed := parse_iso(a)) is not None and now - parsed < BREAKER_WINDOW
            ]
            if len(recent) >= BREAKER_MAX_ATTEMPTS_PER_HOUR:
                entry.attempts = recent
                reason = (
                    f"más de {BREAKER_MAX_ATTEMPTS_PER_HOUR} intentos de publicación en 60 minutos"
                )
                self._trip(session, state, platform, reason, now)
                return BreakerDecision(False, reason)
            recent.append(now.isoformat())
            entry.attempts = recent
            self._save(session, state)
        return BreakerDecision(True)

    def record_success(self, platform: Platform) -> None:
        with write_session(self._factory) as session:
            state = self._load(session)
            entry = state.setdefault(platform.value, BreakerEntry())
            entry.consecutive_failures = 0
            self._save(session, state)

    def record_failure(self, platform: Platform) -> bool:
        """Cuenta un fallo. Devuelve True si el disyuntor se disparó con este fallo."""
        now = self._clock.now()
        with write_session(self._factory) as session:
            state = self._load(session)
            entry = state.setdefault(platform.value, BreakerEntry())
            entry.consecutive_failures += 1
            if entry.consecutive_failures >= BREAKER_CONSECUTIVE_FAILURES:
                reason = f"{entry.consecutive_failures} fallos seguidos de publicación"
                self._trip(session, state, platform, reason, now)
                return True
            self._save(session, state)
        return False

    def reset(self, platform: Platform | None = None) -> None:
        """Limpia contadores (al reanudar con confirmación)."""
        with write_session(self._factory) as session:
            state = self._load(session)
            if platform is None:
                state = {}
            else:
                state.pop(platform.value, None)
            self._save(session, state)

    def is_tripped(self, platform: Platform) -> bool:
        try:
            with read_session(self._factory) as session:
                entry = self._load(session).get(platform.value)
                return bool(entry and entry.tripped_at)
        except Exception:
            return True  # fallo seguro

    # ------------------------------------------------------------------ interno
    def _trip(
        self,
        session: Session,
        state: BreakerState,
        platform: Platform,
        reason: str,
        now: datetime,
    ) -> None:
        entry = state[platform.value]
        entry.tripped_at = now.isoformat()
        entry.reason = reason
        entry.consecutive_failures = 0
        self._save(session, state)
        self._pause.apply_pause(
            session,
            reason=f"disyuntor: {reason}",
            platform=platform,
            actor=ACTOR_ENGINE,
            automatic=True,
        )
        create_notification(
            session,
            self._clock,
            level=NotificationLevel.CRITICA,
            title=f"Publicación en {platform.value} pausada automáticamente",
            message=(
                f"Se pausó {platform.value} porque hubo {reason}. Revise la conexión de la red y "
                "reanude la publicación desde el panel cuando esté listo."
            ),
            entity_type="platform",
            entity_id=platform.value,
        )
        record_error(
            session,
            self._clock,
            source="disyuntor",
            code="disyuntor_activado",
            que_paso=f"Se pausó la publicación en {platform.value} por seguridad: {reason}.",
            que_hacer=(
                "Revise que la cuenta esté conectada y que la red funcione. Cuando esté seguro, "
                "reanude la automatización desde el panel."
            ),
            gravedad="alta",
        )
