"""Servicio de configuración: valores por defecto seguros + validación con Pydantic."""

from __future__ import annotations

import copy
import logging
from typing import Any

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.audit import AuditService
from app.core.clock import Clock
from app.core.errors import (
    ConfirmationRequiredError,
    ConflictError,
    NotFoundError,
    ValidationAppError,
)
from app.repositories.settings_repository import SettingsRepository
from app.schemas.settings import SETTINGS_REGISTRY

logger = logging.getLogger(__name__)

UNKNOWN_KEY_MESSAGE = "No existe esa clave de configuración."
DISABLE_APPROVAL_MESSAGE = (
    "Desactivar la aprobación por publicación requiere el código de confirmación. "
    "Use la opción «Desactivar» de la pantalla Por aprobar, que lo pide."
)


def _validation_message(exc: ValidationError) -> str:
    fields = sorted({".".join(str(p) for p in e["loc"]) for e in exc.errors()} - {""})
    detail = f" Revisa: {', '.join(fields)}." if fields else ""
    return "El valor de la configuración no es válido." + detail


class SettingsService:
    """Lee (con valores por defecto) y escribe (validando) la configuración."""

    def __init__(
        self, session: Session, clock: Clock | None = None, audit_key: bytes | None = None
    ) -> None:
        self._session = session
        self._repo = SettingsRepository(session)
        self._audit = AuditService(session, clock, audit_key)

    @staticmethod
    def keys() -> list[str]:
        return list(SETTINGS_REGISTRY)

    def _effective(self, key: str, stored: Any) -> Any:
        adapter, default, _ = SETTINGS_REGISTRY[key]
        if stored is None:
            return copy.deepcopy(default)
        try:
            return adapter.dump_python(adapter.validate_python(stored), mode="json")
        except ValidationError:
            # Un valor corrupto en la BD nunca debe relajar la seguridad: vuelve al defecto.
            logger.warning(
                "Configuración inválida en la BD; se usa el defecto", extra={"clave": key}
            )
            return copy.deepcopy(default)

    def get(self, key: str) -> Any:
        if key not in SETTINGS_REGISTRY:
            raise NotFoundError(UNKNOWN_KEY_MESSAGE)
        row = self._repo.get(key)
        return self._effective(key, row.value if row else None)

    def get_all(self) -> dict[str, Any]:
        stored = self._repo.all()
        return {key: self._effective(key, stored.get(key)) for key in SETTINGS_REGISTRY}

    def set(
        self,
        key: str,
        value: Any,
        *,
        actor: str = "panel",
        session_ref: str | None = None,
        client_ip: str | None = None,
        user_agent: str | None = None,
    ) -> Any:
        """Valida y guarda ``value``; registra el diff en la auditoría."""
        if key not in SETTINGS_REGISTRY:
            raise NotFoundError(UNKNOWN_KEY_MESSAGE)
        adapter, _, description = SETTINGS_REGISTRY[key]
        try:
            clean = adapter.dump_python(adapter.validate_python(value), mode="json")
        except ValidationError as exc:
            raise ValidationAppError(_validation_message(exc)) from exc
        if key == "modo_real" and clean is True:
            # Hasta la Fase 7 (código de confirmación, F7-04/F8-10) no se puede activar.
            raise ConfirmationRequiredError(
                "Activar el modo real exige una confirmación adicional que se habilita en la "
                "Fase 7. Por ahora la app permanece en modo simulador."
            )
        if key == "aprobacion_por_publicacion" and clean is False:
            # ADR-021: solo se desactiva con el código de confirmación (F7-04), por la ruta
            # dedicada ``POST /api/approvals/desactivar``; este PUT genérico nunca lo apaga.
            raise ConflictError(DISABLE_APPROVAL_MESSAGE, code="requiere_codigo_confirmacion")
        before = self.get(key)
        self._repo.upsert(key, clean, description)
        self._audit.record(
            actor=actor,
            action="settings.update",
            entity_type="settings",
            entity_id=key,
            payload={
                "session": session_ref,
                "ip": client_ip,  # T-10 / M-05: origen de la petición del panel
                "user_agent": user_agent[:200] if user_agent else None,
                "antes": before,
                "despues": clean,
            },
        )
        self._session.commit()
        return clean
