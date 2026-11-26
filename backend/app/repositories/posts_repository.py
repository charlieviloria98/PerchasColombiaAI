"""Consulta paginada de destinos de publicación (``/api/posts``). Solo ORM: sin SQL dinámico."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import InstrumentedAttribute, Session

from app.models.campaigns import Campaign
from app.models.content import MediaFile
from app.models.enums import Platform
from app.models.enums import PublishStatus as S
from app.models.publishing import Post, PostTarget

# Lista blanca de columnas de orden (nombre público -> columna).
ORDER_COLUMNS: dict[str, InstrumentedAttribute[object]] = {
    "titulo": Post.caption,
    "red": PostTarget.platform,
    "estado": PostTarget.status,
    "fecha": PostTarget.scheduled_for,
}


@dataclass(frozen=True)
class PostRow:
    target: PostTarget
    post: Post
    campaign_name: str | None
    media_drive_id: str | None


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class PostsRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def list(
        self,
        *,
        q: str | None,
        platform: Platform | None,
        status: S | None,
        order_by: str,
        descending: bool,
        page: int,
        page_size: int,
    ) -> tuple[list[PostRow], int]:
        conditions: list[ColumnElement[bool]] = []
        if q:
            pattern = f"%{_escape_like(q)}%"
            conditions.append(
                Post.caption.ilike(pattern, escape="\\") | Campaign.name.ilike(pattern, escape="\\")
            )
        if platform is not None:
            conditions.append(PostTarget.platform == platform)
        if status is not None:
            conditions.append(PostTarget.status == status)

        def joined(stmt: Any) -> Any:
            return (
                stmt.join(Post, Post.id == PostTarget.post_id)
                .outerjoin(Campaign, Campaign.id == Post.campaign_id)
                .outerjoin(MediaFile, MediaFile.id == Post.media_id)
                .where(*conditions)
            )

        total = self._session.scalar(
            joined(select(func.count(PostTarget.id)).select_from(PostTarget))
        )
        column = ORDER_COLUMNS[order_by]
        ordering = column.desc() if descending else column.asc()
        stmt = joined(
            select(PostTarget, Post, Campaign.name, MediaFile.drive_file_id).select_from(PostTarget)
        )
        rows = self._session.execute(
            stmt.order_by(ordering, PostTarget.id.desc() if descending else PostTarget.id.asc())
            .limit(page_size)
            .offset((page - 1) * page_size)
        ).all()
        return [PostRow(t, p, c, m) for t, p, c, m in rows], int(total or 0)
