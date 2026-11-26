"""Acceso a la tabla ``settings`` (clave/valor JSON)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.config_models import Setting


class SettingsRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, key: str) -> Setting | None:
        return self._session.get(Setting, key)

    def all(self) -> dict[str, Any]:
        return {row.key: row.value for row in self._session.scalars(select(Setting))}

    def upsert(self, key: str, value: Any, description: str | None = None) -> Setting:
        row = self._session.get(Setting, key)
        if row is None:
            row = Setting(key=key, value=value, description=description)
            self._session.add(row)
        else:
            row.value = value
            if description is not None:
                row.description = description
        self._session.flush()
        return row
