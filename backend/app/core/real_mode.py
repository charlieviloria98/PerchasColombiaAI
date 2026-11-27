"""Modo real POR RED (ADR-024).

El estado vive en la tabla ``settings`` (clave ``modo_real_redes``) y NO forma parte del
registro de configuración editable: ninguna ruta genérica puede escribirlo. Solo se activa con
``python -m app.tools.real_mode activate`` (fuera del navegador, con confirmación escrita);
desde el panel únicamente se puede DESACTIVAR (dirección segura).

Fallo seguro: ausencia, valor corrupto o error de lectura => red en simulador.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any, Final

from sqlalchemy.orm import Session

from app.core.audit import AuditService
from app.core.clock import Clock
from app.models.config_models import Setting
from app.models.enums import Platform

REAL_MODE_KEY: Final[str] = "modo_real_redes"
NETWORKS: Final[tuple[str, ...]] = ("facebook", "instagram", "whatsapp", "tiktok")

#: ``real_mode(plataforma)`` -> ¿esa red está en real? ``real_mode(None)`` -> ¿alguna red?
RealModeFn = Callable[[Platform | None], bool]


def network_name(platform: Platform) -> str:
    return platform.value.lower()


def parse_state(raw: Any) -> dict[str, dict[str, Any]]:
    """Estado por red desde el valor guardado; lo que no sea ``activo is True`` es simulador."""
    source = raw if isinstance(raw, dict) else {}
    state: dict[str, dict[str, Any]] = {}
    for net in NETWORKS:
        entry = source.get(net)
        active = isinstance(entry, dict) and entry.get("activo") is True
        since = entry.get("activado_en") if active and isinstance(entry, dict) else None
        state[net] = {"activo": active, "activado_en": since if isinstance(since, str) else None}
    return state


def is_real(real_mode: bool | RealModeFn, platform: Platform | None) -> bool:
    """Acepta un booleano fijo (pruebas, compatibilidad) o la función por red."""
    if isinstance(real_mode, bool):
        return real_mode
    try:
        return bool(real_mode(platform))
    except Exception:
        return False  # fallo seguro


def real_networks(state: dict[str, dict[str, Any]]) -> list[str]:
    return [n for n in NETWORKS if state[n]["activo"]]


class RealModeService:
    """Lee y escribe el estado por red, con auditoría (HMAC si hay ``k_audit``)."""

    def __init__(self, session: Session, clock: Clock, audit_key: bytes | None) -> None:
        self._session = session
        self._clock = clock
        self._audit = AuditService(session, clock, audit_key)

    def status(self) -> dict[str, dict[str, Any]]:
        row = self._session.get(Setting, REAL_MODE_KEY)
        return parse_state(row.value if row is not None else None)

    def _write(self, net: str, active: bool, actor: str, extra: dict[str, Any]) -> bool:
        """Cambia una red; devuelve False si ya estaba en ese estado (no se audita)."""
        if net not in NETWORKS:
            raise ValueError("Red desconocida")
        state = self.status()
        if state[net]["activo"] is active:
            return False
        stamp: datetime = self._clock.now()
        state[net] = {"activo": active, "activado_en": stamp.isoformat() if active else None}
        row = self._session.get(Setting, REAL_MODE_KEY)
        if row is None:
            self._session.add(
                Setting(
                    key=REAL_MODE_KEY,
                    value=state,
                    description="Modo real por red (ADR-024); solo lo activa el script local",
                )
            )
        else:
            row.value = state
        self._audit.record(
            actor=actor,
            action="real_mode.activate" if active else "real_mode.deactivate",
            entity_type="settings",
            entity_id=REAL_MODE_KEY,
            payload={"red": net, **extra},
        )
        self._session.commit()
        return True

    def deactivate(self, net: str, *, actor: str, extra: dict[str, Any] | None = None) -> bool:
        return self._write(net, False, actor, extra or {})

    def activate(self, net: str, *, actor: str, extra: dict[str, Any] | None = None) -> bool:
        return self._write(net, True, actor, extra or {})
