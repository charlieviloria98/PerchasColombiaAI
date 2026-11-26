"""Revalidación en el momento de publicar (T-44, F2-06).

Cada ``Revalidator`` puede vetar la publicación con un motivo. Hoy existe la de vigencia de
promociones y campañas; las Fases 3 y 5 enchufarán aquí la versión aprobada del documento maestro
y el validador de texto (se ejecutarán otra vez sobre el texto final).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.core.config import TIMEZONE
from app.models.campaigns import Campaign, Promotion
from app.models.enums import CampaignStatus, Platform


@dataclass(frozen=True)
class PublishContext:
    """Datos del destino que se va a publicar (sin ligarse a una sesión)."""

    job_id: str
    post_id: int
    target_id: int
    platform: Platform
    caption: str | None
    hashtags: tuple[str, ...]
    media_id: int | None
    promotion_id: int | None
    campaign_id: int | None
    scheduled_for: datetime | None


@dataclass(frozen=True)
class RevalidationResult:
    ok: bool
    reason: str = ""


OK = RevalidationResult(True)


class Revalidator(Protocol):
    def check(self, session: Session, ctx: PublishContext, now: datetime) -> RevalidationResult: ...


class PromotionCampaignRevalidator:
    """Vigencia de la promoción y de la campaña del post, con el reloj inyectado."""

    def __init__(self, timezone: str = TIMEZONE) -> None:
        self._tz = ZoneInfo(timezone)

    def check(self, session: Session, ctx: PublishContext, now: datetime) -> RevalidationResult:
        if ctx.promotion_id is not None:
            promo = session.get(Promotion, ctx.promotion_id)
            if promo is None or not promo.active:
                return RevalidationResult(False, "La promoción ya no está activa.")
            if now > promo.valid_to:
                return RevalidationResult(
                    False, f"La promoción «{promo.title}» ya caducó y no se publicará."
                )
            if now < promo.valid_from:
                return RevalidationResult(False, f"La promoción «{promo.title}» aún no empieza.")
        if ctx.campaign_id is not None:
            campaign = session.get(Campaign, ctx.campaign_id)
            if campaign is not None:
                if campaign.status is CampaignStatus.FINALIZADA:
                    return RevalidationResult(
                        False, f"La campaña «{campaign.name}» ya finalizó y no se publicará."
                    )
                if (
                    campaign.ends_on is not None
                    and now.astimezone(self._tz).date() > campaign.ends_on
                ):
                    return RevalidationResult(
                        False, f"La campaña «{campaign.name}» ya terminó y no se publicará."
                    )
        return OK


def run_revalidators(
    revalidators: Sequence[Revalidator], session: Session, ctx: PublishContext, now: datetime
) -> RevalidationResult:
    for revalidator in revalidators:
        result = revalidator.check(session, ctx, now)
        if not result.ok:
            return result
    return OK
