"""Resumen del dashboard (``GET /api/dashboard/summary``) y estadísticas (``GET /api/stats``)."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analytics.aggregates import group, load_facts
from app.analytics.periods import local_today, week_period
from app.core.clock import Clock, to_local
from app.core.config import TIMEZONE
from app.core.real_mode import RealModeFn
from app.models.ai_analytics import AIUsageDaily
from app.models.audit import ErrorLog
from app.models.enums import PublishStatus
from app.models.publishing import PostTarget
from app.schemas.ai import COP_PER_USD
from app.schemas.analytics import (
    DashboardSummary,
    DayCount,
    NetworkStat,
    SeriesPoint,
    StatsResponse,
)
from app.services.assisted_ports import is_assisted_external_id
from app.services.budget_service import BudgetService
from app.services.posts_service import PostsService

_TZ = ZoneInfo(TIMEZONE)
DEFAULT_STATS_DAYS = 30
MAX_STATS_DAYS = 366
_PENDING_STATUSES = ("PENDIENTE", "PENDIENTE_APROBACION", "PROGRAMADO", "REPROGRAMADO")


def _bounds(first: date, last: date) -> tuple[datetime, datetime]:
    start = datetime.combine(first, time.min, tzinfo=_TZ).astimezone(UTC)
    end = datetime.combine(last + timedelta(days=1), time.min, tzinfo=_TZ).astimezone(UTC)
    return start, end


def _pending_statuses() -> list[PublishStatus]:
    """Estados "en espera"; tolera que ``PENDIENTE_APROBACION`` aún no exista en el enum."""
    return [PublishStatus(name) for name in _PENDING_STATUSES if name in PublishStatus.__members__]


class DashboardService:
    def __init__(self, session: Session, clock: Clock, *, real_mode: bool | RealModeFn) -> None:
        self._session = session
        self._clock = clock
        self._real_mode = real_mode

    # ------------------------------------------------------------------ resumen
    def summary(self) -> DashboardSummary:
        today = local_today(self._clock)
        day_start, day_end = _bounds(today, today)
        week = week_period(today)
        now = self._clock.now()

        todays = self._session.scalar(
            select(func.count(PostTarget.id)).where(
                PostTarget.status != PublishStatus.OMITIDO,
                func.coalesce(PostTarget.published_at, PostTarget.scheduled_for) >= day_start,
                func.coalesce(PostTarget.published_at, PostTarget.scheduled_for) < day_end,
            )
        )
        scheduled_week = self._session.scalar(
            select(func.count(PostTarget.id)).where(
                PostTarget.status.in_(_pending_statuses()),
                PostTarget.scheduled_for >= now,
                PostTarget.scheduled_for < week.end,
            )
        )
        failed = self._session.scalar(
            select(func.count(ErrorLog.id)).where(ErrorLog.resolved.is_(False))
        )
        budget = BudgetService(self._session, self._clock).current()
        upcoming = PostsService(self._session, real_mode=self._real_mode).list(
            q=None, red=None, estado="programado", orden="fecha:asc", page=1, page_size=5
        )
        return DashboardSummary(
            publicaciones_hoy=int(todays or 0),
            programadas_semana=int(scheduled_week or 0),
            fallidas_por_revisar=int(failed or 0),
            consumo_ia_mes_cop=self._ai_month_cop(today),
            presupuesto_publicidad_usado_cop=budget.usado_cop or 0,
            presupuesto_publicidad_semanal_cop=budget.semanal_cop,
            proximas=upcoming.items,
            por_dia=self._published_per_day(today),
        )

    def _ai_month_cop(self, today: date) -> int:
        first = today.replace(day=1)
        nxt = date(first.year + (first.month == 12), first.month % 12 + 1, 1)
        micro = self._session.scalar(
            select(func.coalesce(func.sum(AIUsageDaily.cost_micro_usd), 0)).where(
                AIUsageDaily.day >= first, AIUsageDaily.day < nxt
            )
        )
        return round(int(micro or 0) / 1_000_000 * COP_PER_USD)

    def _published_per_day(self, today: date) -> list[DayCount]:
        first = today - timedelta(days=6)
        start, end = _bounds(first, today)
        counts: dict[date, int] = defaultdict(int)
        manual: dict[date, int] = defaultdict(int)
        moments = self._session.execute(
            select(PostTarget.published_at, PostTarget.external_id).where(
                PostTarget.status == PublishStatus.PUBLICADO,
                PostTarget.published_at >= start,
                PostTarget.published_at < end,
            )
        )
        for moment, external_id in moments:
            if moment is None:
                continue
            if is_assisted_external_id(external_id):  # F-12: no es una publicación real
                manual[to_local(moment).date()] += 1
            else:
                counts[to_local(moment).date()] += 1
        return [
            DayCount(
                dia=(first + timedelta(days=i)).isoformat(),
                publicadas=counts[first + timedelta(days=i)],
                listas_a_mano=manual[first + timedelta(days=i)],
            )
            for i in range(7)
        ]

    # ------------------------------------------------------------------ estadísticas
    def stats(self, since: date | None = None, until: date | None = None) -> StatsResponse:
        last = until or local_today(self._clock)
        first = since or last - timedelta(days=DEFAULT_STATS_DAYS - 1)
        start, end = _bounds(first, last)
        facts = load_facts(self._session, start, end)
        per_network: list[NetworkStat] = []
        for stats in group(facts, "red"):
            if stats.con_datos == 0:
                continue  # sin lecturas no se inventan ceros
            per_network.append(
                NetworkStat(
                    red=stats.clave,  # type: ignore[arg-type]
                    alcance=round(stats.total("reach") or 0),
                    interacciones=round(stats.total("interactions") or 0),
                    clics=round(stats.total("clicks") or 0),
                )
            )
        series: dict[date, dict[str, Any]] = defaultdict(dict)
        for fact in facts:
            reach = fact.metrics.get("reach")
            if reach is None:
                continue
            day = to_local(fact.published_at).date()
            series[day][fact.platform] = series[day].get(fact.platform, 0) + round(reach)
        return StatsResponse(
            por_red=per_network,
            serie=[
                SeriesPoint(dia=day.isoformat(), **values) for day, values in sorted(series.items())
            ],
        )
