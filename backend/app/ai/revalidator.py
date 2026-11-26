"""El validador de texto como ``Revalidator`` del motor de automatización (T-44, F5-03).

Se ejecuta otra vez sobre el texto FINAL justo antes de publicar: si algo falla, el post pasa a
``OMITIDO`` con el motivo. Los datos autorizados se reconstruyen en ese momento (promoción
vigente según ``now``), de modo que una promoción que venció entre la generación y la
publicación hace fallar las cifras que dependían de ella.

Enchufe::

    revalidators = [
        PromotionCampaignRevalidator(),
        CopyRevalidator(CopyValidator(clock), DbFactsProvider(base_facts)),
    ]
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.models import AuthorizedFacts, PromotionFact
from app.ai.validators import CopyValidator
from app.automation.revalidation import OK, PublishContext, RevalidationResult
from app.models.campaigns import CampaignProduct, Promotion

FactsProvider = Callable[[Session, PublishContext, datetime], AuthorizedFacts]


class DbFactsProvider:
    """Datos autorizados = base (configuración y versión aprobada del documento) + promoción."""

    def __init__(self, base: AuthorizedFacts | Callable[[], AuthorizedFacts]) -> None:
        self._base = base

    def __call__(self, session: Session, ctx: PublishContext, now: datetime) -> AuthorizedFacts:
        base = self._base() if callable(self._base) else self._base
        if ctx.campaign_id is not None and session is not None:
            # C-01: los nombres de producto de la campaña autorizan sus propios números.
            names = session.scalars(
                select(CampaignProduct.name).where(CampaignProduct.campaign_id == ctx.campaign_id)
            ).all()
            if names:
                merged = tuple(dict.fromkeys((*base.product_names, *names)))
                base = dataclasses.replace(base, product_names=merged)
        if ctx.promotion_id is None:
            return base
        promo = session.get(Promotion, ctx.promotion_id)
        if promo is None:
            return base
        fact = PromotionFact(
            title=promo.title,
            authorized_conditions=promo.authorized_conditions,
            valid_from=promo.valid_from,
            valid_to=promo.valid_to,
            active=promo.active,
        )
        return dataclasses.replace(base, promotions=(*base.promotions, fact))


class CopyRevalidator:
    """Adaptador ``Revalidator``: el ``CopyValidator`` sobre el texto final del destino."""

    def __init__(self, validator: CopyValidator, facts_provider: FactsProvider) -> None:
        self._validator = validator
        self._facts_provider = facts_provider

    def check(self, session: Session, ctx: PublishContext, now: datetime) -> RevalidationResult:
        caption = ctx.caption or ""
        if not caption.strip() and not ctx.hashtags:
            return OK
        facts = self._facts_provider(session, ctx, now)
        report = self._validator.validate(
            ctx.platform,
            caption,
            "",
            list(ctx.hashtags),
            facts,
            now=now,
            require_cta=False,
        )
        if report.ok:
            return OK
        return RevalidationResult(False, f"El texto no pasó la revisión final: {report.summary}")
