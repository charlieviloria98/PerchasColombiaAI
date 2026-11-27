"""Código de confirmación de 4 dígitos para las acciones críticas (F7-04, T-05, ADR-021).

Diseño (modelo de amenazas, T-05 y F7-04):

* El panel pide un código con ``POST /api/confirmation/request {accion}``. El servidor genera un
  código de 4 dígitos con ``secrets`` y lo ENTREGA FUERA DEL NAVEGADOR (la ventana del lanzador,
  vía ``CodeSink``): la respuesta HTTP NUNCA lo incluye, así que un agente que opere el panel
  (AT2) no puede leerlo.
* Un solo uso, con caducidad (120 s), ligado a UNA acción (un código para «restaurar» no sirve
  para «desactivar la aprobación») y a la sesión que lo pidió cuando se conoce.
* Se guarda solo un HMAC con una clave aleatoria del proceso (el código no queda en memoria
  en claro tras entregarlo). Comparación en tiempo constante.
* Límites: máximo 3 intentos por código (luego se quema), separación mínima entre peticiones de
  código y bloqueo global de 15 min tras 5 intentos fallidos en 10 min. Todo se audita
  (``confirmation.requested|verified|failed|burned|locked``) sin guardar nunca el código.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import sys
import threading
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final

from sqlalchemy.orm import Session, sessionmaker

from app.core.audit import AuditService
from app.core.clock import Clock
from app.core.errors import AppError, ConfirmationRequiredError, ValidationAppError

logger = logging.getLogger(__name__)

CODE_DIGITS: Final[int] = 4
CODE_TTL: Final[timedelta] = timedelta(seconds=120)
MAX_ATTEMPTS_PER_CODE: Final[int] = 3
REQUEST_COOLDOWN: Final[timedelta] = timedelta(seconds=5)
FAILURE_WINDOW: Final[timedelta] = timedelta(minutes=10)
MAX_FAILURES_IN_WINDOW: Final[int] = 5
LOCKOUT: Final[timedelta] = timedelta(minutes=15)
ACTOR: Final[str] = "confirmacion"

#: Acciones críticas (F7-04) y su descripción para la ventana del lanzador.
ACTIONS: Final[dict[str, str]] = {
    "desactivar_aprobacion": "desactivar la aprobación por publicación",
    "restaurar_respaldo": "restaurar un respaldo",
    "reanudar_automatizacion": "reanudar la automatización",
    "cambiar_limites": "cambiar los límites de publicación",
    "cambiar_horarios": "cambiar los horarios de publicación",
    "activar_modo_real": "activar el modo real",
    "publicar_ahora": "publicar ahora",
    "desconectar_cuenta": "desconectar o revocar una cuenta",
}

CodeSink = Callable[[str, str, int], None]
"""``(accion, codigo, segundos_de_vigencia)``: entrega el código FUERA del navegador."""


class ConfirmationThrottledError(AppError):
    status_code = 429
    code = "confirmacion_limitada"
    message = "Espere unos segundos antes de pedir otro código."


class ConfirmationLockedError(AppError):
    status_code = 429
    code = "confirmacion_bloqueada"
    message = "Demasiados intentos fallidos. Los códigos están bloqueados por unos minutos."


def console_sink(action: str, code: str, ttl_seconds: int) -> None:
    """Escribe el código en la consola del lanzador (el backend comparte su ventana)."""
    label = ACTIONS.get(action, action)
    sys.stdout.write(
        f"\n=== CODIGO DE CONFIRMACION: {code} === (para {label}; vale {ttl_seconds} s, un solo "
        "uso. Si usted no lo pidió, ignórelo.)\n"
    )
    sys.stdout.flush()


@dataclass
class _Pending:
    action: str
    digest: bytes
    expires: datetime
    session_ref: str | None
    attempts: int = 0


class ConfirmationService:
    """Emite y verifica códigos. Cumple el protocolo ``ConfirmationVerifier`` de aprobaciones."""

    def __init__(
        self,
        clock: Clock,
        sink: CodeSink = console_sink,
        *,
        session_factory: sessionmaker[Session] | None = None,
        audit_key_provider: Callable[[], bytes | None] = lambda: None,
    ) -> None:
        self._clock = clock
        self._sink = sink
        self._factory = session_factory
        self._audit_key = audit_key_provider
        self._hmac_key = secrets.token_bytes(32)
        self._lock = threading.Lock()
        self._pending: dict[str, _Pending] = {}
        self._last_request: dict[str, datetime] = {}
        self._failures: deque[datetime] = deque()
        self._locked_until: datetime | None = None

    # ------------------------------------------------------------------ pedir
    def request(self, action: str, *, session_ref: str | None = None) -> int:
        """Genera un código para ``action`` y lo entrega por el sink. Devuelve su vigencia (s)."""
        if action not in ACTIONS:
            raise ValidationAppError("La acción no necesita un código de confirmación.")
        now = self._clock.now()
        with self._lock:
            self._check_not_locked(now)
            last = self._last_request.get(action)
            if last is not None and now - last < REQUEST_COOLDOWN:
                raise ConfirmationThrottledError()
            self._last_request[action] = now
            code = f"{secrets.randbelow(10**CODE_DIGITS):0{CODE_DIGITS}d}"
            self._pending[action] = _Pending(
                action=action,
                digest=self._digest(action, code),
                expires=now + CODE_TTL,
                session_ref=session_ref,
            )
        ttl = int(CODE_TTL.total_seconds())
        try:
            self._sink(action, code, ttl)
        except Exception:
            with self._lock:
                self._pending.pop(action, None)
            logger.warning("No se pudo mostrar el código de confirmación en el lanzador")
            raise ConfirmationRequiredError(
                "No se pudo mostrar el código en la ventana del lanzador. Inténtelo de nuevo."
            ) from None
        self._audit("confirmation.requested", action, {"sesion": session_ref, "vigencia_s": ttl})
        return ttl

    # ------------------------------------------------------------------ verificar
    def verify(self, code: str | None, action: str) -> bool:
        """``True`` solo con el código vigente de ESA acción; lo consume (un solo uso)."""
        now = self._clock.now()
        outcome: str | None = None
        with self._lock:
            if self._is_locked(now):
                return False
            pending = self._pending.get(action)
            if pending is not None and now >= pending.expires:
                del self._pending[action]
                pending = None
            if pending is None or not isinstance(code, str) or not code.isascii():
                self._register_failure(now)
                outcome = "confirmation.failed"
            elif hmac.compare_digest(pending.digest, self._digest(action, code.strip())):
                del self._pending[action]
                outcome = "confirmation.verified"
            else:
                pending.attempts += 1
                self._register_failure(now)
                outcome = "confirmation.failed"
                if pending.attempts >= MAX_ATTEMPTS_PER_CODE:
                    del self._pending[action]
                    outcome = "confirmation.burned"
            locked = self._is_locked(now)
        self._audit(outcome, action, {"sesion": None})
        if locked and outcome != "confirmation.verified":
            self._audit(
                "confirmation.locked", action, {"minutos": int(LOCKOUT.total_seconds() // 60)}
            )
        return outcome == "confirmation.verified"

    def check_code(self, code: str | None, action: str) -> bool:
        """Forma ``(codigo, accion)`` para los puertos que reciben el código opcional."""
        return self.verify(code, action)

    def verifier_for(self, action: str) -> Callable[[str | None], bool]:
        """Adaptador para ``AnalyticsRuntime.confirmation_verifier``."""
        return lambda code: self.verify(code, action)

    def require(self, code: str | None, action: str) -> None:
        """Lanza 428 si el código falta o no es válido para ``action``."""
        if not code or not self.verify(code, action):
            raise ConfirmationRequiredError(
                "El código de confirmación falta, venció o no es correcto. Pídalo de nuevo y "
                "léalo en la ventana del lanzador."
            )

    # ------------------------------------------------------------------ interno
    def _digest(self, action: str, code: str) -> bytes:
        return hmac.new(self._hmac_key, f"{action}:{code}".encode(), hashlib.sha256).digest()

    def _is_locked(self, now: datetime) -> bool:
        return self._locked_until is not None and now < self._locked_until

    def _check_not_locked(self, now: datetime) -> None:
        if self._is_locked(now):
            raise ConfirmationLockedError()

    def _register_failure(self, now: datetime) -> None:
        self._failures.append(now)
        while self._failures and now - self._failures[0] > FAILURE_WINDOW:
            self._failures.popleft()
        if len(self._failures) >= MAX_FAILURES_IN_WINDOW:
            self._locked_until = now + LOCKOUT
            self._failures.clear()
            self._pending.clear()  # un bloqueo invalida todo código pendiente

    def _audit(self, action: str, subject: str, payload: dict[str, object]) -> None:
        if self._factory is None:
            return
        try:
            with self._factory() as session:
                AuditService(session, self._clock, self._audit_key()).record(
                    actor=ACTOR,
                    action=action,
                    entity_type="confirmation",
                    entity_id=subject,
                    payload=payload,
                )
                session.commit()
        except Exception:
            logger.warning("No se pudo auditar un evento de confirmación", extra={"evento": action})
