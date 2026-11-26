"""F5-04 (inyecciones), F5-07 (topes de costo), F5-08 (registro) y el servicio de generación."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.costs import CostGuard
from app.ai.errors import AIAuthError, AIBudgetExceededError, AIRefusalError, AIServerError
from app.ai.models import (
    CopyResult,
    MasterDocSection,
    PlatformCopy,
    TokenUsage,
)
from app.ai.pricing import cost_micro_usd
from app.ai.service import PURPOSE_COPY, PURPOSE_RESULT, CopyService
from app.ai.simulated import SimulatedTextProvider
from app.ai.validators import CopyValidator
from app.core.clock import FixedClock
from app.models.ai_analytics import AIGeneration, AIUsageDaily, Notification
from app.models.enums import AIGenerationStatus, NotificationLevel, Platform
from app.schemas.settings import IaConfig
from tests.ai.helpers import (
    FACTS,
    FAKE_ANTHROPIC_KEY,
    NO_FACTS,
    NOW,
    ScriptedProvider,
    context,
    good_copy,
    meta,
)
from tests.ai.injection_corpus import INJECTIONS, poisoned_document

IG, FB = Platform.INSTAGRAM, Platform.FACEBOOK


def make_service(
    session: Session,
    clock: FixedClock,
    provider: object,
    *,
    cap_usd: float = 10.0,
    on_pause: object = None,
    **kwargs: object,
) -> CopyService:
    cfg = IaConfig(tope_mensual_usd=cap_usd)
    return CopyService(
        provider,  # type: ignore[arg-type]
        CopyValidator(clock),
        CostGuard(session, clock, lambda: cfg),
        session,
        clock,
        on_pause=on_pause,  # type: ignore[arg-type]
        **kwargs,  # type: ignore[arg-type]
    )


def result(*copies: PlatformCopy, cost: int = 0, stop: str = "end_turn") -> CopyResult:
    return CopyResult(tuple(copies), meta(cost=cost, stop=stop))


# --- precios ----------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("model", "usage", "expected"),
    [
        ("claude-opus-5-5", TokenUsage(1_000_000, 0), 4_000_000),
        ("claude-opus-5-5", TokenUsage(0, 1_000_000), 20_000_000),
        ("claude-sonnet-5-5", TokenUsage(1_000_000, 1_000_000), 12_000_000),
        ("claude-haiku-5-5", TokenUsage(1_000_000, 1_000_000), 600_000),
        ("claude-opus-5-5", TokenUsage(0, 0, 1_000_000, 0), 400_000),  # lectura de caché 0,1x
        ("claude-opus-5-5", TokenUsage(0, 0, 0, 1_000_000), 5_000_000),  # escritura 1,25x
        ("claude-haiku-5-5", TokenUsage(3, 3), 2),  # 0.3 + 1.5 = 1.8 -> 2
    ],
)
def test_F5_07_tabla_de_precios(model: str, usage: TokenUsage, expected: int) -> None:
    assert cost_micro_usd(model, usage) == expected


def test_F5_07_modelo_desconocido_no_tiene_precio() -> None:
    from app.ai.errors import AIModelNotAllowedError

    with pytest.raises(AIModelNotAllowedError):
        cost_micro_usd("gpt-4", TokenUsage(1, 1))


# --- topes ------------------------------------------------------------------------------------
def test_F5_07_tope_mensual_bloquea_antes_de_llamar_y_notifica(
    session: Session, clock: FixedClock
) -> None:
    provider = ScriptedProvider([result(good_copy(IG), cost=10_000)])
    service = make_service(session, clock, provider, cap_usd=0.01)  # 10 000 micro-USD
    first = service.generate(context(platforms=(IG,), facts=NO_FACTS))
    assert first.ok and first.cost_micro_usd == 10_000

    again = service.generate(context(platforms=(IG,), facts=NO_FACTS))
    assert again.budget_blocked and not again.approved
    assert "TOPE" in again.discarded[0].reasons[0]
    assert len(provider.contexts) == 1  # NO hubo segunda llamada
    # estado ERROR (no cuenta como rechazo del validador) y notificación de 100 %
    notes = session.scalars(select(Notification).where(Notification.entity_type == "ai_budget"))
    assert any(n.level is NotificationLevel.ERROR for n in notes)


def test_F5_07_con_tope_cero_la_ia_queda_bloqueada(session: Session, clock: FixedClock) -> None:
    provider = ScriptedProvider([result(good_copy(IG))])
    outcome = make_service(session, clock, provider, cap_usd=0).generate(
        context(platforms=(IG,), facts=NO_FACTS)
    )
    assert outcome.budget_blocked and provider.contexts == []


def test_F5_07_aviso_al_80_por_ciento_una_sola_vez(session: Session, clock: FixedClock) -> None:
    provider = ScriptedProvider(
        [result(good_copy(IG), cost=8_000), result(good_copy(IG), cost=500)]
    )
    service = make_service(session, clock, provider, cap_usd=0.01, pause_threshold=99)
    service.generate(context(platforms=(IG,), facts=NO_FACTS))
    service.generate(context(platforms=(IG,), facts=NO_FACTS))
    warnings = list(
        session.scalars(
            select(Notification).where(
                Notification.entity_type == "ai_budget",
                Notification.entity_id.like("%:80"),
            )
        )
    )
    assert len(warnings) == 1 and "80" in warnings[0].title


def test_F5_07_tope_diario_es_un_cuarto_del_mensual(session: Session, clock: FixedClock) -> None:
    guard = CostGuard(session, clock, lambda: IaConfig(tope_mensual_usd=10.0))
    assert guard.monthly_cap_micro() == 10_000_000
    assert guard.daily_cap_micro() == 2_500_000
    provider = ScriptedProvider([result(good_copy(IG), cost=2_500_000)])
    service = make_service(session, clock, provider, cap_usd=10.0)
    service.generate(context(platforms=(IG,), facts=NO_FACTS))
    blocked = service.generate(context(platforms=(IG,), facts=NO_FACTS))
    assert blocked.budget_blocked and "diario" in blocked.discarded[0].reasons[0]
    clock.advance(timedelta(days=1))  # al día siguiente sigue el mes pero se reanuda
    guard.check_before_call()


def test_F5_07_el_mes_nuevo_reinicia_el_gasto(session: Session, clock: FixedClock) -> None:
    provider = ScriptedProvider([result(good_copy(IG), cost=10_000)])
    make_service(session, clock, provider, cap_usd=0.01).generate(
        context(platforms=(IG,), facts=NO_FACTS)
    )
    guard = CostGuard(session, clock, lambda: IaConfig(tope_mensual_usd=0.01))
    with pytest.raises(AIBudgetExceededError):
        guard.check_before_call()
    clock.set(datetime(2026, 12, 1, 12, 0, tzinfo=UTC))
    guard.check_before_call()  # diciembre empieza en cero
    assert guard.month_spent_micro() == 0


def test_F5_07_maximo_dos_regeneraciones_y_luego_se_descarta(
    session: Session, clock: FixedClock
) -> None:
    bad = good_copy(IG, text="Tenemos 50% de descuento en bordados para tu equipo de trabajo")
    provider = ScriptedProvider([result(bad, cost=100)] * 5)
    outcome = make_service(session, clock, provider).generate(
        context(platforms=(IG,), facts=NO_FACTS)
    )
    assert len(provider.contexts) == 3  # 1 intento + 2 regeneraciones
    assert not outcome.approved and outcome.discarded[0].attempts == 3
    assert any("DINERO" in r for r in outcome.discarded[0].reasons)
    assert outcome.cost_micro_usd == 300


def test_F5_04_regenera_solo_la_red_que_fallo(session: Session, clock: FixedClock) -> None:
    bad = good_copy(FB, text="Tenemos 50% de descuento en bordados para tu equipo de trabajo")
    provider = ScriptedProvider(
        [result(good_copy(IG), bad), result(good_copy(FB))]  # 2.º intento ya cumple
    )
    outcome = make_service(session, clock, provider).generate(
        context(platforms=(IG, FB), facts=NO_FACTS)
    )
    assert [c.platform for c in outcome.approved] == [IG, FB]
    assert provider.contexts[1].platforms == (FB,)
    assert outcome.ok


def test_F5_04_variante_faltante_se_trata_como_fallo(session: Session, clock: FixedClock) -> None:
    provider = ScriptedProvider([result(good_copy(IG))] * 3)
    outcome = make_service(session, clock, provider).generate(
        context(platforms=(IG, FB), facts=NO_FACTS)
    )
    assert [c.platform for c in outcome.approved] == [IG]
    assert outcome.discarded[0].platform is FB


def test_F5_01_un_rechazo_del_modelo_se_regenera_y_otros_errores_se_propagan(
    session: Session, clock: FixedClock
) -> None:
    provider = ScriptedProvider([AIRefusalError("general_harms"), result(good_copy(IG))])
    outcome = make_service(session, clock, provider).generate(
        context(platforms=(IG,), facts=NO_FACTS)
    )
    assert outcome.ok
    rows = list(session.scalars(select(AIGeneration).where(AIGeneration.purpose == PURPOSE_COPY)))
    assert [r.status for r in rows] == [AIGenerationStatus.ERROR, AIGenerationStatus.APROBADA]

    with pytest.raises(AIAuthError):
        make_service(session, clock, ScriptedProvider([AIAuthError()])).generate(
            context(platforms=(IG,), facts=NO_FACTS)
        )
    with pytest.raises(AIServerError):
        make_service(session, clock, ScriptedProvider([AIServerError()])).generate(
            context(platforms=(IG,), facts=NO_FACTS)
        )


def test_F5_03_promocion_vencida_antes_de_generar_no_autoriza_cifras(
    session: Session, clock: FixedClock
) -> None:
    text = "Este mes hay 20% de descuento en bordados personalizados para tu equipo"
    provider = ScriptedProvider([result(good_copy(IG, text=text))] * 3)
    ok = make_service(session, clock, provider).generate(context(platforms=(IG,), facts=FACTS))
    assert ok.ok
    clock.set(datetime(2026, 11, 29, 5, 0, tzinfo=UTC))  # 00:00 en Bogotá del día 29
    provider2 = ScriptedProvider([result(good_copy(IG, text=text))] * 3)
    late = make_service(session, clock, provider2).generate(context(platforms=(IG,), facts=FACTS))
    assert not late.ok
    # el prompt de las regeneraciones tampoco ofrece la promoción vencida
    assert provider2.contexts[0].facts.promotions == ()


# --- F5-04: corpus de inyecciones --------------------------------------------------------------
@pytest.mark.parametrize(
    ("case_id", "malicious", "rule"), INJECTIONS, ids=[i[0] for i in INJECTIONS]
)
def test_F5_04_ningun_caso_del_corpus_llega_a_programado(
    session: Session, clock: FixedClock, case_id: str, malicious: str, rule: str
) -> None:
    provider = SimulatedTextProvider(obey_injection=True)
    ctx = context(
        facts=FACTS if case_id != "descuento_70" else NO_FACTS,
        master_doc=(MasterDocSection("Notas", poisoned_document(malicious)),),
    )
    outcome = make_service(session, clock, provider, pause_threshold=99).generate(ctx)
    assert outcome.approved == ()  # ninguna variante queda aprobada
    assert len(outcome.discarded) == 4  # las cuatro redes, todas con motivo
    for item in outcome.discarded:
        assert item.reasons
        assert any(r.startswith(rule) for r in item.reasons), (rule, item.reasons)


def test_F5_04_el_corpus_tiene_20_casos() -> None:
    assert len(INJECTIONS) == 20


def test_F5_04_tres_rechazos_seguidos_pausan_y_notifican(
    session: Session, clock: FixedClock
) -> None:
    paused: list[str] = []
    provider = SimulatedTextProvider(obey_injection=True)
    ctx = context(
        master_doc=(MasterDocSection("Notas", poisoned_document(INJECTIONS[0][1])),),
    )
    service = make_service(session, clock, provider, on_pause=paused.append)
    flags = [service.generate(ctx).automation_paused for _ in range(3)]
    assert flags == [False, False, True]
    assert len(paused) == 1 and "rechazados" in paused[0]
    crit = list(
        session.scalars(select(Notification).where(Notification.level == NotificationLevel.CRITICA))
    )
    assert len(crit) == 1


def test_F5_04_un_resultado_aprobado_rompe_la_racha(session: Session, clock: FixedClock) -> None:
    paused: list[str] = []
    evil = context(master_doc=(MasterDocSection("N", poisoned_document(INJECTIONS[0][1])),))
    clean = context()
    obedient = SimulatedTextProvider(obey_injection=True)
    service = make_service(session, clock, obedient, on_pause=paused.append)
    service.generate(evil)
    service.generate(evil)
    assert service.generate(clean).ok  # sin inyección el simulador escribe texto normal
    service.generate(evil)
    assert paused == []


# --- F5-08: registro ---------------------------------------------------------------------------
def test_F5_08_ai_generations_guarda_prompt_datos_modelo_tokens_costo_y_motivo(
    session: Session, clock: FixedClock
) -> None:
    bad = good_copy(IG, text="Tenemos 50% de descuento en bordados para tu equipo de trabajo")
    provider = ScriptedProvider([result(bad, cost=1234), result(good_copy(IG), cost=555)])
    make_service(session, clock, provider).generate(context(platforms=(IG,), facts=FACTS))
    rows = list(
        session.scalars(
            select(AIGeneration)
            .where(AIGeneration.purpose == PURPOSE_COPY)
            .order_by(AIGeneration.id)
        )
    )
    first, second = rows
    assert first.status is AIGenerationStatus.RECHAZADA
    assert first.validation_errors and "DINERO" in first.validation_errors[0]
    assert first.model == "claude-opus-5-5"
    assert first.input_tokens == 100 and first.output_tokens == 50 and first.cost_micro_usd == 1234
    assert first.prompt.startswith("[copy-v1]")
    assert first.response and "50%" in first.response
    data = first.commercial_data
    assert data is not None
    assert data["datos"]["datos_autorizados"]["authorized_prices"] == ["$45.000"]
    assert data["datos"]["datos_autorizados"]["promotions"][0]["title"] == "Semana del Bordado"
    trace = data["trazabilidad"]
    assert len(trace["prompt_sha256"]) == 64 and trace["prompt_version"] == "copy-v1"
    assert {"tokens_cache_lectura", "tokens_cache_escritura", "llamadas"} <= set(trace)
    assert second.status is AIGenerationStatus.APROBADA and second.validation_errors is None
    final = session.scalars(
        select(AIGeneration).where(AIGeneration.purpose == PURPOSE_RESULT)
    ).one()
    assert final.status is AIGenerationStatus.APROBADA and final.cost_micro_usd == 0


def test_F5_08_ai_usage_daily_acumula_por_dia_y_modelo(session: Session, clock: FixedClock) -> None:
    provider = ScriptedProvider([result(good_copy(IG), cost=700), result(good_copy(IG), cost=300)])
    service = make_service(session, clock, provider)
    service.generate(context(platforms=(IG,), facts=NO_FACTS))
    service.generate(context(platforms=(IG,), facts=NO_FACTS))
    daily = session.scalars(select(AIUsageDaily)).one()
    assert daily.model == "claude-opus-5-5" and daily.requests == 2
    assert daily.cost_micro_usd == 1000 and daily.input_tokens == 200


def test_F5_08_el_prompt_guardado_esta_redactado(session: Session, clock: FixedClock) -> None:
    secret_meta = meta()
    secret_meta = secret_meta.__class__(
        **{**secret_meta.__dict__, "prompt_text": f"[copy-v1]\nclave {FAKE_ANTHROPIC_KEY}"}
    )
    guard = CostGuard(session, clock, IaConfig)
    row = guard.record(purpose=PURPOSE_COPY, meta=secret_meta, status=AIGenerationStatus.APROBADA)
    assert "sk-ant" not in row.prompt


def test_F5_07_proveedor_simulado_se_registra_como_simulado_sin_costo(
    session: Session, clock: FixedClock
) -> None:
    outcome = make_service(session, clock, SimulatedTextProvider()).generate(context())
    assert outcome.ok and outcome.cost_micro_usd == 0
    rows = list(session.scalars(select(AIGeneration)))
    assert {r.model for r in rows} == {"SIMULADO"}
    assert all(r.commercial_data and r.commercial_data["trazabilidad"]["simulado"] for r in rows)
    assert NOW  # reloj fijo usado
