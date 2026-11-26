"""Acceso a campañas, productos y promociones (solo ORM)."""

from __future__ import annotations

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models.campaigns import Campaign, Promotion
from app.models.content import ContentCategory, MediaFile
from app.models.enums import CampaignStatus
from app.models.publishing import Post


class CampaignRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def page(
        self, *, status: CampaignStatus | None, page: int, page_size: int
    ) -> tuple[list[Campaign], int]:
        conditions = [Campaign.status == status] if status is not None else []
        total = self._session.scalar(select(func.count(Campaign.id)).where(*conditions))
        rows = self._session.scalars(
            select(Campaign)
            .where(*conditions)
            .order_by(Campaign.starts_on.desc(), Campaign.id.desc())
            .limit(page_size)
            .offset((page - 1) * page_size)
        ).all()
        return list(rows), int(total or 0)

    def get(self, campaign_id: int) -> Campaign | None:
        return self._session.scalars(
            select(Campaign)
            .where(Campaign.id == campaign_id)
            .options(selectinload(Campaign.products))
        ).first()

    def add(self, campaign: Campaign) -> Campaign:
        self._session.add(campaign)
        self._session.flush()
        return campaign

    def delete(self, campaign: Campaign) -> None:
        self._session.delete(campaign)
        self._session.flush()

    def has_posts(self, campaign_id: int) -> bool:
        return (
            self._session.scalar(select(func.count(Post.id)).where(Post.campaign_id == campaign_id))
            or 0
        ) > 0

    def ended_active(self, today: date) -> list[Campaign]:
        return list(
            self._session.scalars(
                select(Campaign).where(
                    Campaign.status == CampaignStatus.ACTIVA,
                    Campaign.ends_on.is_not(None),
                    Campaign.ends_on < today,
                )
            )
        )

    # ------------------------------------------------------------------ productos
    def media_by_drive_id(self, drive_file_id: str) -> MediaFile | None:
        return self._session.scalars(
            select(MediaFile).where(MediaFile.drive_file_id == drive_file_id)
        ).first()

    def media_drive_id(self, media_id: int | None) -> str | None:
        if media_id is None:
            return None
        return self._session.scalar(select(MediaFile.drive_file_id).where(MediaFile.id == media_id))

    def category(self, key: str) -> ContentCategory | None:
        folded = key.strip().lower()
        return self._session.scalars(
            select(ContentCategory).where(
                (func.lower(ContentCategory.slug) == folded)
                | (func.lower(ContentCategory.name) == folded)
            )
        ).first()

    def category_slug(self, category_id: int | None) -> str | None:
        if category_id is None:
            return None
        return self._session.scalar(
            select(ContentCategory.slug).where(ContentCategory.id == category_id)
        )

    # ------------------------------------------------------------------ promociones
    def promotions(self, campaign_id: int) -> list[Promotion]:
        return list(
            self._session.scalars(
                select(Promotion)
                .where(Promotion.campaign_id == campaign_id)
                .order_by(Promotion.valid_from, Promotion.id)
            )
        )

    def promotion(self, campaign_id: int, promotion_id: int) -> Promotion | None:
        return self._session.scalars(
            select(Promotion).where(
                Promotion.id == promotion_id, Promotion.campaign_id == campaign_id
            )
        ).first()

    def add_promotion(self, promotion: Promotion) -> Promotion:
        self._session.add(promotion)
        self._session.flush()
        return promotion

    def delete_promotion(self, promotion: Promotion) -> None:
        self._session.delete(promotion)
        self._session.flush()

    def promotion_in_use(self, promotion_id: int) -> bool:
        return (
            self._session.scalar(
                select(func.count(Post.id)).where(Post.promotion_id == promotion_id)
            )
            or 0
        ) > 0
