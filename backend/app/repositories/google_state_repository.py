"""Estado de la integración con Google guardado como JSON en la tabla ``settings``.

No contiene secretos (solo identificadores, banderas y marcas de tiempo). Los tokens y el
secreto del cliente viven únicamente en el ``SecretStore``; aquí solo se registra el NOMBRE de
la referencia (``secret_refs``). El llamador hace commit.
"""

from __future__ import annotations

import copy
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.config_models import SecretRef
from app.repositories.settings_repository import SettingsRepository


class GoogleStateRepository:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._settings = SettingsRepository(session)

    def get(self, key: str, default: dict[str, Any] | None = None) -> dict[str, Any]:
        """Devuelve una COPIA del JSON guardado (o del valor por defecto)."""
        row = self._settings.get(key)
        value = row.value if row is not None else None
        if isinstance(value, dict):
            return copy.deepcopy(value)
        return copy.deepcopy(default) if default is not None else {}

    def put(self, key: str, value: dict[str, Any], description: str | None = None) -> None:
        self._settings.upsert(key, value, description or "Integración con Google (Fase 3)")

    def update(self, key: str, **changes: Any) -> dict[str, Any]:
        current = self.get(key)
        current.update(changes)
        self.put(key, current)
        return current

    def delete(self, key: str) -> None:
        row = self._settings.get(key)
        if row is not None:
            self._session.delete(row)
            self._session.flush()

    # -- referencias a secretos ------------------------------------------------------------
    def ensure_secret_ref(self, name: str, purpose: str, rotated_at: datetime | None) -> None:
        ref = self._session.scalar(select(SecretRef).where(SecretRef.name == name))
        if ref is None:
            self._session.add(SecretRef(name=name, purpose=purpose, last_rotated_at=rotated_at))
        elif rotated_at is not None:
            ref.last_rotated_at = rotated_at
        self._session.flush()

    def drop_secret_ref(self, name: str) -> None:
        ref = self._session.scalar(select(SecretRef).where(SecretRef.name == name))
        if ref is not None:
            self._session.delete(ref)
            self._session.flush()
