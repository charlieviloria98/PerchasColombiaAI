"""Límites duros, pausa (fail-safe), disyuntor, modo real y revalidación (F2-02..F2-06)."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from app.automation.constants import KEY_PAUSE
from app.automation.engine import AutomationEngine
from app.automation.pause import PauseController
from app.automation.publishers import PublisherRegistry
from app.core.clock import FixedClock
from app.integrations.base import (
    ContainerResult,
    PublishRequest,
    PublishResult,
    RemoteState,
    RemoteStatus,
)
from app.integrations.simulator import SimFault, SimulatorPublisher
from app.models.ai_analytics import Notification
from app.models.audit import AuditEvent
from app.models.enums import CampaignStatus, NotificationLevel, Platform
from app.models.enums import PublishStatus as S

from .conftest import FB, IG, START, enqueue, make_target, remote_published, set_setting

TT = Platform.TIKTOK
WA = Platform.WHATSAPP


def step(engine: AutomationEngine, clock: FixedClock, minutes: int = 61) -> list[str]:
    out = [r.outcome for r in engine.worker.run_pending()]
    clock.advance(timedelta(minutes=minutes))
    return out


# ================================================================== F2-02 límites
def test_F2_02_maximo_8_por_plataforma_en_24h(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
) -> None:
    jobs = [enqueue(engine, session_factory, FB)[0] for _ in range(9)]
    for _ in range(8):
        step(engine, clock)
    assert sim.remote_count(FB) == 8
    step(engine, clock)  # novena: debe aplazarse
    assert sim.remote_count(FB) == 8
    fourth = [
        engine.queue.get(j.id) for j in jobs if engine.queue.get(j.id).status is not S.PUBLICADO
    ]
    assert len(fourth) == 1
    assert fourth[0].status is S.REPROGRAMADO
    # Con ambos topes en 8 coincide con el límite diario: pasa a la franja del día siguiente.
    assert fourth[0].run_at >= START.replace(day=11, hour=13, minute=30)


def test_F2_02_separacion_minima_de_60_min_en_la_misma_plataforma(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    sim: SimulatorPublisher,
) -> None:
    jobs = [enqueue(engine, session_factory, FB)[0] for _ in range(2)]
    engine.worker.run_pending()
    assert sim.remote_count() == 1
    pending = [
        engine.queue.get(j.id) for j in jobs if engine.queue.get(j.id).status is not S.PUBLICADO
    ]
    assert pending[0].status is S.REPROGRAMADO
    assert pending[0].run_at == START + timedelta(minutes=60)


def test_F2_02_maximo_8_contenidos_por_dia(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
) -> None:
    for platform in (FB, IG, TT, WA):
        enqueue(engine, session_factory, platform)
    engine.worker.run_pending()
    assert sim.remote_count() == 4
    clock.advance(timedelta(minutes=61))
    for platform in (FB, IG, TT, WA):
        enqueue(engine, session_factory, platform, run_at=clock.now())
    engine.worker.run_pending()
    assert sim.remote_count() == 8
    clock.advance(timedelta(minutes=61))
    ninth, _ = enqueue(engine, session_factory, FB, run_at=clock.now())
    engine.worker.run_pending()
    assert sim.remote_count() == 8
    deferred = engine.queue.get(ninth.id)
    assert deferred.status is S.REPROGRAMADO
    # siguiente franja local (mañana 08:30 Bogotá = 13:30 UTC del día siguiente)
    assert deferred.run_at == START.replace(day=11, hour=13, minute=30)


def test_F2_02_el_mismo_post_en_dos_redes_cuenta_como_un_contenido(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    sim: SimulatorPublisher,
) -> None:
    set_setting(session_factory, "limites", {"max_contenidos_dia": 1})
    early = START - timedelta(seconds=1)
    first, fb_target = enqueue(engine, session_factory, FB, run_at=early)
    with session_factory() as s:
        from app.models.publishing import PostTarget

        post_id = s.get(PostTarget, fb_target).post_id  # type: ignore[union-attr]
    ig_target = make_target(session_factory, IG, post_id=post_id)
    engine.queue.enqueue(idempotency_key="ig-same-post", run_at=early, post_target_id=ig_target)
    other, _ = enqueue(engine, session_factory, TT)  # otro contenido: no cabe
    engine.worker.run_pending()
    assert sim.remote_count(FB) == 1
    assert sim.remote_count(IG) == 1
    assert sim.remote_count(TT) == 0
    assert engine.queue.get(other.id).status is S.REPROGRAMADO
    assert first.id


def test_F2_02_configuracion_manipulada_en_la_bd_se_acota_y_se_audita(
    engine: AutomationEngine, session_factory: sessionmaker[Session]
) -> None:
    set_setting(
        session_factory,
        "limites",
        {"max_contenidos_dia": 50, "max_por_red_dia": 99, "max_atrasados_al_arrancar": 7},
    )
    limits = engine.config.limits()
    assert (limits.max_contenidos_dia, limits.max_por_red_dia) == (8, 8)
    assert limits.max_atrasados_al_arrancar == 1
    assert limits.clamped
    engine.config.limits()  # no duplica la auditoría
    with session_factory() as s:
        events = s.scalars(
            select(AuditEvent).where(AuditEvent.action == "automation.limits.clamped")
        ).all()
        assert len(events) == 1


def test_F2_02_limites_basura_vuelven_al_tope_duro(
    engine: AutomationEngine, session_factory: sessionmaker[Session]
) -> None:
    set_setting(session_factory, "limites", {"max_contenidos_dia": "mucho", "max_por_red_dia": -3})
    limits = engine.config.limits()
    assert limits.max_contenidos_dia == 8
    assert limits.max_por_red_dia == 0


def test_F2_02_limite_en_cero_omite_en_vez_de_aplazar_para_siempre(
    engine: AutomationEngine, session_factory: sessionmaker[Session], sim: SimulatorPublisher
) -> None:
    set_setting(session_factory, "limites", {"max_por_red_dia": 0})
    job, _ = enqueue(engine, session_factory)
    engine.worker.run_pending()
    assert engine.queue.get(job.id).status is S.OMITIDO
    assert sim.publish_calls == 0


# ================================================================== F2-04 pausa
def test_F2_04_pausa_global_no_publica_y_reanudar_si(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    sim: SimulatorPublisher,
) -> None:
    enqueue(engine, session_factory)
    engine.pause.pause(reason="prueba")
    assert engine.worker.run_pending() == []
    assert sim.publish_calls == 0
    engine.pause.resume()
    assert [r.outcome for r in engine.worker.run_pending()] == ["PUBLICADO"]


def test_F2_04_pausa_por_plataforma_solo_detiene_esa_red(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    sim: SimulatorPublisher,
) -> None:
    enqueue(engine, session_factory, FB)
    enqueue(engine, session_factory, IG)
    engine.pause.pause(reason="prueba", platform=FB)
    engine.worker.run_pending()
    assert sim.remote_count(IG) == 1
    assert sim.remote_count(FB) == 0


def test_F2_04_pausar_durante_procesando_antes_del_publish_no_publica(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
) -> None:
    class PausingSimulator(SimulatorPublisher):
        def create_container(self, request: PublishRequest) -> ContainerResult:
            engine.pause.pause(reason="el dueño pausó a mitad del trabajo")
            return super().create_container(request)

    sim2 = PausingSimulator(clock)
    engine.publishers._simulator = sim2
    job, target_id = enqueue(engine, session_factory)
    (result,) = engine.worker.run_pending()
    assert result.outcome == "LIBERADO"
    assert sim2.publish_calls == 0
    assert sim2.remote_count() == 0
    after = engine.queue.get(job.id)
    assert after.status is S.REPROGRAMADO
    assert not after.engine.get("needs_verification")
    assert remote_published(session_factory, target_id).status is S.REPROGRAMADO


def test_F2_04_bd_ilegible_se_asume_pausado(
    session_factory: sessionmaker[Session], clock: FixedClock
) -> None:
    def broken() -> Session:
        raise OperationalError("SELECT", {}, Exception("database is locked"))

    controller = PauseController(broken, clock)  # type: ignore[arg-type]
    decision = controller.check(FB)
    assert decision.paused and decision.unreadable


def test_F2_04_estado_de_pausa_corrupto_se_asume_pausado(
    engine: AutomationEngine, session_factory: sessionmaker[Session]
) -> None:
    set_setting(session_factory, KEY_PAUSE, {"basura": [1, 2]})
    decision = engine.pause.check(FB)
    assert decision.paused and decision.unreadable


def test_F2_04_bd_ilegible_en_el_worker_no_publica(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    sim: SimulatorPublisher,
) -> None:
    enqueue(engine, session_factory)

    def broken() -> Session:
        raise OperationalError("SELECT", {}, Exception("database is locked"))

    engine.pause._factory = broken  # type: ignore[assignment,misc]
    assert engine.worker.run_pending() == []
    assert sim.publish_calls == 0


def test_F2_04_archivo_centinela_PAUSA_detiene_todo(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    sim: SimulatorPublisher,
    tmp_path: Path,
) -> None:
    enqueue(engine, session_factory)
    (tmp_path / "PAUSA").write_text("", encoding="utf-8")
    assert engine.worker.run_pending() == []
    assert sim.publish_calls == 0
    (tmp_path / "PAUSA").unlink()
    assert [r.outcome for r in engine.worker.run_pending()] == ["PUBLICADO"]


def test_F2_04_bandera_externa_de_cadena_rota_detiene_todo(
    session_factory: sessionmaker[Session], clock: FixedClock, sim: SimulatorPublisher
) -> None:
    flag = {"paused": True}
    eng = AutomationEngine(
        factory=session_factory, clock=clock, simulator=sim, external_pause=lambda: flag["paused"]
    )
    enqueue(eng, session_factory)
    assert eng.worker.run_pending() == []
    flag["paused"] = False
    assert len(eng.worker.run_pending()) == 1


def test_F2_04_el_script_Pausar_existe_y_crea_el_centinela() -> None:
    script = Path(__file__).resolve().parents[3] / "scripts" / "Pausar-Perchas.ps1"
    assert script.is_file()
    assert "PAUSA" in script.read_text(encoding="utf-8")


# ================================================================== F2-03 disyuntor
def test_F2_03_tres_fallos_seguidos_pausan_solo_esa_plataforma_y_notifican(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    sim: SimulatorPublisher,
) -> None:
    sim.inject_publish_fault(SimFault.PERMANENT, times=3)
    for _ in range(3):
        enqueue(engine, session_factory, FB, max_attempts=1)
    engine.worker.run_pending()
    assert Platform.FACEBOOK in engine.pause.paused_platforms()
    assert engine.pause.check(IG).paused is False
    with session_factory() as s:
        notes = s.scalars(select(Notification)).all()
        assert any(n.level is NotificationLevel.CRITICA and "FACEBOOK" in n.title for n in notes)
    enqueue(engine, session_factory, FB)
    enqueue(engine, session_factory, IG)
    engine.worker.run_pending()
    assert sim.remote_count(FB) == 0
    assert sim.remote_count(IG) == 1


def test_F2_03_un_exito_reinicia_la_cuenta_de_fallos(engine: AutomationEngine) -> None:
    engine.breaker.record_failure(FB)
    engine.breaker.record_failure(FB)
    engine.breaker.record_success(FB)
    assert engine.breaker.record_failure(FB) is False
    assert engine.breaker.record_failure(FB) is False
    assert engine.breaker.is_tripped(FB) is False


def test_F2_03_el_sexto_intento_en_una_hora_dispara_el_disyuntor(
    engine: AutomationEngine, session_factory: sessionmaker[Session], clock: FixedClock
) -> None:
    for _ in range(5):
        assert engine.breaker.before_attempt(FB).allowed
        clock.advance(timedelta(minutes=5))
    sixth = engine.breaker.before_attempt(FB)
    assert sixth.allowed is False
    assert engine.breaker.is_tripped(FB)
    assert FB in engine.pause.paused_platforms()


def test_F2_03_intentos_fuera_de_la_hora_no_cuentan(
    engine: AutomationEngine, clock: FixedClock
) -> None:
    for _ in range(5):
        assert engine.breaker.before_attempt(FB).allowed
        clock.advance(timedelta(minutes=13))
    assert engine.breaker.before_attempt(FB).allowed


def test_F2_03_reanudar_limpia_la_pausa_y_el_disyuntor(engine: AutomationEngine) -> None:
    for _ in range(3):
        engine.breaker.record_failure(FB)
    assert FB in engine.pause.paused_platforms()
    engine.pause.resume(platform=FB)
    engine.breaker.reset(FB)
    assert engine.pause.paused_platforms() == frozenset()
    assert engine.breaker.is_tripped(FB) is False


def test_F2_03_salto_de_reloj_de_48h_pausa_y_notifica(
    engine: AutomationEngine, session_factory: sessionmaker[Session], clock: FixedClock
) -> None:
    engine.tick()
    assert engine.pause.check(None).paused is False
    clock.advance(timedelta(hours=48))
    engine.tick()
    decision = engine.pause.check(None)
    assert decision.paused and "reloj" in decision.text
    with session_factory() as s:
        assert s.scalars(select(Notification)).first() is not None


def test_F2_03_avance_normal_del_reloj_no_pausa(
    session_factory: sessionmaker[Session], clock: FixedClock, sim: SimulatorPublisher
) -> None:
    now = {"m": 0.0}
    eng = AutomationEngine(
        factory=session_factory, clock=clock, simulator=sim, monotonic=lambda: now["m"]
    )
    eng.tick()
    clock.advance(timedelta(hours=10))  # el equipo estuvo encendido 10 h de verdad
    now["m"] += 10 * 3600
    eng.tick()
    assert eng.pause.check(None).paused is False


def test_F2_03_reloj_atrasado_respecto_al_ultimo_latido_pausa_al_arrancar(
    engine: AutomationEngine, clock: FixedClock
) -> None:
    engine.start(run_scheduler=False)
    clock.advance(timedelta(hours=-3))
    engine.start(run_scheduler=False)
    assert engine.pause.check(None).paused


def test_F2_03_apagado_largo_no_es_un_salto_de_reloj(
    engine: AutomationEngine, clock: FixedClock
) -> None:
    engine.start(run_scheduler=False)
    clock.advance(timedelta(days=7))
    engine.start(run_scheduler=False)
    assert engine.pause.check(None).paused is False


# ================================================================== F2-05 modo real
class FakeReal:
    is_simulator = False

    def __init__(self) -> None:
        self.calls = 0

    def create_container(self, request: PublishRequest) -> ContainerResult:
        self.calls += 1
        return ContainerResult("REAL-C")

    def publish(self, request: PublishRequest) -> PublishResult:
        self.calls += 1
        return PublishResult("REAL-1", simulated=False)

    def get_status(self, idempotency_key: str, external_id: str | None = None) -> RemoteStatus:
        return RemoteStatus(RemoteState.NO_PUBLICADO)


def _engine_with_real(
    factory: sessionmaker[Session], clock: FixedClock, sim: SimulatorPublisher, real: FakeReal
) -> AutomationEngine:
    return AutomationEngine(
        factory=factory, clock=clock, simulator=sim, real_publishers={FB: real}, jitter=lambda: 1.0
    )


ALL_REAL = {n: {"activo": True} for n in ("facebook", "instagram", "whatsapp", "tiktok")}


def test_F2_05_con_modo_real_apagado_solo_se_usa_el_simulador(
    session_factory: sessionmaker[Session], clock: FixedClock, sim: SimulatorPublisher
) -> None:
    real = FakeReal()
    eng = _engine_with_real(session_factory, clock, sim, real)
    job, target_id = enqueue(eng, session_factory, FB)
    eng.worker.run_pending()
    assert real.calls == 0
    assert sim.remote_count() == 1
    assert remote_published(session_factory, target_id).is_simulated is True
    assert eng.queue.get(job.id).status is S.PUBLICADO


@pytest.mark.parametrize("valor", [False, None, "true", 1, "si", [True]])
def test_F2_05_valores_dudosos_de_modo_real_cuentan_como_apagado(
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
    valor: object,
) -> None:
    real = FakeReal()
    eng = _engine_with_real(session_factory, clock, sim, real)
    set_setting(session_factory, "modo_real_redes", {"facebook": {"activo": valor}})
    enqueue(eng, session_factory, FB)
    eng.worker.run_pending()
    assert real.calls == 0


def test_F2_05_con_modo_real_encendido_se_usa_el_adaptador_real(
    session_factory: sessionmaker[Session], clock: FixedClock, sim: SimulatorPublisher
) -> None:
    real = FakeReal()
    eng = _engine_with_real(session_factory, clock, sim, real)
    set_setting(session_factory, "modo_real_redes", ALL_REAL)
    _, target_id = enqueue(eng, session_factory, FB)
    eng.worker.run_pending()
    assert real.calls == 2 and sim.publish_calls == 0
    assert remote_published(session_factory, target_id).is_simulated is False


def test_F2_05_modo_real_sin_adaptador_falla_sin_caer_al_simulador(
    session_factory: sessionmaker[Session], clock: FixedClock, sim: SimulatorPublisher
) -> None:
    eng = _engine_with_real(session_factory, clock, sim, FakeReal())
    set_setting(session_factory, "modo_real_redes", ALL_REAL)
    job, _ = enqueue(eng, session_factory, IG)
    eng.worker.run_pending()
    assert eng.queue.get(job.id).status is S.FALLIDO
    assert sim.publish_calls == 0


def test_F2_05_el_registro_rechaza_un_simulador_que_no_lo_es() -> None:
    with pytest.raises(ValueError, match="simulador"):
        PublisherRegistry(FakeReal(), lambda _p: False)


def test_F2_05_el_simulador_no_importa_modulos_de_red() -> None:
    import app.integrations.simulator.publisher as module

    source = Path(module.__file__).read_text(encoding="utf-8")
    for banned in ("socket", "httpx", "requests", "urllib", "aiohttp", "http.client"):
        assert f"import {banned}" not in source
        assert f"from {banned}" not in source


# ================================================================== F2-06 revalidación
def test_F2_06_promocion_caducada_se_omite_con_motivo(
    engine: AutomationEngine, session_factory: sessionmaker[Session], sim: SimulatorPublisher
) -> None:
    job, target_id = enqueue(engine, session_factory, promotion_valid_to=START - timedelta(days=1))
    engine.worker.run_pending()
    assert engine.queue.get(job.id).status is S.OMITIDO
    assert sim.publish_calls == 0
    assert "caducó" in (remote_published(session_factory, target_id).error_message or "")


def test_F2_06_promocion_que_vence_entre_programar_y_publicar(
    engine: AutomationEngine,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    sim: SimulatorPublisher,
) -> None:
    job, _ = enqueue(
        engine,
        session_factory,
        run_at=START + timedelta(hours=2),
        promotion_valid_to=START + timedelta(hours=1),
    )
    clock.advance(timedelta(hours=2))
    engine.worker.run_pending()
    assert engine.queue.get(job.id).status is S.OMITIDO
    assert sim.publish_calls == 0


def test_F2_06_campana_finalizada_se_omite(
    engine: AutomationEngine, session_factory: sessionmaker[Session]
) -> None:
    job, _ = enqueue(engine, session_factory, campaign_status=CampaignStatus.FINALIZADA)
    engine.worker.run_pending()
    assert engine.queue.get(job.id).status is S.OMITIDO


def test_F2_06_un_revalidador_adicional_puede_vetar(
    engine: AutomationEngine, session_factory: sessionmaker[Session], sim: SimulatorPublisher
) -> None:
    from app.automation.revalidation import RevalidationResult

    class Veto:
        def check(self, session: Session, ctx: object, now: object) -> RevalidationResult:
            return RevalidationResult(False, "El texto ya no cumple las reglas.")

    engine.worker._revalidators.append(Veto())  # type: ignore[arg-type]
    job, _ = enqueue(engine, session_factory)
    engine.worker.run_pending()
    assert engine.queue.get(job.id).status is S.OMITIDO
    assert sim.publish_calls == 0
