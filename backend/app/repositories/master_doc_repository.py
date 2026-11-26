"""Acceso a ``master_doc_versions`` (versiones leídas del documento maestro)."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.content import MasterDocVersion


class MasterDocRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, version_id: int) -> MasterDocVersion | None:
        return self._session.get(MasterDocVersion, version_id)

    def get_by_hash(self, doc_id: str, content_hash: str) -> MasterDocVersion | None:
        return self._session.scalar(
            select(MasterDocVersion).where(
                MasterDocVersion.doc_id == doc_id, MasterDocVersion.content_hash == content_hash
            )
        )

    def add(self, version: MasterDocVersion) -> MasterDocVersion:
        self._session.add(version)
        self._session.flush()
        return version

    def count(self, doc_id: str) -> int:
        return len(
            list(
                self._session.scalars(
                    select(MasterDocVersion.id).where(MasterDocVersion.doc_id == doc_id)
                )
            )
        )
