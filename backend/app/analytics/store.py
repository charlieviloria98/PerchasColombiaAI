"""Almacén de documentos JSON sobre la tabla ``settings`` (claves propias, fuera del registro).

Las claves de la analítica empiezan por ``analytics.`` o ``report.``: ``PUT /api/settings/{clave}``
solo acepta las del registro, así que el panel no puede escribirlas por ahí.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.config_models import Setting


class DocStore:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, key: str) -> Any | None:
        row = self._session.get(Setting, key)
        return None if row is None else row.value

    def put(self, key: str, value: Any, description: str | None = None) -> None:
        row = self._session.get(Setting, key)
        if row is None:
            self._session.add(Setting(key=key, value=value, description=description))
        else:
            row.value = value
        self._session.flush()

    def delete(self, key: str) -> None:
        row = self._session.get(Setting, key)
        if row is not None:
            self._session.delete(row)
            self._session.flush()

    def with_prefix(self, prefix: str) -> list[tuple[str, Any]]:
        rows = self._session.scalars(
            select(Setting).where(Setting.key.startswith(prefix, autoescape=True))
        ).all()
        return [(row.key, row.value) for row in rows]

    def next_id(self, sequence: str) -> int:
        key = f"analytics.seq.{sequence}"
        current = self.get(key)
        value = (int(current) if isinstance(current, int) else 0) + 1
        self.put(key, value, "Contador interno")
        return value
