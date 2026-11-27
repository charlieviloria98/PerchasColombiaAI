"""Constructores de datos para las pruebas de la Fase 9."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from app.models.ai_analytics import Metric
from app.models.campaigns import Campaign
from app.models.content import ContentCategory, MediaFile
from app.models.enums import MediaType, Platform, PublishStatus
from app.models.publishing import Post, PostTarget

#: Miércoles 2026-12-02 10:00 en Bogotá: la última semana terminada es la 2026-W48 (23-29 nov).
NOW = datetime(2026, 12, 2, 15, 0, tzinfo=UTC)
#: Un martes de la semana W48, a las 09:00 Bogotá (franja de la mañana).
WEEK48_MORNING = datetime(2026, 11, 24, 14, 0, tzinfo=UTC)
WEEK48_AFTERNOON = datetime(2026, 11, 24, 21, 0, tzinfo=UTC)  # 16:00 Bogotá
WEEK47_MORNING = datetime(2026, 11, 17, 14, 0, tzinfo=UTC)

_counter = {"n": 0}


def _next() -> int:
    _counter["n"] += 1
    return _counter["n"]


def make_category(factory: sessionmaker[Session], slug: str, name: str, priority: int = 50) -> int:
    with factory() as session:
        row = ContentCategory(name=name, slug=slug, priority=priority)
        session.add(row)
        session.commit()
        return row.id


def make_campaign(factory: sessionmaker[Session], name: str) -> int:
    with factory() as session:
        row = Campaign(name=name)
        session.add(row)
        session.commit()
        return row.id


def make_published(
    factory: sessionmaker[Session],
    *,
    platform: Platform = Platform.INSTAGRAM,
    category_id: int | None = None,
    campaign_id: int | None = None,
    media_type: MediaType | None = MediaType.IMAGEN,
    published_at: datetime = WEEK48_MORNING,
    metrics: Mapping[str, float | None] | None = None,
    simulated: bool = False,
    status: PublishStatus = PublishStatus.PUBLICADO,
    caption: str = "Texto de la publicación",
) -> int:
    """Crea Post + PostTarget publicado (+ métricas). Devuelve el ID del destino."""
    n = _next()
    with factory() as session:
        media_id = None
        if media_type is not None:
            media = MediaFile(
                drive_file_id=f"drive-{n}",
                name=f"archivo-{n}",
                media_type=media_type,
                category_id=category_id,
            )
            session.add(media)
            session.flush()
            media_id = media.id
        post = Post(
            media_id=media_id, category_id=category_id, campaign_id=campaign_id, caption=caption
        )
        session.add(post)
        session.flush()
        target = PostTarget(
            post_id=post.id,
            platform=platform,
            status=status,
            published_at=published_at,
            scheduled_for=published_at,
            external_id=f"ext-{n}",
            is_simulated=simulated,
        )
        session.add(target)
        session.flush()
        for name, value in (metrics or {}).items():
            session.add(
                Metric(
                    post_target_id=target.id,
                    platform=platform,
                    name=name,
                    value=value,
                    available=value is not None,
                    captured_at=published_at,
                )
            )
        session.commit()
        return target.id


def add_metric(
    factory: sessionmaker[Session],
    target_id: int,
    platform: Platform,
    name: str,
    value: float | None,
    captured_at: datetime,
) -> None:
    with factory() as session:
        session.add(
            Metric(
                post_target_id=target_id,
                platform=platform,
                name=name,
                value=value,
                available=value is not None,
                captured_at=captured_at,
            )
        )
        session.commit()


def row_dict(rows: list[dict[str, Any]], key: str) -> dict[str, Any]:
    return next(r for r in rows if r["clave"] == key)
