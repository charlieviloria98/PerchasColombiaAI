"""Recomendaciones de la IA: muestra mínima, solo agregados, topes y propuestas acotadas."""

from __future__ import annotations

import json
from typing import Any

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from app.ai.errors import AIKeyMissingError
from app.ai.models import (
    AnalysisDraft,
    AnalysisInput,
    AnalysisResult,
    Recommendation,
    SupportingData,
)
from app.ai.prompts import build_analysis_prompt
from app.ai.simulated import SimulatedTextProvider
from app.analytics.recommendations import (
    DISCLAIMER,
    RecommendationService,
    has_causal_language,
)
from app.core.audit import AuditService  # noqa: F401  (la auditoría se consulta por modelo)
from app.core.clock import FixedClock
from app.core.errors import ConflictError, NotFoundError, ValidationAppError
from app.models.ai_analytics import AIGeneration, Notification
from app.models.audit import AuditEvent
from app.models.campaigns import PriorityRule
from app.models.content import ContentCategory
from app.models.enums import Platform
from app.schemas.settings import IaConfig
from app.services.budget_service import BudgetService
from tests.analytics.helpers import WEEK48_MORNING, make_campaign, make_category, make_published

FAKE_CAPTION_TEXT = "Llame al 3001234567 o escriba a cliente@ejemplo.com, ref ext-secreta"
FAKE_CAMPAIGN_NAME = "FAKE-CampañaPrivada"


class SpyProvider:
    """Envuelve al simulador y guarda lo que recibe la IA."""

    def __init__(self, inner: Any = None) -> None:
        self.inner = inner or SimulatedTextProvider()
        self.inputs: list[AnalysisInput] = []

    @property
    def is_simulated(self) -> bool:
        return True

    def generate_copy(self, context: Any) -> Any:  # pragma: no cover - no se usa aquí
        raise AssertionError("la analítica no genera textos de publicaciones")

    def analyze(self, data: AnalysisInput) -> AnalysisResult:
        self.inputs.append(data)
        return self.inner.analyze(data)  # type: ignore[no-any-return]


def _seed_sample(factory: sessionmaker[Session], per_category: int = 6) -> None:
    bordados = make_category(factory, "bordados", "Bordados", priority=50)
    estampados = make_category(factory, "estampados", "Estampados", priority=30)
    campaign = make_campaign(factory, FAKE_CAMPAIGN_NAME)
    for _ in range(per_category):
        make_published(
            factory,
            category_id=bordados,
            campaign_id=campaign,
            published_at=WEEK48_MORNING,
            metrics={"reach": 1000, "interactions": 150},
            caption=FAKE_CAPTION_TEXT,
        )
        make_published(
            factory,
            platform=Platform.FACEBOOK,
            category_id=estampados,
            published_at=WEEK48_MORNING,
            metrics={"reach": 1000, "interactions": 50},
            caption=FAKE_CAPTION_TEXT,
        )


def _service(
    session: Session,
    factory: sessionmaker[Session],
    clock: FixedClock,
    provider: Any,
    ia: IaConfig | None = None,
) -> RecommendationService:
    config = ia or IaConfig()
    return RecommendationService(session, factory, clock, provider, lambda: config)


def test_sin_muestra_suficiente_no_se_recomienda_nada(
    factory: sessionmaker[Session], clock: FixedClock
) -> None:
    _seed_sample(factory, per_category=2)  # 4 publicaciones con datos < 20 (umbral por omisión)
    spy = SpyProvider()
    with factory() as session:
        result = _service(session, factory, clock, spy).generate()
        assert result.estado == "sin_muestra"
        assert result.recomendaciones == []
        assert (result.muestra, result.muestra_minima) == (4, 20)
        assert result.aviso == DISCLAIMER
        assert spy.inputs == []  # ni siquiera se llamó a la IA
        assert session.scalars(select(AIGeneration)).all() == []
        assert _service(session, factory, clock, spy).list_proposals().total == 0


def test_el_umbral_es_configurable_y_acotado(
    factory: sessionmaker[Session], clock: FixedClock
) -> None:
    _seed_sample(factory, per_category=2)
    spy = SpyProvider()
    with factory() as session:
        service = _service(session, factory, clock, spy)
        assert service.min_sample() == 20
        assert service.set_min_sample(4 + 1) == 5
        for bad in (4, 1001, True):
            with pytest.raises(ValidationAppError):
                service.set_min_sample(bad)
        assert service.generate().estado == "sin_muestra"  # 4 < 5
        service.set_min_sample(5)


def test_a_la_ia_solo_viajan_agregados_sin_datos_personales(
    factory: sessionmaker[Session], clock: FixedClock
) -> None:
    _seed_sample(factory)
    spy = SpyProvider()
    with factory() as session:
        service = _service(session, factory, clock, spy)
        service.set_min_sample(5)
        result = service.generate()
        assert result.estado == "ok" and result.simulado is True
        assert len(spy.inputs) == 1
        sent = spy.inputs[0]
        blob = json.dumps([vars(d) for d in sent.data], ensure_ascii=False) + sent.question
        prompt = build_analysis_prompt(sent).record_text
        stored = json.dumps(
            [g.commercial_data for g in session.scalars(select(AIGeneration)).all()],
            ensure_ascii=False,
        )
        for text in (blob, prompt, stored):
            for forbidden in (
                "3001234567",
                "cliente@ejemplo.com",
                "ext-",
                FAKE_CAMPAIGN_NAME,
                "drive-",
            ):
                assert forbidden not in text, forbidden
        # solo métricas agregadas con nombre conocido
        assert all(
            d.metric.split("[")[0]
            in {"publicaciones_con_datos", "alcance_promedio", "tasa_interaccion"}
            for d in sent.data
        )
        row = session.scalars(select(AIGeneration)).one()
        assert row.purpose == "analisis" and row.model == "SIMULADO"


def test_salida_estructurada_con_soporte_confianza_y_aviso(
    factory: sessionmaker[Session], clock: FixedClock
) -> None:
    _seed_sample(factory)
    with factory() as session:
        service = _service(session, factory, clock, SpyProvider())
        service.set_min_sample(5)
        result = service.generate()
        assert result.recomendaciones
        assert "correlación, no causalidad" in result.aviso.lower()
        for rec in result.recomendaciones:
            assert rec.datos_de_soporte and rec.datos_de_soporte[0].metrica
            assert rec.confianza in ("baja", "media")  # 12 publicaciones: nunca "alta"
            assert rec.limitaciones
        assert service.latest().id == result.id  # queda consultable


def test_el_lenguaje_causal_se_descarta(factory: sessionmaker[Session], clock: FixedClock) -> None:
    _seed_sample(factory)

    class Causal:
        is_simulated = True

        def analyze(self, data: AnalysisInput) -> AnalysisResult:
            real = SimulatedTextProvider().analyze(data)
            support = [SupportingData(metric="tasa_interaccion", observation="Dato observado.")]
            bad = Recommendation(
                title="Más bordados",
                proposal="Suba bordados porque aumentan las ventas.",
                supporting_data=support,
                confidence="alta",
                caveats="Pocos datos.",
            )
            ok = Recommendation(
                title="Probar horarios",
                proposal="Probar la tarde; se observa asociación con mayor alcance.",
                supporting_data=support,
                confidence="alta",
                caveats="Pocos datos.",
            )
            draft = AnalysisDraft(recommendations=[bad, ok])
            return AnalysisResult(tuple(draft.recommendations), real.meta)

    with factory() as session:
        service = _service(session, factory, clock, Causal())
        service.set_min_sample(5)
        result = service.generate()
        assert result.descartadas == 1
        assert [r.titulo for r in result.recomendaciones] == ["Probar horarios"]
        assert result.recomendaciones[0].confianza == "media"  # tope por tamaño de muestra
    assert has_causal_language("debido a esto") and not has_causal_language("coincide con")


def test_el_tope_de_gasto_de_la_ia_bloquea_la_llamada(
    factory: sessionmaker[Session], clock: FixedClock
) -> None:
    _seed_sample(factory)
    spy = SpyProvider()
    with factory() as session:
        service = _service(session, factory, clock, spy, IaConfig(tope_mensual_usd=0))
        service.set_min_sample(5)
        result = service.generate()
        assert result.estado == "tope_ia" and result.recomendaciones == []
        assert spy.inputs == []
        titles = [n.title for n in session.scalars(select(Notification))]
        assert any("Tope mensual de IA" in t for t in titles)


def test_un_error_de_la_ia_se_registra_y_no_rompe(
    factory: sessionmaker[Session], clock: FixedClock
) -> None:
    _seed_sample(factory)

    class Failing:
        is_simulated = False

        def analyze(self, data: AnalysisInput) -> AnalysisResult:
            raise AIKeyMissingError

    with factory() as session:
        service = _service(session, factory, clock, Failing())
        service.set_min_sample(5)
        result = service.generate()
        assert result.estado == "error_ia" and "clave" in result.mensaje.lower()
        assert session.scalars(select(AIGeneration)).one().status.value == "ERROR"
        # las propuestas numéricas salen de los agregados y no dependen de la IA
        assert service.list_proposals().total >= 2


def _proposals(service: RecommendationService) -> dict[str, Any]:
    return {p.objetivo: p for p in service.list_proposals().items}


def test_propuestas_de_pesos_dentro_del_rango_y_el_dueno_las_acepta(
    factory: sessionmaker[Session], clock: FixedClock
) -> None:
    _seed_sample(factory)
    with factory() as session:
        service = _service(session, factory, clock, SpyProvider())
        service.set_min_sample(5)
        service.generate()
        props = _proposals(service)
        bordados, estampados = props["bordados"], props["estampados"]
        # tasa 15% frente a 10% global: factor acotado a 1,25 -> 50 * 1,25 = 62
        assert (bordados.actual, bordados.propuesto) == (50.0, 62.0)
        assert bordados.rango == [30.0, 70.0] and bordados.estado == "propuesta"
        assert (estampados.actual, estampados.propuesto) == (30.0, 24.0)
        assert "no una causa" in bordados.soporte["observacion"]
        # proponer NO cambia nada
        assert (
            session.scalar(
                select(ContentCategory.priority).where(ContentCategory.slug == "bordados")
            )
            == 50
        )
        accepted = service.accept(bordados.id)
        assert accepted.estado == "aceptada"
        assert (
            session.scalar(
                select(ContentCategory.priority).where(ContentCategory.slug == "bordados")
            )
            == 62
        )
        rejected = service.reject(estampados.id)
        assert rejected.estado == "rechazada"
        assert (
            session.scalar(
                select(ContentCategory.priority).where(ContentCategory.slug == "estampados")
            )
            == 30
        )
        actions = {e.action for e in session.scalars(select(AuditEvent))}
        assert {"priorities.ai_adjustment", "analytics.proposal.accept"} <= actions
        with pytest.raises(ConflictError):  # ya resuelta
            service.accept(bordados.id)
        with pytest.raises(NotFoundError):
            service.accept(9999)


def test_un_ajuste_fuera_de_rango_se_rechaza_al_aceptar(
    factory: sessionmaker[Session], clock: FixedClock
) -> None:
    _seed_sample(factory)
    with factory() as session:
        service = _service(session, factory, clock, SpyProvider())
        service.set_min_sample(5)
        service.generate()
        bordados = _proposals(service)["bordados"]
        # el administrador estrecha el rango después de la propuesta: 62 queda fuera
        session.execute(
            update(PriorityRule).where(PriorityRule.name == "peso:bordados").values(max_weight=55.0)
        )
        session.commit()
        with pytest.raises(ConflictError) as exc:
            service.accept(bordados.id)
        assert "fuera del rango" in exc.value.message
        assert (
            session.scalar(
                select(ContentCategory.priority).where(ContentCategory.slug == "bordados")
            )
            == 50
        )  # no se aplicó
        assert _proposals(service)["bordados"].estado == "invalida"


def test_las_reglas_protegidas_no_generan_propuestas(
    factory: sessionmaker[Session], clock: FixedClock
) -> None:
    _seed_sample(factory)
    with factory() as session:
        service = _service(session, factory, clock, SpyProvider())
        service.set_min_sample(5)
        service.generate()  # crea las reglas
        session.execute(
            update(PriorityRule)
            .where(PriorityRule.name == "peso:bordados")
            .values(ai_adjustable=False)
        )
        session.commit()
        service.generate()
        assert "bordados" not in _proposals(service)


def test_propuesta_de_presupuesto_pasa_por_budget_guard(
    factory: sessionmaker[Session], clock: FixedClock
) -> None:
    _seed_sample(factory)
    with factory() as session:
        service = _service(session, factory, clock, SpyProvider())
        service.set_min_sample(5)
        service.generate()
        assert all(p.tipo != "presupuesto" for p in service.list_proposals().items)  # sin tope

        budget = BudgetService(session, clock)
        budget.set(100_000)
        service.generate()
        (proposal,) = [p for p in service.list_proposals().items if p.tipo == "presupuesto"]
        assert proposal.propuesto == 50_000.0 and proposal.objetivo == "instagram"
        assert "no compra anuncios" in proposal.descripcion
        # si el gasto registrado deja de dejar margen, ya no cabe y se rechaza al aceptar
        budget.register_spend(90_000)
        with pytest.raises(ConflictError):
            service.accept(proposal.id)
        assert (
            next(p for p in service.list_proposals().items if p.id == proposal.id).estado
            == "invalida"
        )


def test_una_propuesta_pendiente_se_reemplaza_en_la_siguiente_corrida(
    factory: sessionmaker[Session], clock: FixedClock
) -> None:
    _seed_sample(factory)
    with factory() as session:
        service = _service(session, factory, clock, SpyProvider())
        service.set_min_sample(5)
        service.generate()
        first = service.list_proposals("propuesta").total
        service.generate()
        assert service.list_proposals("propuesta").total == first
