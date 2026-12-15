"""Código de confirmación de 6 dígitos para las acciones críticas (F7-04, T-05, ADR-021).

Diseño (modelo de amenazas, T-05 y F7-04):

* El panel pide un código con ``POST /api/confirmation/request {accion}``. El servidor genera un
  código de 6 dígitos con ``secrets`` y lo ENTREGA FUERA DEL NAVEGADOR (la ventana del lanzador,
  vía ``CodeSink``): la respuesta HTTP NUNCA lo incluye, así que un agente que opere el panel
  (AT2) no puede leerlo.
* Un solo uso, con caducidad (120 s), ligado a UNA acción (un código para «restaurar» no sirve
  para «desactivar la aprobación») y a la sesión que lo pidió cuando se conoce.
* Se guarda solo un HMAC con una clave aleatoria del proceso (el código no queda en memoria
  en claro tras entregarlo). Comparación en tiempo constante.
* Límites: máximo 3 intentos por código (luego se quema), separación mínima entre peticiones de
  código y bloqueo global de 15 min tras 5 intentos fallidos en 10 min. Todo se audita
  (``confirmation.requested|verified|failed|burned|locked``) sin guardar nunca el código.
* F-03 (auditoría final): cupo ABSOLUTO de fallos. Con 6 dígitos (10^6 combinaciones), 3 intentos
  por código y como mucho ``MAX_FAILURES_PER_DAY`` (10) fallos en 24 h, la app se BLOQUEA hasta que
  el dueño la reinicie desde el lanzador (el bloqueo vive en memoria). Aviso en la consola desde el
  3.er fallo y notificación CRITICA en el panel. Probabilidad de acierto de un atacante:
  <= 10 intentos / 10^6 = 0,001 % por bloqueo; aunque el dueño reinicie a diario (el peor caso),
  30 reinicios = 300 intentos / 10^6 = 0,03 % al mes (objetivo < 0,1 %).
* F-08: el código queda ligado a la sesión que lo pidió; otra sesión no puede usarlo.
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
from app.models.enums import NotificationLevel
from app.services.notification_service import create_notification

logger = logging.getLogger(__name__)

CODE_DIGITS: Final[int] = 6
CODE_TTL: Final[timedelta] = timedelta(seconds=120)
MAX_ATTEMPTS_PER_CODE: Final[int] = 3
REQUEST_COOLDOWN: Final[timedelta] = timedelta(seconds=5)
FAILURE_WINDOW: Final[timedelta] = timedelta(minutes=10)
MAX_FAILURES_IN_WINDOW: Final[int] = 5
LOCKOUT: Final[timedelta] = timedelta(minutes=15)
DAILY_WINDOW: Final[timedelta] = timedelta(hours=24)
MAX_FAILURES_PER_DAY: Final[int] = 10
WARN_AFTER_FAILURES: Final[int] = 3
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
    "guardar_credenciales": "guardar, cambiar o borrar una clave o credencial",
    "cambiar_cuenta_publicacion": "cambiar las cuentas o páginas de destino",
    "respaldo_destino_externo": "crear un respaldo en un destino externo",
    # ADR-025: Fuentes autorizadas (alta de una cuenta de origen y subir el presupuesto de lectura).
    "registrar_fuente": "registrar una fuente autorizada",
    "subir_presupuesto_fuentes": "subir el presupuesto de lectura de fuentes autorizadas",
    # Login multicliente: agregar, desactivar o borrar un administrador de la plataforma.
    "gestionar_administradores": "agregar o quitar un administrador de la plataforma",
    # Borrar un negocio cliente con todos sus datos (no se puede deshacer).
    "borrar_cliente": "borrar un negocio cliente y todos sus datos",
}

CodeSink = Callable[[str, str, int], None]
"""``(accion, codigo, segundos_de_vigencia)``: entrega el código FUERA del navegador."""


class ConfirmationThrottledError(AppError):
    status_code = 429
    code = "confirmacion_limitada"
    message = "Espere unos segundos antes de pedir otro código."


class ConfirmationHardLockedError(AppError):
    status_code = 429
    code = "confirmacion_bloqueada_hasta_reinicio"
    message = (
        "Se superó el límite de intentos fallidos del día. Cierre y vuelva a abrir la app desde el "
        "lanzador para desbloquear los códigos."
    )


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


def console_alert(message: str) -> None:
    """Aviso visible en la consola del lanzador (no incluye ningún código)."""
    sys.stdout.write(f"\n!!! ALERTA DE SEGURIDAD: {message}\n")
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
        alert: Callable[[str], None] = console_alert,
    ) -> None:
        self._alert = alert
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
        self._daily: deque[datetime] = deque()
        self._hard_locked = False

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
    def verify(self, code: str | None, action: str, *, session_ref: str | None = None) -> bool:
        """``True`` solo con el código vigente de ESA acción; lo consume (un solo uso).

        Si se conoce la sesión de quien verifica (``session_ref``) y el código se pidió desde otra
        sesión, no vale (F-08) y cuenta como un fallo.
        """
        now = self._clock.now()
        outcome: str | None = None
        with self._lock:
            if self._hard_locked or self._is_locked(now):
                return False
            pending = self._pending.get(action)
            if pending is not None and now >= pending.expires:
                del self._pending[action]
                pending = None
            other_session = (
                pending is not None
                and pending.session_ref is not None
                and session_ref is not None
                and not hmac.compare_digest(pending.session_ref, session_ref)
            )
            if pending is None or other_session or not isinstance(code, str) or not code.isascii():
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
            hard = self._hard_locked
            daily = len(self._daily)
        self._audit(outcome, action, {"sesion": session_ref})
        failed = outcome != "confirmation.verified"
        if failed and daily >= WARN_AFTER_FAILURES:
            self._warn_owner(action, daily, hard)
        if hard and failed:
            self._audit("confirmation.locked_until_restart", action, {"fallos_24h": daily})
        elif locked and failed:
            self._audit(
                "confirmation.locked", action, {"minutos": int(LOCKOUT.total_seconds() // 60)}
            )
        return not failed

    def check_code(self, code: str | None, action: str) -> bool:
        """Forma ``(codigo, accion)`` para los puertos que reciben el código opcional."""
        return self.verify(code, action)

    def verifier_for(self, action: str) -> Callable[[str | None], bool]:
        """Adaptador para ``AnalyticsRuntime.confirmation_verifier``."""
        return lambda code: self.verify(code, action)

    @property
    def hard_locked(self) -> bool:
        """``True`` si se superó el cupo diario de fallos: solo un reinicio desde el lanzador."""
        return self._hard_locked

    def require(self, code: str | None, action: str, *, session_ref: str | None = None) -> None:
        """Lanza 428 si el código falta o no es válido para ``action``."""
        if not code or not self.verify(code, action, session_ref=session_ref):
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
        if self._hard_locked:
            raise ConfirmationHardLockedError()
        if self._is_locked(now):
            raise ConfirmationLockedError()

    def _register_failure(self, now: datetime) -> None:
        self._daily.append(now)
        while self._daily and now - self._daily[0] > DAILY_WINDOW:
            self._daily.popleft()
        if len(self._daily) >= MAX_FAILURES_PER_DAY and not self._hard_locked:
            self._hard_locked = True  # solo un reinicio desde el lanzador lo levanta (F-03)
            self._pending.clear()
        self._failures.append(now)
        while self._failures and now - self._failures[0] > FAILURE_WINDOW:
            self._failures.popleft()
        if len(self._failures) >= MAX_FAILURES_IN_WINDOW:
            self._locked_until = now + LOCKOUT
            self._failures.clear()
            self._pending.clear()  # un bloqueo invalida todo código pendiente

    def _warn_owner(self, action: str, failures: int, hard: bool) -> None:
        """Consola + notificación CRITICA (F-03). Nunca incluye el código."""
        label = ACTIONS.get(action, action)
        if hard:
            text = (
                f"{failures} intentos fallidos de código en 24 h (acción: {label}). Los códigos "
                "quedaron BLOQUEADOS hasta que cierre y vuelva a abrir la app desde el lanzador."
            )
        else:
            text = (
                f"{failures} intentos fallidos de código en 24 h (acción: {label}). Si no fue "
                "usted, alguien está usando el panel."
            )
        try:
            self._alert(text)
        except Exception:
            logger.warning("No se pudo mostrar el aviso de intentos fallidos")
        if self._factory is None or not (hard or failures == WARN_AFTER_FAILURES):
            return
        try:
            with self._factory() as session:
                create_notification(
                    session,
                    self._clock,
                    level=NotificationLevel.CRITICA,
                    title=(
                        "Códigos de confirmación bloqueados"
                        if hard
                        else "Intentos fallidos de código de confirmación"
                    ),
                    message=text,
                    entity_type="confirmation",
                    entity_id="intentos_fallidos",
                )
                session.commit()
        except Exception:
            logger.warning("No se pudo crear el aviso de intentos fallidos")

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
