"""Pausa global y por plataforma (T-42, F2-04).

* El estado vive en la tabla ``settings`` (claves ``automation.*``, que NO están en el registro
  del panel: ``PUT /api/settings/{clave}`` no puede tocarlas).
* ``PauseController.check`` se llama JUSTO antes de cada publicación. **Fallo seguro:** si el
  estado no se puede leer (BD bloqueada o ilegible, valor corrupto, archivo centinela
  inaccesible) se considera PAUSADO.
* También se respeta ``app.state.automation_paused`` (cadena de auditoría rota) y el archivo
  centinela ``data\\PAUSA``.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.orm import Session, sessionmaker

from app.automation.constants import KEY_PAUSE
from app.automation.db import read_session, write_session
from app.core.audit import AuditService
from app.core.clock import Clock
from app.core.logging import redact_text
from app.models.config_models import Setting
from app.models.enums import Platform

logger = logging.getLogger(__name__)


class PauseEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    paused: bool = False
    reason: str = ""
    since: str | None = None
    automatic: bool = False
    by: str = ""


class PauseState(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    global_: PauseEntry = Field(default_factory=PauseEntry, alias="global")
    platforms: dict[str, PauseEntry] = Field(default_factory=dict)


@dataclass(frozen=True)
class PauseDecision:
    paused: bool
    reasons: tuple[str, ...] = field(default_factory=tuple)
    unreadable: bool = False

    @property
    def text(self) -> str:
        return "; ".join(self.reasons)


class PauseController:
    """Lee (fail-safe) y escribe el estado de pausa persistente."""

    def __init__(
        self,
        factory: sessionmaker[Session],
        clock: Clock,
        *,
        sentinel_path: Path | None = None,
        external_pause: Callable[[], bool] | None = None,
        audit_key_provider: Callable[[], bytes | None] = lambda: None,
    ) -> None:
        self._factory = factory
        self._clock = clock
        self._sentinel = sentinel_path
        self._external = external_pause
        self._audit_key = audit_key_provider

    # ------------------------------------------------------------------ lectura
    def _load(self, session: Session) -> PauseState:
        row = session.get(Setting, KEY_PAUSE)
        if row is None or row.value is None:
            return PauseState()
        return PauseState.model_validate(row.value)

    def state(self) -> PauseState:
        """Estado persistido; lanza si no se puede leer o está corrupto."""
        with read_session(self._factory) as session:
            return self._load(session)

    def check(self, platform: Platform | None = None) -> PauseDecision:
        """¿Está pausado? Cualquier duda o error cuenta como PAUSADO (fallo seguro)."""
        reasons: list[str] = []
        unreadable = False
        try:
            if self._external is not None and self._external():
                reasons.append("la cadena de auditoría está rota o hay una pausa de seguridad")
        except Exception:
            reasons.append("no se pudo leer la bandera de pausa de seguridad")
            unreadable = True
        if self._sentinel is not None:
            try:
                if self._sentinel.exists():
                    reasons.append("existe el archivo de pausa PAUSA")
            except OSError:
                reasons.append("no se pudo comprobar el archivo de pausa")
                unreadable = True
        try:
            pause = self.state()
        except Exception:
            logger.error("No se pudo leer el estado de pausa; se asume PAUSADO")
            reasons.append("no se pudo leer el estado de pausa")
            return PauseDecision(True, tuple(reasons), True)
        if pause.global_.paused:
            reasons.append(f"pausa global: {pause.global_.reason or 'sin motivo'}")
        if platform is not None:
            entry = pause.platforms.get(platform.value)
            if entry is not None and entry.paused:
                reasons.append(f"pausa de {platform.value}: {entry.reason or 'sin motivo'}")
        return PauseDecision(bool(reasons), tuple(reasons), unreadable)

    def paused_platforms(self) -> frozenset[Platform]:
        """Plataformas pausadas (vacío si no se puede leer: ``check`` ya detiene todo)."""
        try:
            pause = self.state()
        except Exception:
            return frozenset()
        found: set[Platform] = set()
        for name, entry in pause.platforms.items():
            if entry.paused:
                try:
                    found.add(Platform(name))
                except ValueError:
                    continue
        return frozenset(found)

    # ------------------------------------------------------------------ escritura
    def _save(self, session: Session, state: PauseState) -> None:
        value: dict[str, Any] = state.model_dump(mode="json", by_alias=True)
        row = session.get(Setting, KEY_PAUSE)
        if row is None:
            session.add(
                Setting(key=KEY_PAUSE, value=value, description="Estado de pausa del motor")
            )
        else:
            row.value = value

    def _load_or_reset(self, session: Session) -> PauseState:
        try:
            return self._load(session)
        except ValidationError:
            return PauseState()  # corrupto: se reescribe (mientras, ``check`` ya pausaba)

    def apply_pause(
        self,
        session: Session,
        *,
        reason: str,
        platform: Platform | None = None,
        actor: str = "panel",
        session_ref: str | None = None,
        automatic: bool = False,
    ) -> PauseState:
        """Pausa dentro de una sesión de escritura ya abierta (la transacción es del llamador)."""
        entry = PauseEntry(
            paused=True,
            reason=redact_text(reason)[:300],
            since=self._clock.now().isoformat(),
            automatic=automatic,
            by=actor,
        )
        state = self._load_or_reset(session)
        if platform is None:
            state.global_ = entry
        else:
            state.platforms[platform.value] = entry
        self._save(session, state)
        AuditService(session, self._clock, self._audit_key()).record(
            actor=actor,
            action="automation.pause",
            entity_type="automation",
            entity_id=platform.value if platform else "global",
            payload={"session": session_ref, "motivo": entry.reason, "automatica": automatic},
        )
        return state

    def pause(
        self,
        *,
        reason: str,
        platform: Platform | None = None,
        actor: str = "panel",
        session_ref: str | None = None,
        automatic: bool = False,
    ) -> PauseState:
        with write_session(self._factory) as session:
            return self.apply_pause(
                session,
                reason=reason,
                platform=platform,
                actor=actor,
                session_ref=session_ref,
                automatic=automatic,
            )

    def resume(
        self,
        *,
        platform: Platform | None = None,
        actor: str = "panel",
        session_ref: str | None = None,
    ) -> PauseState:
        """Reanuda. Sin ``platform`` quita la pausa global Y las pausas por plataforma."""
        with write_session(self._factory) as session:
            state = self._load_or_reset(session)
            cleared: list[str] = []
            if platform is None:
                if state.global_.paused:
                    cleared.append("global")
                cleared.extend(n for n, e in state.platforms.items() if e.paused)
                state = PauseState()
            else:
                if platform.value in state.platforms:
                    cleared.append(platform.value)
                state.platforms.pop(platform.value, None)
            self._save(session, state)
            AuditService(session, self._clock, self._audit_key()).record(
                actor=actor,
                action="automation.resume",
                entity_type="automation",
                entity_id=platform.value if platform else "global",
                payload={"session": session_ref, "quitadas": sorted(cleared)},
            )
        return state


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else None


__all__ = ["PauseController", "PauseDecision", "PauseEntry", "PauseState"]
