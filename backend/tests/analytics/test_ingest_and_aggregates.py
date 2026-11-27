"""Ingesta de métricas, registro manual y agregados (RF-20, F9-xx)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.analytics.aggregates import (
    comparison,
    group,
    load_facts,
    pct_change,
    period_report_data,
    totals,
)
from app.analytics.domain import MetricsReading, MetricsUnavailableError, PostRef
from app.analytics.ingest import MetricsIngestService, record_manual_metrics
from app.analytics.periods import last_completed, month_period, previous_period, week_period
from app.analytics.simulator import SimulatedMetricsSource
from app.core.clock import FixedClock
from app.core.errors import NotFoundError, ValidationAppError
from app.models.ai_analytics import Metric
from app.models.enums import MediaType, Platform, PublishStatus
from tests.analytics.helpers import (
    NOW,
    WEEK47_MORNING,
    WEEK48_AFTERNOON,
    WEEK48_MORNING,
    add_metric,
    make_campaign,
    make_category,
    make_published,
    row_dict,
)

W48 = week_period(date(2026, 11, 24))


def _seed(factory: sessionmaker[Session]) -> None:
    bordados = make_category(factory, "bordados", "Bordados")
    estampados = make_category(factory, "estampados", "Estampados")
    campana = make_campaign(factory, "Día de la madre")
    make_published(
        factory,
        category_id=bordados,
        campaign_id=campana,
        published_at=WEEK48_MORNING,
        metrics={"reach": 1000, "interactions": 100},
    )
    make_published(
        factory,
        category_id=bordados,
        media_type=MediaType.VIDEO,
        published_at=WEEK48_AFTERNOON,
        metrics={"reach": 500, "interactions": 100},
    )
    make_published(
        factory,
        platform=Platform.FACEBOOK,
        category_id=estampados,
        published_at=WEEK48_MORNING,
        metrics={"reach": 300, "interactions": 30, "clicks": 5},
    )
    make_published(
        factory,
        category_id=bordados,
        published_at=WEEK47_MORNING,
        metrics={"reach": 800, "interactions": 80},
    )


def test_periodos_semana_y_mes_en_bogota() -> None:
    assert W48.label == "2026-W48"
    assert (W48.first_day, W48.last_day) == (date(2026, 11, 23), date(2026, 11, 29))
    # medianoche de Bogotá = 05:00 UTC
    assert W48.start.hour == 5 and W48.end - W48.start == timedelta(days=7)
    assert month_period(date(2026, 12, 15)).label == "2026-12"
    assert previous_period(month_period(date(2026, 1, 10))).label == "2025-12"
    assert last_completed("semanal", FixedClock(NOW)).label == "2026-W48"
    assert last_completed("mensual", FixedClock(NOW)).label == "2026-11"


def test_agregados_por_red_categoria_franja_tipo_y_campana(
    factory: sessionmaker[Session],
) -> None:
    _seed(factory)
    with factory() as session:
        facts = load_facts(session, W48.start, W48.end)
    assert len(facts) == 3  # la de la semana 47 queda fuera

    by_network = group(facts, "red")
    ig = row_dict([g.to_dict() for g in by_network], "instagram")
    assert (ig["publicaciones"], ig["alcance"], ig["interacciones"]) == (2, 1500, 200)
    assert ig["tasa_interaccion"] == pytest.approx(0.1333, abs=1e-4)
    fb = row_dict([g.to_dict() for g in by_network], "facebook")
    assert (fb["alcance"], fb["clics"]) == (300, 5)

    by_category = [g.to_dict() for g in group(facts, "categoria")]
    assert row_dict(by_category, "Bordados")["alcance"] == 1500
    assert row_dict(by_category, "Estampados")["interacciones"] == 30

    by_slot = [g.to_dict() for g in group(facts, "franja")]
    assert row_dict(by_slot, "manana")["alcance"] == 1300  # 09:00 de Bogotá
    assert row_dict(by_slot, "tarde")["alcance"] == 500  # 16:00 de Bogotá

    by_type = [g.to_dict() for g in group(facts, "tipo")]
    assert row_dict(by_type, "foto")["alcance"] == 1300
    assert row_dict(by_type, "video")["alcance"] == 500

    by_campaign = [g.to_dict() for g in group(facts, "campana")]
    assert row_dict(by_campaign, "Día de la madre")["alcance"] == 1000
    assert row_dict(by_campaign, "sin_dato")["alcance"] == 800


def test_comparacion_con_el_periodo_anterior(factory: sessionmaker[Session]) -> None:
    _seed(factory)
    with factory() as session:
        data = period_report_data(session, W48)
    assert data["totales"]["alcance"] == 1800  # type: ignore[index]
    assert data["anterior"]["totales"]["alcance"] == 800  # type: ignore[index]
    assert data["comparacion"]["alcance_pct"] == 125.0  # type: ignore[index]
    assert pct_change(5, 0) is None and pct_change(None, 3) is None
    with factory() as session:
        cur = totals(load_facts(session, W48.start, W48.end))
        prev_period = previous_period(W48)
        prev = totals(load_facts(session, prev_period.start, prev_period.end))
    assert comparison(cur, prev)["interacciones_pct"] == 187.5  # 230 frente a 80


def test_no_disponible_no_cuenta_como_cero_y_gana_la_ultima_captura(
    factory: sessionmaker[Session],
) -> None:
    target = make_published(
        factory, published_at=WEEK48_MORNING, metrics={"reach": 100, "saves": None}
    )
    add_metric(
        factory, target, Platform.INSTAGRAM, "reach", 250, WEEK48_MORNING + timedelta(hours=6)
    )
    with factory() as session:
        (fact,) = load_facts(session, W48.start, W48.end)
        totals_ = totals([fact]).to_dict()
    assert fact.metrics == {"reach": 250.0}  # la última captura; 'saves' no disponible
    assert totals_["guardados"] is None  # "no disponible", nunca 0
    assert totals_["alcance"] == 250


def test_simulador_de_metricas_es_determinista_y_marca_no_disponible() -> None:
    source = SimulatedMetricsSource()
    ref = PostRef(1, Platform.FACEBOOK, "abc", WEEK48_MORNING)
    first, second = source.fetch(ref), source.fetch(ref)
    assert first == second and first.simulated
    assert first.values["saves"] is None  # Facebook no entrega guardados


def test_job_de_ingesta_guarda_con_fecha_de_captura_y_respeta_el_intervalo(
    factory: sessionmaker[Session], clock: FixedClock
) -> None:
    recent = NOW - timedelta(days=2)
    ig = make_published(factory, published_at=recent)
    fb = make_published(factory, platform=Platform.FACEBOOK, published_at=recent)
    tiktok = make_published(factory, platform=Platform.TIKTOK, published_at=recent)
    service = MetricsIngestService(factory, clock, SimulatedMetricsSource())
    summary = service.run()
    assert (summary.attempted, summary.stored) == (2, 2)  # TikTok es manual: no se lee
    with factory() as session:
        rows = session.scalars(select(Metric).where(Metric.post_target_id.in_([ig, fb]))).all()
        assert {r.captured_at for r in rows} == {NOW}
        assert {r.name for r in rows if r.post_target_id == ig} >= {"reach", "saves", "views"}
        fb_saves = next(r for r in rows if r.post_target_id == fb and r.name == "saves")
        assert fb_saves.available is False and fb_saves.value is None
        assert not session.scalars(select(Metric).where(Metric.post_target_id == tiktok)).all()
    # segunda corrida inmediata: se omite por el intervalo mínimo
    again = service.run()
    assert (again.attempted, again.skipped_recent) == (0, 2)
    clock.advance(timedelta(hours=7))
    assert service.run().stored == 2


def test_un_destino_con_error_no_detiene_a_los_demas(
    factory: sessionmaker[Session], clock: FixedClock
) -> None:
    recent = NOW - timedelta(days=1)
    bad = make_published(factory, published_at=recent)
    make_published(factory, published_at=recent)
    make_published(factory, published_at=recent)

    class Flaky:
        is_simulated = True
        calls = 0

        def fetch(self, post_ref: PostRef) -> MetricsReading:
            self.calls += 1
            if post_ref.post_target_id == bad:
                raise RuntimeError("token=SECRETO-123 falló")
            if self.calls == 2:
                raise MetricsUnavailableError
            return MetricsReading({"reach": 10.0})

    summary = MetricsIngestService(factory, clock, Flaky()).run()
    assert summary.attempted == 3
    assert (summary.stored, summary.unavailable, summary.failed) == (1, 1, 1)


def test_registro_manual_para_tiktok_y_whatsapp(
    factory: sessionmaker[Session], clock: FixedClock
) -> None:
    tiktok = make_published(factory, platform=Platform.TIKTOK)
    whatsapp = make_published(factory, platform=Platform.WHATSAPP)
    with factory() as session:
        assert record_manual_metrics(session, clock, tiktok, {"reach": 900, "views": 1200}) == 2
        assert record_manual_metrics(session, clock, whatsapp, {"reach": 40}) == 1
        # mismo instante: corrige en vez de duplicar
        record_manual_metrics(session, clock, tiktok, {"reach": 950})
        rows = session.scalars(select(Metric).where(Metric.post_target_id == tiktok)).all()
        assert sorted((r.name, r.value) for r in rows) == [("reach", 950.0), ("views", 1200.0)]


@pytest.mark.parametrize(
    ("platform", "values", "status"),
    [
        (Platform.FACEBOOK, {"reach": 5}, PublishStatus.PUBLICADO),  # red automática
        (Platform.TIKTOK, {"reach": -1}, PublishStatus.PUBLICADO),  # negativo
        (Platform.TIKTOK, {"reach": 10**12}, PublishStatus.PUBLICADO),  # absurdo
        (Platform.TIKTOK, {"inventada": 1}, PublishStatus.PUBLICADO),  # métrica desconocida
        (Platform.TIKTOK, {}, PublishStatus.PUBLICADO),  # vacío
        (Platform.TIKTOK, {"reach": 5}, PublishStatus.OMITIDO),  # no publicada
    ],
)
def test_registro_manual_rechaza_datos_invalidos(
    factory: sessionmaker[Session],
    clock: FixedClock,
    platform: Platform,
    values: dict[str, int],
    status: PublishStatus,
) -> None:
    target = make_published(factory, platform=platform, status=status)
    with factory() as session, pytest.raises(ValidationAppError):
        record_manual_metrics(session, clock, target, values)


def test_registro_manual_de_un_destino_inexistente(
    factory: sessionmaker[Session], clock: FixedClock
) -> None:
    with factory() as session, pytest.raises(NotFoundError):
        record_manual_metrics(session, clock, 99999, {"reach": 1})
