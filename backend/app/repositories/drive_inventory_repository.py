"""Acceso al inventario de Drive (``media_files`` y ``content_categories``). Solo ORM."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.content import ContentCategory, MediaFile
from app.models.enums import MediaStatus


class DriveInventoryRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def all_by_drive_id(self) -> dict[str, MediaFile]:
        return {row.drive_file_id: row for row in self._session.scalars(select(MediaFile))}

    def get_by_drive_id(self, drive_file_id: str) -> MediaFile | None:
        return self._session.scalar(
            select(MediaFile).where(MediaFile.drive_file_id == drive_file_id)
        )

    def add(self, row: MediaFile) -> None:
        self._session.add(row)

    def active_with_md5(self, md5: str, exclude_drive_id: str) -> MediaFile | None:
        """Otro archivo ACTIVO con el mismo contenido (duplicado)."""
        return self._session.scalar(
            select(MediaFile)
            .where(
                MediaFile.md5 == md5,
                MediaFile.drive_file_id != exclude_drive_id,
                MediaFile.status == MediaStatus.ACTIVO,
            )
            .order_by(MediaFile.id)
            .limit(1)
        )

    def active_rows(self) -> list[MediaFile]:
        return list(
            self._session.scalars(
                select(MediaFile)
                .where(MediaFile.status == MediaStatus.ACTIVO)
                .order_by(MediaFile.name, MediaFile.id)
            )
        )

    def count_active(self) -> int:
        return int(
            self._session.scalar(
                select(func.count())
                .select_from(MediaFile)
                .where(MediaFile.status == MediaStatus.ACTIVO)
            )
            or 0
        )

    # -- categorías -----------------------------------------------------------------------
    def category_by_slug(self, slug: str) -> ContentCategory | None:
        return self._session.scalar(select(ContentCategory).where(ContentCategory.slug == slug))

    def category_by_name(self, name: str) -> ContentCategory | None:
        return self._session.scalar(select(ContentCategory).where(ContentCategory.name == name))

    def add_category(self, category: ContentCategory) -> ContentCategory:
        self._session.add(category)
        self._session.flush()
        return category

    def category_names(self) -> dict[int, str]:
        return {c.id: c.name for c in self._session.scalars(select(ContentCategory))}
