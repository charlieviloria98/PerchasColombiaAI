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

from sqlalchemy import select
from sqlalchemy.orm import Session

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


class AuditService:
    """Escribe eventos de auditoría encadenados. El llamador hace commit de la sesión."""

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
        with self._lock:
            last_hash = self._session.scalars(
                select(AuditEvent.hash).order_by(AuditEvent.id.desc()).limit(1)
            ).first()
            event = AuditEvent(
                created_at=self._clock.now(),
                actor=actor,
                action=action,
                entity_type=entity_type,
                entity_id=entity_id,
                payload=payload,
                prev_hash=last_hash or GENESIS_HASH,
                hash="",
            )
            event.hash = compute_hash(event.prev_hash, _body(event), self._hmac_key)
            self._session.add(event)
            self._session.flush()
        return event


def verify_chain(session: Session, hmac_key: bytes | None = None) -> ChainVerification:
    """Recorre toda la cadena y detecta contenido alterado o eslabones eliminados."""
    expected_prev = GENESIS_HASH
    checked = 0
    for event in session.scalars(select(AuditEvent).order_by(AuditEvent.id)):
        if event.prev_hash != expected_prev:
            return ChainVerification(
                False, checked, event.id, "Eslabón faltante o cadena rota (prev_hash no coincide)"
            )
        if compute_hash(event.prev_hash, _body(event), hmac_key) != event.hash:
            return ChainVerification(False, checked, event.id, "Contenido alterado (hash inválido)")
        expected_prev = event.hash
        checked += 1
    return ChainVerification(True, checked)
