"""Listado de publicaciones para el panel (forma ``Post`` del Contrato API)."""

from __future__ import annotations

from datetime import datetime
from urllib.parse import quote

from sqlalchemy.orm import Session

from app.core.clock import to_local
from app.core.errors import ValidationAppError
from app.core.real_mode import RealModeFn, is_real
from app.models.enums import Platform
from app.models.enums import PublishStatus as S
from app.repositories.posts_repository import ORDER_COLUMNS, PostRow, PostsRepository
from app.schemas.automation import PostItem, PostPage

ORDER_MESSAGE = "Orden no válido. Use titulo, red, estado o fecha, seguido de :asc o :desc."
MAX_Q = 100


def _iso(moment: datetime | None) -> str | None:
    return to_local(moment).isoformat() if moment is not None else None


def _title(row: PostRow) -> str | None:
    extra = row.post.extra or {}
    explicit = extra.get("titulo") if isinstance(extra, dict) else None
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip()[:120]
    caption = (row.post.caption or "").strip()
    return caption.splitlines()[0][:80] if caption else None


class PostsService:
    def __init__(self, session: Session, *, real_mode: bool | RealModeFn) -> None:
        self._repo = PostsRepository(session)
        self._real_mode = real_mode

    @staticmethod
    def _parse_order(orden: str) -> tuple[str, bool]:
        column, _, direction = orden.partition(":")
        direction = direction or "asc"
        if column not in ORDER_COLUMNS or direction not in ("asc", "desc"):
            raise ValidationAppError(ORDER_MESSAGE)
        return column, direction == "desc"

    def list(
        self,
        *,
        q: str | None,
        red: str | None,
        estado: str | None,
        orden: str,
        page: int,
        page_size: int,
    ) -> PostPage:
        try:
            platform = Platform(red.upper()) if red else None
            status = S(estado.upper()) if estado else None
        except ValueError as exc:
            raise ValidationAppError("El filtro de red o de estado no es válido.") from exc
        if q is not None and len(q) > MAX_Q:
            raise ValidationAppError("La búsqueda es demasiado larga.")
        column, descending = self._parse_order(orden)
        rows, total = self._repo.list(
            q=q.strip() or None if q else None,
            platform=platform,
            status=status,
            order_by=column,
            descending=descending,
            page=page,
            page_size=page_size,
        )
        items = [self._item(r) for r in rows]
        return PostPage(items=items, total=total, page=page, page_size=page_size)

    def _item(self, row: PostRow) -> PostItem:
        target = row.target
        published = target.status is S.PUBLICADO
        reason = (
            target.error_message
            if target.status in (S.OMITIDO, S.FALLIDO, S.REPROGRAMADO)
            else None
        )
        return PostItem(
            id=target.id,
            titulo=_title(row),
            texto=row.post.caption,
            red=target.platform.value.lower(),  # type: ignore[arg-type]
            estado=target.status.value.lower(),  # type: ignore[arg-type]
            programada_para=_iso(target.scheduled_for),
            publicada_en=_iso(target.published_at),
            simulado=target.is_simulated
            if published
            else not is_real(self._real_mode, target.platform),
            miniatura_url=(
                f"/api/drive/files/{quote(row.media_drive_id, safe='')}/thumbnail"
                if row.media_drive_id
                else None
            ),
            campana=row.campaign_name,
            motivo=reason,
            external_id=target.external_id,
        )
