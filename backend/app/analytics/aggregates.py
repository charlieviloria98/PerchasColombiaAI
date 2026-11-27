"""Agregados de métricas por red, categoría, franja, foto/video y campaña (+ comparaciones)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Final, Literal

from sqlalchemy import ColumnElement, or_, select
from sqlalchemy.orm import Session

from app.analytics.domain import METRIC_KEYS, METRIC_LABELS
from app.analytics.periods import Period, previous_period
from app.core.clock import to_local
from app.models.ai_analytics import Metric
from app.models.campaigns import Campaign
from app.models.content import ContentCategory, MediaFile
from app.models.enums import MediaType, PublishStatus
from app.models.publishing import Post, PostTarget
from app.services.assisted_ports import ASSISTED_EXTERNAL_PREFIX

GroupBy = Literal["red", "categoria", "franja", "tipo", "campana"]
GROUPINGS: Final[tuple[GroupBy, ...]] = ("red", "categoria", "franja", "tipo", "campana")
NO_DATA_KEY: Final[str] = "sin_dato"


def slot_of(moment: datetime) -> str:
    hour = to_local(moment).hour
    return "manana" if hour < 12 else "tarde" if hour < 18 else "noche"


@dataclass
class TargetFact:
    target_id: int
    platform: str  # minúsculas: 'instagram', ...
    category: str
    campaign: str
    media_type: str  # 'foto' | 'video' | 'sin_dato'
    slot: str
    published_at: datetime
    simulated: bool
    metrics: dict[str, float] = field(default_factory=dict)  # solo valores DISPONIBLES

    @property
    def has_data(self) -> bool:
        return bool(self.metrics)

    def key(self, by: GroupBy) -> str:
        return {
            "red": self.platform,
            "categoria": self.category,
            "franja": self.slot,
            "tipo": self.media_type,
            "campana": self.campaign,
        }[by]


@dataclass
class GroupStats:
    clave: str
    publicaciones: int = 0
    con_datos: int = 0
    totales: dict[str, float] = field(default_factory=dict)
    #: cuántas publicaciones aportaron cada métrica (para promedios honestos)
    muestras: dict[str, int] = field(default_factory=dict)

    def add(self, fact: TargetFact) -> None:
        self.publicaciones += 1
        if fact.has_data:
            self.con_datos += 1
        for name, value in fact.metrics.items():
            self.totales[name] = self.totales.get(name, 0.0) + value
            self.muestras[name] = self.muestras.get(name, 0) + 1

    def total(self, name: str) -> float | None:
        return self.totales.get(name)

    def average(self, name: str) -> float | None:
        n = self.muestras.get(name, 0)
        return None if n == 0 else self.totales[name] / n

    @property
    def engagement_rate(self) -> float | None:
        reach = self.totales.get("reach")
        interactions = self.totales.get("interactions")
        if not reach or interactions is None:
            return None
        return interactions / reach

    def to_dict(self) -> dict[str, object]:
        out: dict[str, object] = {
            "clave": self.clave,
            "publicaciones": self.publicaciones,
            "con_datos": self.con_datos,
        }
        for name in METRIC_KEYS:
            value = self.totales.get(name)
            out[METRIC_LABELS[name]] = None if value is None else round(value)
        rate = self.engagement_rate
        out["tasa_interaccion"] = None if rate is None else round(rate, 4)
        return out


def is_real_publication() -> ColumnElement[bool]:
    """F-12: los destinos asistidos (``asistido-…``) no son publicaciones reales: no cuentan."""
    return or_(
        PostTarget.external_id.is_(None),
        ~PostTarget.external_id.startswith(ASSISTED_EXTERNAL_PREFIX),
    )


def load_facts(session: Session, start: datetime, end: datetime) -> list[TargetFact]:
    """Destinos PUBLICADOS en ``[start, end)`` con su ÚLTIMA métrica disponible por nombre."""
    rows = session.execute(
        select(PostTarget, Post, MediaFile, ContentCategory, Campaign)
        .join(Post, Post.id == PostTarget.post_id)
        .outerjoin(MediaFile, MediaFile.id == Post.media_id)
        .outerjoin(ContentCategory, ContentCategory.id == Post.category_id)
        .outerjoin(Campaign, Campaign.id == Post.campaign_id)
        .where(
            PostTarget.status == PublishStatus.PUBLICADO,
            PostTarget.published_at.is_not(None),
            PostTarget.published_at >= start,
            PostTarget.published_at < end,
            is_real_publication(),
        )
        .order_by(PostTarget.published_at)
    ).all()
    facts: dict[int, TargetFact] = {}
    media_categories: dict[int, int] = {}
    for target, _post, media, category, campaign in rows:
        if target.published_at is None:
            continue
        category_name = category.name if category is not None else None
        if category_name is None and media is not None and media.category_id is not None:
            media_categories[target.id] = media.category_id
        if media is None:
            media_type = NO_DATA_KEY
        else:
            media_type = "foto" if media.media_type is MediaType.IMAGEN else "video"
        facts[target.id] = TargetFact(
            target_id=target.id,
            platform=target.platform.value.lower(),
            category=category_name or NO_DATA_KEY,
            campaign=campaign.name if campaign is not None else NO_DATA_KEY,
            media_type=media_type,
            slot=slot_of(target.published_at),
            published_at=target.published_at,
            simulated=target.is_simulated,
        )
    if media_categories:
        names = {
            row[0]: row[1]
            for row in session.execute(
                select(ContentCategory.id, ContentCategory.name).where(
                    ContentCategory.id.in_(set(media_categories.values()))
                )
            )
        }
        for target_id, category_id in media_categories.items():
            if category_id in names:
                facts[target_id].category = names[category_id]
    if not facts:
        return []
    metric_rows = session.execute(
        select(Metric.post_target_id, Metric.name, Metric.value, Metric.available)
        .where(Metric.post_target_id.in_(list(facts)))
        .order_by(Metric.captured_at, Metric.id)
    ).all()
    latest: dict[tuple[int, str], float | None] = {}
    for target_id, name, value, available in metric_rows:
        latest[(target_id, name)] = value if available and value is not None else None
    for (target_id, name), value in latest.items():
        if value is not None and name in METRIC_LABELS:
            facts[target_id].metrics[name] = value
    return list(facts.values())


def group(facts: Iterable[TargetFact], by: GroupBy) -> list[GroupStats]:
    groups: dict[str, GroupStats] = defaultdict(lambda: GroupStats(""))
    for fact in facts:
        key = fact.key(by)
        if key not in groups:
            groups[key] = GroupStats(key)
        groups[key].add(fact)
    return sorted(groups.values(), key=lambda g: (-g.publicaciones, g.clave))


def totals(facts: Iterable[TargetFact]) -> GroupStats:
    stats = GroupStats("total")
    for fact in facts:
        stats.add(fact)
    return stats


def pct_change(current: float | None, previous: float | None) -> float | None:
    """Variación porcentual; ``None`` si no hay base de comparación."""
    if current is None or previous is None or previous == 0:
        return None
    return round((current - previous) / previous * 100, 1)


def comparison(current: GroupStats, previous: GroupStats) -> dict[str, object]:
    out: dict[str, object] = {
        "publicaciones_pct": pct_change(current.publicaciones, previous.publicaciones),
    }
    for name in METRIC_KEYS:
        out[f"{METRIC_LABELS[name]}_pct"] = pct_change(current.total(name), previous.total(name))
    out["tasa_interaccion_pp"] = (
        None
        if current.engagement_rate is None or previous.engagement_rate is None
        else round((current.engagement_rate - previous.engagement_rate) * 100, 2)
    )
    return out


def period_report_data(session: Session, period: Period) -> dict[str, object]:
    """Todos los agregados de un periodo y su comparación con el anterior."""
    facts = load_facts(session, period.start, period.end)
    prev = previous_period(period)
    prev_facts = load_facts(session, prev.start, prev.end)
    current_total = totals(facts)
    previous_total = totals(prev_facts)
    return {
        "periodo": {
            "tipo": period.kind,
            "etiqueta": period.label,
            "inicio": period.first_day.isoformat(),
            "fin": period.last_day.isoformat(),
        },
        "totales": current_total.to_dict(),
        "por_red": [g.to_dict() for g in group(facts, "red")],
        "por_categoria": [g.to_dict() for g in group(facts, "categoria")],
        "por_franja": [g.to_dict() for g in group(facts, "franja")],
        "por_tipo": [g.to_dict() for g in group(facts, "tipo")],
        "por_campana": [g.to_dict() for g in group(facts, "campana")],
        "anterior": {"etiqueta": prev.label, "totales": previous_total.to_dict()},
        "comparacion": comparison(current_total, previous_total),
        "simulado": bool(facts) and all(f.simulated for f in facts),
    }
