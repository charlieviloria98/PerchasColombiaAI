"""Autenticador sin usuario ni contraseña: token de arranque -> cookie de sesión (ADR-016, C-01).

Flujo:
1. Al arrancar, el backend genera un *token de arranque* de 256 bits (``BootstrapTokenStore``).
2. Se entrega al lanzador por un archivo con ACL solo del usuario actual (``bootstrap_delivery``).
3. El lanzador abre ``/bootstrap?t=<token>``; el endpoint lo canjea UNA sola vez (caduca a los
   120 s) por una cookie de sesión ``HttpOnly; SameSite=Strict``.
4. El token CSRF queda ligado a la sesión: HMAC(clave del proceso, id de sesión).

Todo vive en memoria: al reiniciar el backend caducan token y sesiones. Solo se guardan
huellas SHA-256 (nunca el valor del token ni el de la sesión).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final

from app.core.clock import Clock, SystemClock

SESSION_COOKIE_NAME: Final[str] = "perchas_session"
BOOTSTRAP_TTL: Final[timedelta] = timedelta(seconds=120)
BOOTSTRAP_MAX_FAILURES: Final[int] = 5
SESSION_IDLE_TTL: Final[timedelta] = timedelta(hours=8)
SESSION_ABSOLUTE_TTL: Final[timedelta] = timedelta(hours=24)
MAX_SESSIONS: Final[int] = 20


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


class BootstrapTokenStore:
    """Token de arranque de un solo uso y caducidad corta. Un único token vigente a la vez."""

    def __init__(
        self,
        clock: Clock | None = None,
        *,
        ttl: timedelta = BOOTSTRAP_TTL,
        max_failures: int = BOOTSTRAP_MAX_FAILURES,
    ) -> None:
        self._clock: Clock = clock or SystemClock()
        self._ttl = ttl
        self._max_failures = max_failures
        self._lock = threading.Lock()
        self._digest: str | None = None
        self._expires_at: datetime | None = None
        self._failures = 0

    def issue(self) -> str:
        """Genera un token nuevo (256 bits) e invalida el anterior."""
        token = secrets.token_urlsafe(32)
        with self._lock:
            self._digest = _digest(token)
            self._expires_at = self._clock.now() + self._ttl
            self._failures = 0
        return token

    def _burn(self) -> None:
        self._digest = None
        self._expires_at = None

    def redeem(self, candidate: str | None) -> bool:
        """Canjea el token. Devuelve True solo la primera vez y si no ha caducado."""
        with self._lock:
            if self._digest is None or self._expires_at is None:
                return False
            if self._clock.now() >= self._expires_at:
                self._burn()
                return False
            if not candidate or not hmac.compare_digest(self._digest, _digest(candidate)):
                self._failures += 1
                if self._failures >= self._max_failures:
                    self._burn()  # demasiados intentos: se quema el token
                return False
            self._burn()  # un solo uso
            return True


@dataclass
class _Session:
    created_at: datetime
    last_seen: datetime


class SessionStore:
    """Sesiones en memoria, con caducidad por inactividad y absoluta."""

    def __init__(
        self,
        csrf_key: str,
        clock: Clock | None = None,
        *,
        idle_ttl: timedelta = SESSION_IDLE_TTL,
        absolute_ttl: timedelta = SESSION_ABSOLUTE_TTL,
        max_sessions: int = MAX_SESSIONS,
    ) -> None:
        self._csrf_key = csrf_key.encode("utf-8")
        self._clock: Clock = clock or SystemClock()
        self._idle_ttl = idle_ttl
        self._absolute_ttl = absolute_ttl
        self._max_sessions = max_sessions
        self._lock = threading.Lock()
        self._sessions: dict[str, _Session] = {}

    @property
    def max_age_seconds(self) -> int:
        """Vida máxima de la cookie en el navegador."""
        return int(self._absolute_ttl.total_seconds())

    def create(self) -> str:
        """Crea una sesión y devuelve su identificador (el valor de la cookie)."""
        session_id = secrets.token_urlsafe(32)
        now = self._clock.now()
        with self._lock:
            self._purge(now)
            while len(self._sessions) >= self._max_sessions:
                oldest = min(self._sessions, key=lambda k: self._sessions[k].created_at)
                del self._sessions[oldest]
            self._sessions[_digest(session_id)] = _Session(created_at=now, last_seen=now)
        return session_id

    def _purge(self, now: datetime) -> None:
        for key, session in list(self._sessions.items()):
            if self._expired(session, now):
                del self._sessions[key]

    def _expired(self, session: _Session, now: datetime) -> bool:
        return (
            now - session.last_seen >= self._idle_ttl
            or now - session.created_at >= self._absolute_ttl
        )

    def validate(self, session_id: str | None) -> bool:
        """True si la sesión existe y no ha caducado (renueva la inactividad)."""
        if not session_id:
            return False
        now = self._clock.now()
        key = _digest(session_id)
        with self._lock:
            session = self._sessions.get(key)
            if session is None:
                return False
            if self._expired(session, now):
                del self._sessions[key]
                return False
            session.last_seen = now
            return True

    def revoke_all(self) -> None:
        with self._lock:
            self._sessions.clear()

    def csrf_token_for(self, session_id: str) -> str:
        """Token CSRF ligado a la sesión: HMAC-SHA256(clave del proceso, id de sesión)."""
        mac = hmac.new(self._csrf_key, session_id.encode("utf-8"), hashlib.sha256).digest()
        return base64.urlsafe_b64encode(mac).rstrip(b"=").decode("ascii")

    def csrf_matches(self, session_id: str, candidate: str) -> bool:
        expected = self.csrf_token_for(session_id)
        return hmac.compare_digest(expected.encode("utf-8"), candidate.encode("utf-8"))

    @staticmethod
    def public_id(session_id: str) -> str:
        """Identificador seguro para auditoría (derivado; nunca la cookie)."""
        return _digest(session_id)[:16]
