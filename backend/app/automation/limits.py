"""Límites duros de publicación, verificados JUSTO antes de publicar y contando en la BD.

* Contenidos originales por día local (Bogotá): ``<= max_contenidos_dia`` (tope duro 8).
* Publicaciones por plataforma en 24 h móviles: ``<= max_por_red_dia`` (tope duro 8).
* Separación mínima de 60 min entre publicaciones de la misma plataforma.
* Topes subidos de 4 y 3 a 8 por decisión del dueño (2026-11-28).

Nada se cuenta en memoria: se consulta ``post_targets`` en cada decisión (las publicaciones en
curso, ``PROCESANDO``, también cuentan para no pasarse por una carrera entre workers).
"""

from __future__ import annotations

import enum
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.automation.config import ConfigReader, EffectiveLimits
from app.automation.constants import HARD_MIN_SEPARATION, KEY_HEARTBEAT
from app.automation.db import read_session
from app.automation.pause import parse_iso
from app.automation.slots import SlotCalendar
from app.core.clock import Clock
from app.models.config_models import Setting
from app.models.enums import PublishStatus as S
from app.models.publishing import PostTarget


class LimitVerdict(enum.StrEnum):
    PERMITIDO = "PERMITIDO"
    APLAZAR = "APLAZAR"
    OMITIR = "OMITIR"


@dataclass(frozen=True)
class LimitDecision:
    verdict: LimitVerdict
    reason: str = ""
    until: datetime | None = None

    @property
    def allowed(self) -> bool:
        return self.verdict is LimitVerdict.PERMITIDO


ALLOW = LimitDecision(LimitVerdict.PERMITIDO)


class LimitChecker:
    def __init__(
        self,
        factory: sessionmaker[Session],
        clock: Clock,
        config: ConfigReader,
    ) -> None:
        self._factory = factory
        self._clock = clock
        self._config = config

    # ------------------------------------------------------------------ consultas en BD
    @staticmethod
    def _published_or_in_flight(since: datetime, until: datetime) -> ColumnElement[bool]:
        published = (
            (PostTarget.status == S.PUBLICADO)
            & (PostTarget.published_at >= since)
            & (PostTarget.published_at < until)
        )
        return published | (PostTarget.status == S.PROCESANDO)

    def posts_today(
        self, session: Session, calendar: SlotCalendar, now: datetime, exclude_target_id: int
    ) -> set[int]:
        """IDs de posts con otra publicación hoy (día local) o en curso."""
        start, end = calendar.day_bounds(now)
        rows = session.scalars(
            select(PostTarget.post_id).where(
                PostTarget.id != exclude_target_id, self._published_or_in_flight(start, end)
            )
        )
        return set(rows)

    @staticmethod
    def effective_now(session: Session, now: datetime) -> datetime:
        """M-01: "ahora" que no retrocede nunca.

        Es el mayor entre el reloj, la marca de agua persistida por el latido del motor y la
        última publicación conocida. Un reloj retrasado (NTP, zona, manipulación, saltos
        sucesivos pequeños) no puede dejar "en el futuro" las publicaciones recientes y así
        saltarse la separación de 60 min ni el tope de 8 en 24 h.
        """
        effective = now
        row = session.get(Setting, KEY_HEARTBEAT)
        if row is not None and isinstance(row.value, dict):
            mark = parse_iso(row.value.get("watermark"))
            if mark is not None and mark > effective:
                effective = mark
        newest = session.scalar(
            select(func.max(PostTarget.published_at)).where(PostTarget.status == S.PUBLICADO)
        )
        if newest is not None and newest > effective:
            effective = newest
        return effective

    def stamp_now(self) -> datetime:
        """R-01: instante con el que se sella ``published_at``.

        Es ``effective_now`` (nunca menor que la marca de agua): así una publicación hecha con
        el reloj corregido tras un salto hacia adelante sigue contando como "reciente" para la
        separación de 60 min y el tope de 8 en 24 h, hasta que el reloj real supere la marca.
        """
        with read_session(self._factory) as session:
            return self.effective_now(session, self._clock.now())

    def check(self, target_id: int) -> LimitDecision:
        """Decide si ``target_id`` puede publicarse AHORA (cuenta en la BD)."""
        now = self._clock.now()
        limits = self._config.limits()
        calendar = SlotCalendar(self._config.schedule())
        with read_session(self._factory) as session:
            target = session.get(PostTarget, target_id)
            if target is None:
                return LimitDecision(LimitVerdict.OMITIR, "el destino de publicación ya no existe")
            now = self.effective_now(session, now)
            return self._decide(session, target, limits, calendar, now)

    def _decide(
        self,
        session: Session,
        target: PostTarget,
        limits: EffectiveLimits,
        calendar: SlotCalendar,
        now: datetime,
    ) -> LimitDecision:
        if limits.max_contenidos_dia == 0 or limits.max_por_red_dia == 0:
            return LimitDecision(
                LimitVerdict.OMITIR, "la publicación está desactivada (límite configurado en 0)"
            )
        # 1) contenidos originales del día local (otro destino del mismo post no suma)
        others = self.posts_today(session, calendar, now, target.id)
        if target.post_id not in others and len(others) >= limits.max_contenidos_dia:
            _, end = calendar.day_bounds(now)
            return LimitDecision(
                LimitVerdict.APLAZAR,
                f"límite de {limits.max_contenidos_dia} contenidos por día alcanzado",
                calendar.next_slot_at_or_after(end),
            )
        # 2) publicaciones de la plataforma en 24 h móviles (sin contarse a sí mismo)
        window_start = now - timedelta(hours=24)
        rows = session.execute(
            select(PostTarget.id, PostTarget.status, PostTarget.published_at).where(
                PostTarget.platform == target.platform,
                PostTarget.id != target.id,
                ((PostTarget.status == S.PUBLICADO) & (PostTarget.published_at >= window_start))
                | (PostTarget.status == S.PROCESANDO),
            )
        ).all()
        if len(rows) >= limits.max_por_red_dia:
            stamps = sorted(r.published_at for r in rows if r.published_at is not None)
            free_at = (
                stamps[len(stamps) - limits.max_por_red_dia] + timedelta(hours=24)
                if len(stamps) >= limits.max_por_red_dia
                else now + timedelta(hours=1)
            )
            return LimitDecision(
                LimitVerdict.APLAZAR,
                (
                    f"límite de {limits.max_por_red_dia} publicaciones en 24 h en "
                    f"{target.platform.value}"
                ),
                calendar.next_slot_at_or_after(max(free_at, now)),
            )
        # 3) separación mínima de 60 min
        in_flight = any(r.status is S.PROCESANDO for r in rows)
        last = max((r.published_at for r in rows if r.published_at is not None), default=None)
        if in_flight:
            return LimitDecision(
                LimitVerdict.APLAZAR,
                f"hay otra publicación de {target.platform.value} en curso",
                now + HARD_MIN_SEPARATION,
            )
        if last is not None and now - last < HARD_MIN_SEPARATION:
            return LimitDecision(
                LimitVerdict.APLAZAR,
                f"separación mínima de 60 min en {target.platform.value}",
                last + HARD_MIN_SEPARATION,
            )
        return ALLOW
