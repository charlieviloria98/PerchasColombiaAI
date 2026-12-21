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
from app.models.accounts import CLIENTE_PERCHAS_ID

SESSION_COOKIE_NAME: Final[str] = "perchas_session"
BOOTSTRAP_TTL: Final[timedelta] = timedelta(seconds=120)
BOOTSTRAP_MAX_FAILURES: Final[int] = 5
#: M-1: IPs distintas con fallos a partir de las cuales el token se quema (fallo seguro).
BOOTSTRAP_MAX_FAILING_CLIENTS: Final[int] = 256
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
        per_client: bool = False,
        max_failing_clients: int = BOOTSTRAP_MAX_FAILING_CLIENTS,
    ) -> None:
        self._clock: Clock = clock or SystemClock()
        self._ttl = ttl
        self._max_failures = max_failures
        self._lock = threading.Lock()
        self._digest: str | None = None
        self._expires_at: datetime | None = None
        self._failures = 0
        #: M-1 (modo servidor): fallos por IP de cliente. Quien agota sus intentos queda
        #: bloqueado, pero el token sigue valiendo para los demás. Si fallan demasiadas IPs
        #: distintas (ataque distribuido) el token se quema igualmente (fallo seguro).
        self._per_client = per_client
        self._max_failing_clients = max_failing_clients
        self._client_failures: dict[str, int] = {}

    def issue(self) -> str:
        """Genera un token nuevo (256 bits) e invalida el anterior."""
        token = secrets.token_urlsafe(32)
        with self._lock:
            self._digest = _digest(token)
            self._expires_at = self._clock.now() + self._ttl
            self._failures = 0
            self._client_failures.clear()
        return token

    def _burn(self) -> None:
        self._digest = None
        self._expires_at = None
        self._client_failures.clear()

    def _redeem_per_client(self, candidate: str | None, client: str) -> bool:
        """M-1: como ``redeem`` pero los intentos fallidos se cuentan por cliente."""
        if self._client_failures.get(client, 0) >= self._max_failures:
            return False  # esta IP agotó sus intentos; ni siquiera se compara
        if not candidate or not hmac.compare_digest(self._digest or "", _digest(candidate)):
            self._client_failures[client] = self._client_failures.get(client, 0) + 1
            if len(self._client_failures) > self._max_failing_clients:
                self._burn()
            return False
        self._burn()  # un solo uso
        return True

    def redeem(self, candidate: str | None, client: str | None = None) -> bool:
        """Canjea el token. Devuelve True solo la primera vez y si no ha caducado.

        ``client`` (IP del cliente) solo se usa si el almacén se creó con ``per_client=True``.
        """
        with self._lock:
            if self._digest is None or self._expires_at is None:
                return False
            if self._clock.now() >= self._expires_at:
                self._burn()
                return False
            if self._per_client:
                return self._redeem_per_client(candidate, client or "")
            if not candidate or not hmac.compare_digest(self._digest, _digest(candidate)):
                self._failures += 1
                if self._failures >= self._max_failures:
                    self._burn()  # demasiados intentos: se quema el token
                return False
            self._burn()  # un solo uso
            return True


ROLE_ADMIN: Final[str] = "admin"
ROLE_CLIENT: Final[str] = "cliente"


@dataclass(frozen=True)
class Identity:
    """Quién es la persona de la sesión (login multicliente, Etapa 1).

    ``user_id`` es ``None`` solo en el acceso de emergencia local (token de arranque), que
    equivale a un administrador sin cuenta de Google.
    """

    user_id: int | None
    correo: str
    nombre: str | None
    rol: str
    cliente_id: int | None = None

    @property
    def is_admin(self) -> bool:
        return self.rol == ROLE_ADMIN


#: Acceso de emergencia local (``Iniciar-Perchas.ps1 -Emergencia``): administrador sin Google.
EMERGENCY_IDENTITY: Final[Identity] = Identity(
    user_id=None, correo="acceso-local", nombre="Acceso de emergencia", rol=ROLE_ADMIN
)


@dataclass
class _Session:
    created_at: datetime
    last_seen: datetime
    #: ``None``: sesión sin identidad (compatibilidad); se trata como acceso de emergencia.
    identity: Identity | None = None
    #: Cliente cuyo panel se está viendo. Para un usuario cliente, siempre el suyo.
    active_client_id: int | None = None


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

    def create(
        self,
        identity: Identity | None = None,
        *,
        active_client_id: int | None = CLIENTE_PERCHAS_ID,
    ) -> str:
        """Crea una sesión y devuelve su identificador (el valor de la cookie).

        Sin ``identity`` la sesión es de acceso de emergencia local (administrador) viendo a
        Perchas, que es lo que hacía el token de arranque antes del login.
        """
        who = identity or EMERGENCY_IDENTITY
        if not who.is_admin:
            active_client_id = who.cliente_id  # un cliente solo ve su propio panel
        session_id = secrets.token_urlsafe(32)
        now = self._clock.now()
        with self._lock:
            self._purge(now)
            while len(self._sessions) >= self._max_sessions:
                oldest = min(self._sessions, key=lambda k: self._sessions[k].created_at)
                del self._sessions[oldest]
            self._sessions[_digest(session_id)] = _Session(
                created_at=now,
                last_seen=now,
                identity=who,
                active_client_id=active_client_id,
            )
        return session_id

    def identity_of(self, session_id: str | None) -> tuple[Identity, int | None] | None:
        """``(identidad, cliente activo)`` de una sesión vigente, o ``None``. No renueva."""
        if not session_id:
            return None
        with self._lock:
            session = self._sessions.get(_digest(session_id))
            if session is None or self._expired(session, self._clock.now()):
                return None
            return session.identity or EMERGENCY_IDENTITY, session.active_client_id

    def set_active_client(self, session_id: str, client_id: int | None) -> bool:
        """Cambia el cliente que ve un ADMINISTRADOR. Un usuario cliente no puede cambiarlo."""
        with self._lock:
            session = self._sessions.get(_digest(session_id))
            if session is None:
                return False
            if not (session.identity or EMERGENCY_IDENTITY).is_admin:
                return False
            session.active_client_id = client_id
            return True

    def revoke(self, session_id: str | None) -> None:
        """Cierra una sesión (cerrar sesión)."""
        if not session_id:
            return
        with self._lock:
            self._sessions.pop(_digest(session_id), None)

    def revoke_user(self, user_id: int) -> int:
        """Cierra todas las sesiones de un usuario (desactivado o borrado). Devuelve cuántas."""
        with self._lock:
            keys = [
                k
                for k, s in self._sessions.items()
                if s.identity is not None and s.identity.user_id == user_id
            ]
            for key in keys:
                del self._sessions[key]
            return len(keys)

    def revoke_users_except(self, allowed_user_ids: set[int]) -> int:
        """Tras restaurar un respaldo: cierra las sesiones de usuarios que ya no están habilitados
        en la base restaurada. El acceso de emergencia (sin ``user_id``) se conserva.
        """
        with self._lock:
            keys = [
                k
                for k, s in self._sessions.items()
                if s.identity is not None
                and s.identity.user_id is not None
                and s.identity.user_id not in allowed_user_ids
            ]
            for key in keys:
                del self._sessions[key]
            return len(keys)

    def revoke_client(self, client_id: int) -> int:
        """Cliente suspendido: cierra las sesiones de sus usuarios y saca a los administradores
        que lo estaban viendo (quedan sin cliente activo). Devuelve cuántas sesiones cambiaron.
        """
        changed = 0
        with self._lock:
            for key, session in list(self._sessions.items()):
                who = session.identity or EMERGENCY_IDENTITY
                if not who.is_admin and who.cliente_id == client_id:
                    del self._sessions[key]
                    changed += 1
                elif who.is_admin and session.active_client_id == client_id:
                    session.active_client_id = None
                    changed += 1
        return changed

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
