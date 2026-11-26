"""Servicio de auditoría: eventos inmutables con hash SHA-256 encadenado.

hash = sha256(prev_hash + JSON canónico ordenado del evento)

Con ``hmac_key`` (``k_audit`` del keyring, F1-11) el hash es HMAC-SHA256 con esa clave, de modo
que quien manipule la BD sin la clave no puede recalcular la cadena. Sin clave se usa SHA-256
simple (compatibilidad con eventos y pruebas anteriores).

Además de los hashes, la tabla tiene triggers que impiden UPDATE y DELETE.
``verify_chain`` detecta manipulaciones hechas saltándose esos triggers.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import event, select
from sqlalchemy.orm import Session, SessionTransaction

from app.core.clock import Clock, SystemClock
from app.models.audit import GENESIS_HASH, AuditEvent


def canonical_json(data: dict[str, Any]) -> str:
    """JSON determinista: claves ordenadas, sin espacios, UTF-8 sin escapar."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="microseconds")


def compute_hash(prev_hash: str, body: dict[str, Any], hmac_key: bytes | None = None) -> str:
    data = (prev_hash + canonical_json(body)).encode("utf-8")
    if hmac_key is not None:
        return hmac.new(hmac_key, data, hashlib.sha256).hexdigest()
    return hashlib.sha256(data).hexdigest()


def _body(event: AuditEvent) -> dict[str, Any]:
    return {
        "created_at": _iso(event.created_at),
        "actor": event.actor,
        "action": event.action,
        "entity_type": event.entity_type,
        "entity_id": event.entity_id,
        "payload": event.payload,
    }


@dataclass(frozen=True)
class ChainVerification:
    ok: bool
    checked: int
    broken_event_id: int | None = None
    reason: str | None = None


_LOCK_TIMEOUT_SECONDS = 30.0
_HOLDS_LOCK = "audit_chain_lock_held"
_HOOKED = "audit_chain_lock_hooked"


class AuditService:
    """Escribe eventos de auditoría encadenados. El llamador hace commit de la sesión.

    M-02: leer el último hash y escribir el evento ocurren dentro de la MISMA transacción,
    abierta con ``BEGIN IMMEDIATE`` (lock de escritura de SQLite desde antes de leer), y bajo
    un candado de proceso que se mantiene hasta el commit/rollback de la sesión. Así dos
    escrituras concurrentes se serializan y la cadena no se bifurca.
    """

    _lock = threading.Lock()

    def __init__(
        self, session: Session, clock: Clock | None = None, hmac_key: bytes | None = None
    ) -> None:
        self._session = session
        self._clock: Clock = clock or SystemClock()
        self._hmac_key = hmac_key

    def record(
        self,
        *,
        actor: str,
        action: str,
        entity_type: str | None = None,
        entity_id: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> AuditEvent:
        self._begin_exclusive()
        last_hash = self._session.scalars(
            select(AuditEvent.hash).order_by(AuditEvent.id.desc()).limit(1)
        ).first()
        audit_event = AuditEvent(
            created_at=self._clock.now(),
            actor=actor,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            payload=payload,
            prev_hash=last_hash or GENESIS_HASH,
            hash="",
        )
        audit_event.hash = compute_hash(audit_event.prev_hash, _body(audit_event), self._hmac_key)
        self._session.add(audit_event)
        self._session.flush()
        return audit_event

    def _begin_exclusive(self) -> None:
        """Toma el candado de proceso y el lock de escritura antes de leer el último hash."""
        session = self._session
        info = session.info
        if not info.get(_HOOKED):
            info[_HOOKED] = True

            @event.listens_for(session, "after_transaction_end")
            def _release(_session: Session, transaction: SessionTransaction) -> None:
                if transaction.parent is None and info.pop(_HOLDS_LOCK, False):
                    self._lock.release()

        if not info.get(_HOLDS_LOCK):
            if not self._lock.acquire(timeout=_LOCK_TIMEOUT_SECONDS):
                raise TimeoutError("No se pudo obtener el candado de la cadena de auditoría.")
            info[_HOLDS_LOCK] = True
        connection = session.connection()
        if connection.dialect.name != "sqlite":
            return
        raw = connection.connection.driver_connection
        # Si ya hay una transacción abierta con escrituras, el lock de escritura ya se tiene.
        if raw is not None and not getattr(raw, "in_transaction", False):
            connection.exec_driver_sql("BEGIN IMMEDIATE")


def verify_chain(session: Session, hmac_key: bytes | None = None) -> ChainVerification:
    """Recorre toda la cadena y detecta contenido alterado o eslabones eliminados."""
    expected_prev = GENESIS_HASH
    checked = 0
    for ev in session.scalars(select(AuditEvent).order_by(AuditEvent.id)):
        if ev.prev_hash != expected_prev:
            return ChainVerification(
                False, checked, ev.id, "Eslabón faltante o cadena rota (prev_hash no coincide)"
            )
        if compute_hash(ev.prev_hash, _body(ev), hmac_key) != ev.hash:
            return ChainVerification(False, checked, ev.id, "Contenido alterado (hash inválido)")
        expected_prev = ev.hash
        checked += 1
    return ChainVerification(True, checked)
