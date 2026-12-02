"""Búsqueda de hueco: franja + 90 min, anticipación, horizonte, topes por día y por red."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.automation.config import EffectiveLimits
from app.automation.slots import ScheduleConfig
from app.core.clock import to_local
from app.fuentes import constants as k
from app.fuentes.repository import FuentesConfig
from app.fuentes.scheduling import find_free_time
from app.models.enums import Platform
from app.models.publishing import Post, PostTarget

# 2027-02-15 06:00 en Bogotá.
NOW = datetime(2027, 2, 15, 11, 0, tzinfo=UTC)
SCHEDULE = ScheduleConfig(("08:30", "13:30", "19:00"))
LIMITS = EffectiveLimits(8, 8, 1)
IG = (Platform.INSTAGRAM,)


def _target(
    session: Session, platform: Platform, when: datetime, extra: dict[str, Any] | None = None
) -> None:
    post = Post(caption="x", extra=extra or {"origen": "planificador"})
    session.add(post)
    session.flush()
    session.add(PostTarget(post_id=post.id, platform=platform, scheduled_for=when))
    session.flush()


def test_primer_hueco_es_franja_mas_90_minutos_y_respeta_anticipacion(session: Session) -> None:
    slot = find_free_time(session, SCHEDULE, LIMITS, IG, NOW)
    # 12 h de anticipación -> no antes de las 18:00 Bogotá (23:00 UTC): 19:00 + 90 min = 20:30.
    assert slot == datetime(2027, 2, 16, 1, 30, tzinfo=UTC)


def test_horizonte_maximo(session: Session) -> None:
    cfg = FuentesConfig(anticipacion_min_horas=12, horizonte_max_dias=1)
    assert find_free_time(session, SCHEDULE, LIMITS, IG, NOW, cfg) is not None
    cfg = FuentesConfig(anticipacion_min_horas=30, horizonte_max_dias=1)
    assert find_free_time(session, SCHEDULE, LIMITS, IG, NOW, cfg) is None


def test_separacion_de_60_minutos_en_la_misma_red(session: Session) -> None:
    first = find_free_time(session, SCHEDULE, LIMITS, IG, NOW)
    assert first is not None
    _target(session, Platform.INSTAGRAM, first + timedelta(minutes=30))
    second = find_free_time(session, SCHEDULE, LIMITS, IG, NOW)
    assert second is not None and abs(second - (first + timedelta(minutes=30))) >= timedelta(
        minutes=60
    )
    # Otra red no se ve afectada.
    assert find_free_time(session, SCHEDULE, LIMITS, (Platform.FACEBOOK,), NOW) == first


def test_tope_diario_de_contenidos(session: Session) -> None:
    first = find_free_time(session, SCHEDULE, LIMITS, IG, NOW)
    assert first is not None
    _target(session, Platform.FACEBOOK, first - timedelta(hours=3))  # otro contenido ese día
    limits = EffectiveLimits(1, 8, 1)
    later = find_free_time(session, SCHEDULE, limits, IG, NOW)
    assert later is not None and later - first >= timedelta(hours=3)


def test_tope_por_red_en_24_horas(session: Session) -> None:
    first = find_free_time(session, SCHEDULE, LIMITS, IG, NOW)
    assert first is not None
    _target(session, Platform.INSTAGRAM, first - timedelta(hours=10))
    limits = EffectiveLimits(8, 1, 1)
    later = find_free_time(session, SCHEDULE, limits, IG, NOW)
    assert later is not None and later - (first - timedelta(hours=10)) >= timedelta(hours=24)


def test_tope_diario_de_piezas_de_fuentes(session: Session) -> None:
    first = find_free_time(session, SCHEDULE, LIMITS, IG, NOW)
    assert first is not None
    fuente = {"origen": k.EXTRA_ORIGIN}
    _target(session, Platform.FACEBOOK, first - timedelta(hours=5), fuente)
    cfg = FuentesConfig(max_piezas_por_dia=1)
    later = find_free_time(session, SCHEDULE, LIMITS, IG, NOW, cfg)
    assert later is not None
    assert to_local(later).date() > to_local(first).date()


def test_huecos_ya_elegidos_en_la_misma_lectura(session: Session) -> None:
    first = find_free_time(session, SCHEDULE, LIMITS, IG, NOW)
    assert first is not None
    second = find_free_time(session, SCHEDULE, LIMITS, IG, NOW, taken=[first])
    assert second is not None and second != first
