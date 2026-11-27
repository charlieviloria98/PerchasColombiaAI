"""Lectura de la configuración que gobierna al motor (límites, horarios, modo real).

Los límites de la BD se ACOTAN a los límites duros del código (F2-02): un valor fuera de rango
(p. ej. ``max_contenidos_dia = 50`` manipulado en la BD) se reduce al tope duro y se audita.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError
from sqlalchemy.orm import Session, sessionmaker

from app.automation.constants import (
    ACTOR_ENGINE,
    HARD_MAX_CONTENTS_PER_DAY,
    HARD_MAX_OVERDUE_AT_START,
    HARD_MAX_PER_PLATFORM_24H,
    SETTING_APPROVAL,
)
from app.automation.db import read_session, write_session
from app.automation.slots import ScheduleConfig
from app.core.audit import AuditService
from app.core.clock import Clock
from app.core.real_mode import REAL_MODE_KEY, network_name, parse_state
from app.models.config_models import Setting
from app.models.enums import Platform
from app.schemas.settings import Horarios

logger = logging.getLogger(__name__)

_LIMIT_FIELDS: tuple[tuple[str, int], ...] = (
    ("max_contenidos_dia", HARD_MAX_CONTENTS_PER_DAY),
    ("max_por_red_dia", HARD_MAX_PER_PLATFORM_24H),
    ("max_atrasados_al_arrancar", HARD_MAX_OVERDUE_AT_START),
)


@dataclass(frozen=True)
class EffectiveLimits:
    max_contenidos_dia: int
    max_por_red_dia: int
    max_atrasados_al_arrancar: int
    clamped: tuple[str, ...] = ()


class ConfigReader:
    """Lee ``limites``, ``horarios`` y ``modo_real`` con valores seguros ante cualquier fallo."""

    def __init__(
        self,
        factory: sessionmaker[Session],
        clock: Clock,
        audit_key_provider: Callable[[], bytes | None] = lambda: None,
    ) -> None:
        self._factory = factory
        self._clock = clock
        self._audit_key = audit_key_provider
        self._reported: set[tuple[str, Any]] = set()
        self._report_lock = threading.Lock()

    def _raw(self, key: str) -> Any:
        with read_session(self._factory) as session:
            row = session.get(Setting, key)
            return row.value if row is not None else None

    # ------------------------------------------------------------------ modo real
    def real_state(self) -> dict[str, dict[str, Any]]:
        """Estado por red (ADR-024). Cualquier fallo => todo en simulador."""
        try:
            return parse_state(self._raw(REAL_MODE_KEY))
        except Exception:
            logger.error("No se pudo leer %s; se asume simulador", REAL_MODE_KEY)
            return parse_state(None)

    def real_mode(self, platform: Platform | None = None) -> bool:
        """¿Está ``platform`` en modo real? Sin red: ¿alguna red en real? (cinta SIMULADOR)."""
        state = self.real_state()
        if platform is None:
            return any(entry["activo"] for entry in state.values())
        return bool(state[network_name(platform)]["activo"])

    # ------------------------------------------------------------------ aprobación (ADR-021)
    def approval_required(self) -> bool:
        """``aprobacion_por_publicacion``: solo un ``false`` explícito la desactiva.

        Ausencia, valor corrupto o fallo de lectura => se EXIGE la aprobación (fallo seguro).
        """
        try:
            return self._raw(SETTING_APPROVAL) is not False
        except Exception:
            logger.error("No se pudo leer %s; se exige la aprobación", SETTING_APPROVAL)
            return True

    # ------------------------------------------------------------------ horarios
    def schedule(self) -> ScheduleConfig:
        try:
            raw = self._raw("horarios")
            horarios = Horarios.model_validate(raw) if raw is not None else Horarios()
        except (ValidationError, Exception):
            horarios = Horarios()
        return ScheduleConfig(tuple(horarios.horas), horarios.zona_horaria)

    # ------------------------------------------------------------------ límites
    def limits(self) -> EffectiveLimits:
        try:
            raw = self._raw("limites")
        except Exception:
            raw = None
        values: dict[str, int] = {}
        clamped: list[str] = []
        source = raw if isinstance(raw, dict) else {}
        for name, hard in _LIMIT_FIELDS:
            candidate = source.get(name, hard)
            if isinstance(candidate, bool) or not isinstance(candidate, int):
                values[name] = hard
                if name in source:
                    clamped.append(f"{name}: valor no válido, se usa {hard}")
                continue
            bounded = max(0, min(hard, candidate))
            if bounded != candidate:
                clamped.append(f"{name}: {candidate} acotado a {bounded}")
            values[name] = bounded
        limits = EffectiveLimits(
            values["max_contenidos_dia"],
            values["max_por_red_dia"],
            values["max_atrasados_al_arrancar"],
            tuple(clamped),
        )
        if clamped:
            self._report_clamped(limits)
        return limits

    def _report_clamped(self, limits: EffectiveLimits) -> None:
        marker = ("limites", limits.clamped)
        with self._report_lock:
            if marker in self._reported:
                return
            self._reported.add(marker)
        try:
            with write_session(self._factory) as session:
                AuditService(session, self._clock, self._audit_key()).record(
                    actor=ACTOR_ENGINE,
                    action="automation.limits.clamped",
                    entity_type="settings",
                    entity_id="limites",
                    payload={"ajustes": list(limits.clamped)},
                )
        except Exception:
            logger.exception("No se pudo auditar el ajuste de límites")
