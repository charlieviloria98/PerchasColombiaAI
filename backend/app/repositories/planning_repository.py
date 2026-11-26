"""Consultas y altas del planificador (solo ORM, sin SQL dinámico)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.campaigns import Campaign, CampaignProduct, PriorityRule, Promotion
from app.models.content import ContentCategory, MediaFile
from app.models.enums import CampaignStatus, MediaStatus, Platform
from app.models.enums import PublishStatus as S
from app.models.publishing import Post, PostTarget
from app.planning.config import PlannerConfig
from app.planning.domain import AdminRule, CampaignCandidate, Candidate, HistoryEntry
from app.repositories.posts_repository import PostRow

ADMIN_RULE_TYPE = "regla_admin"
_ACTIVE_TARGETS = (S.OMITIDO, S.FALLIDO)


class PlanningRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    # ------------------------------------------------------------------ inventario
    def candidates(self) -> list[Candidate]:
        stmt = (
            select(MediaFile, ContentCategory)
            .outerjoin(ContentCategory, ContentCategory.id == MediaFile.category_id)
            .where(MediaFile.status == MediaStatus.ACTIVO)
            .where(ContentCategory.id.is_(None) | ContentCategory.active.is_(True))
            .order_by(MediaFile.id)
        )
        return [
            Candidate(
                media_id=m.id,
                drive_file_id=m.drive_file_id,
                media_type=m.media_type,
                category_id=c.id if c else None,
                category_slug=c.slug if c else None,
                category_name=c.name if c else None,
                last_used_at=m.last_used_at,
                use_count=m.use_count,
            )
            for m, c in self._session.execute(stmt).all()
        ]

    def media_by_drive_id(self, drive_file_id: str) -> MediaFile | None:
        return self._session.scalars(
            select(MediaFile).where(MediaFile.drive_file_id == drive_file_id)
        ).first()

    def weights(self) -> dict[str, float]:
        rows = self._session.execute(
            select(ContentCategory.slug, ContentCategory.priority).where(
                ContentCategory.active.is_(True)
            )
        ).all()
        return {slug: float(max(0, min(100, prio))) for slug, prio in rows}

    # ------------------------------------------------------------------ historial
    def history(self, before: datetime, limit: int) -> list[HistoryEntry]:
        """Contenidos originales anteriores a ``before`` (con algún destino que no se omitió)."""
        planned = func.min(PostTarget.scheduled_for)
        stmt = (
            select(Post.id, Post.media_id, ContentCategory.slug, MediaFile.media_type, planned)
            .join(PostTarget, PostTarget.post_id == Post.id)
            .join(MediaFile, MediaFile.id == Post.media_id)
            .outerjoin(ContentCategory, ContentCategory.id == MediaFile.category_id)
            .where(PostTarget.status != S.OMITIDO, PostTarget.scheduled_for.is_not(None))
            .group_by(Post.id, Post.media_id, ContentCategory.slug, MediaFile.media_type)
            .having(planned < before)
            .order_by(planned.desc(), Post.id.desc())
            .limit(limit)
        )
        return [
            HistoryEntry(
                media_id=int(media_id), category_slug=slug, media_type=mtype, planned_for=at
            )
            for _, media_id, slug, mtype, at in self._session.execute(stmt).all()
            if media_id is not None and at is not None
        ]

    def originals_between(self, start: datetime, end: datetime) -> list[tuple[int, int | None]]:
        """(post_id, media_id) de contenidos con algún destino vivo programado en el rango."""
        stmt = (
            select(Post.id, Post.media_id)
            .join(PostTarget, PostTarget.post_id == Post.id)
            .where(
                PostTarget.scheduled_for >= start,
                PostTarget.scheduled_for < end,
                PostTarget.status.not_in(_ACTIVE_TARGETS),
            )
            .group_by(Post.id, Post.media_id)
            .order_by(Post.id)
        )
        return [(int(pid), mid) for pid, mid in self._session.execute(stmt).all()]

    def platform_times(self, platform: Platform, start: datetime, end: datetime) -> list[datetime]:
        rows = self._session.scalars(
            select(PostTarget.scheduled_for)
            .where(
                PostTarget.platform == platform,
                PostTarget.scheduled_for >= start,
                PostTarget.scheduled_for < end,
                PostTarget.status.not_in(_ACTIVE_TARGETS),
            )
            .order_by(PostTarget.scheduled_for)
        )
        return [r for r in rows if r is not None]

    def existing_slot_post(self, slot_key: str) -> Post | None:
        """Post ya planificado para la franja (idempotencia de ``plan_for_slot``)."""
        rows = self._session.scalars(select(Post).order_by(Post.id.desc()).limit(300)).all()
        for post in rows:
            extra = post.extra or {}
            if (
                extra.get("origen") == "planificador"
                and extra.get("franja") == slot_key
                and not extra.get("intento_fallido")
            ):
                return post
        return None

    def targets_of(self, post_id: int) -> list[PostTarget]:
        return list(
            self._session.scalars(
                select(PostTarget).where(PostTarget.post_id == post_id).order_by(PostTarget.id)
            )
        )

    # ------------------------------------------------------------------ campañas
    def campaigns(
        self,
        *,
        local_day: Any,
        at: datetime,
        week_start: datetime,
        week_end: datetime,
        config: PlannerConfig,
    ) -> list[CampaignCandidate]:
        stmt = (
            select(Campaign)
            .where(Campaign.status == CampaignStatus.ACTIVA)
            .where(Campaign.starts_on.is_(None) | (Campaign.starts_on <= local_day))
            .where(Campaign.ends_on.is_(None) | (Campaign.ends_on >= local_day))
            .order_by(Campaign.id)
        )
        out: list[CampaignCandidate] = []
        for campaign in self._session.scalars(stmt):
            products = self._session.scalars(
                select(CampaignProduct)
                .where(
                    CampaignProduct.campaign_id == campaign.id,
                    CampaignProduct.active.is_(True),
                    CampaignProduct.media_id.is_not(None),
                )
                .order_by(CampaignProduct.id)
            ).all()
            names: dict[int, str] = {}
            for product in products:
                if product.media_id is not None:
                    names.setdefault(product.media_id, product.name)
            promotion_id, blocked = self._promotion_for(campaign.id, at)
            used = self._session.scalar(
                select(func.count(func.distinct(Post.id)))
                .join(PostTarget, PostTarget.post_id == Post.id)
                .where(
                    Post.campaign_id == campaign.id,
                    PostTarget.scheduled_for >= week_start,
                    PostTarget.scheduled_for < week_end,
                    PostTarget.status.not_in(_ACTIVE_TARGETS),
                )
            )
            limit = min(
                campaign.max_per_week or config.max_campana_semana, config.max_campana_semana
            )
            out.append(
                CampaignCandidate(
                    id=campaign.id,
                    name=campaign.name,
                    priority=campaign.priority,
                    max_per_week=limit,
                    used_this_week=int(used or 0),
                    media_ids=frozenset(names),
                    product_names=names,
                    promotion_id=promotion_id,
                    blocked_reason=blocked,
                    platforms=_platforms(campaign.platforms),
                    description=campaign.description,
                )
            )
        return out

    def _promotion_for(self, campaign_id: int, at: datetime) -> tuple[int | None, str | None]:
        promos = self._session.scalars(
            select(Promotion)
            .where(Promotion.campaign_id == campaign_id, Promotion.active.is_(True))
            .order_by(Promotion.valid_to, Promotion.id)
        ).all()
        if not promos:
            return None, None
        valid = [p for p in promos if p.valid_from <= at <= p.valid_to]
        if valid:
            return valid[0].id, None
        return None, "todas sus promociones están vencidas o todavía no empiezan"

    # ------------------------------------------------------------------ reglas del administrador
    def admin_rules(self) -> list[AdminRule]:
        rows = self._session.scalars(
            select(PriorityRule)
            .where(PriorityRule.active.is_(True), PriorityRule.protected.is_(True))
            .order_by(PriorityRule.id)
        )
        rules: list[AdminRule] = []
        for row in rows:
            params = row.params if isinstance(row.params, dict) else {}
            if params.get("tipo") != ADMIN_RULE_TYPE:
                continue
            action = params.get("accion")
            slug = params.get("categoria")
            if action not in ("excluir", "preferir") or not isinstance(slug, str):
                continue
            days = params.get("dias_semana")
            slot = params.get("franja")
            factor = params.get("factor", 2.0)
            rules.append(
                AdminRule(
                    name=row.name,
                    action=action,
                    category_slug=slug,
                    weekdays=(
                        frozenset(int(d) for d in days)
                        if isinstance(days, list) and all(isinstance(d, int) for d in days)
                        else None
                    ),
                    slot_label=slot if slot in ("manana", "tarde") else None,
                    factor=float(factor) if isinstance(factor, int | float) and factor > 0 else 2.0,
                )
            )
        return rules

    # ------------------------------------------------------------------ altas
    def add_post(
        self,
        *,
        media_id: int | None,
        campaign_id: int | None,
        promotion_id: int | None,
        category_id: int | None,
        caption: str | None,
        hashtags: Sequence[str],
        extra: dict[str, Any],
    ) -> Post:
        post = Post(
            media_id=media_id,
            campaign_id=campaign_id,
            promotion_id=promotion_id,
            category_id=category_id,
            caption=caption,
            hashtags=list(hashtags),
            extra=extra,
        )
        self._session.add(post)
        self._session.flush()
        return post

    def add_target(
        self,
        *,
        post_id: int,
        platform: Platform,
        scheduled_for: datetime,
        simulated: bool,
        omitted_reason: str | None = None,
    ) -> PostTarget:
        target = PostTarget(
            post_id=post_id,
            platform=platform,
            scheduled_for=scheduled_for,
            is_simulated=simulated,
            status=S.OMITIDO if omitted_reason else S.PENDIENTE,
            error_code="omitida" if omitted_reason else None,
            error_message=omitted_reason,
        )
        self._session.add(target)
        self._session.flush()
        return target

    # ------------------------------------------------------------------ calendario (panel)
    def targets_between(self, start: datetime, end: datetime) -> list[PostRow]:
        stmt = (
            select(PostTarget, Post, Campaign.name, MediaFile.drive_file_id)
            .join(Post, Post.id == PostTarget.post_id)
            .outerjoin(Campaign, Campaign.id == Post.campaign_id)
            .outerjoin(MediaFile, MediaFile.id == Post.media_id)
            .where(PostTarget.scheduled_for >= start, PostTarget.scheduled_for < end)
            .order_by(PostTarget.scheduled_for, PostTarget.id)
        )
        return [PostRow(t, p, c, m) for t, p, c, m in self._session.execute(stmt).all()]


def _platforms(raw: list[str] | None) -> tuple[Platform, ...] | None:
    if not raw:
        return None
    wanted = {name.upper() for name in raw}
    return tuple(p for p in Platform if p.value in wanted)
