"""Reglas del planificador: campañas, promociones vencidas, pesos, administrador, temporada."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.automation.engine import AutomationEngine
from app.core.clock import FixedClock
from app.models.audit import AuditEvent
from app.models.campaigns import PriorityRule
from app.models.content import ContentCategory
from app.models.enums import PublishStatus as S
from app.models.publishing import Job, Post, PostTarget
from app.planning.planner import DeterministicContentPlanner
from app.services.priority_service import PriorityService
from tests.planning.helpers import (
    add_campaign,
    mark_calendar_seeded,
    scheduled_posts,
    seed_catalog,
    slots_between,
)

BOG = ZoneInfo("America/Bogota")
DAY = date(2027, 3, 8)  # lunes


def _run(
    factory: sessionmaker[Session],
    clock: FixedClock,
    planner: DeterministicContentPlanner,
    days: int,
    start: date = DAY,
) -> None:
    for slot in slots_between(start, days):
        clock.set(slot)
        planner.plan_for_slot(slot)


def test_campana_activa_tiene_prioridad_y_respeta_la_frecuencia_maxima(
    session_factory: sessionmaker[Session], clock: FixedClock, planner: DeterministicContentPlanner
) -> None:
    mark_calendar_seeded(session_factory)
    seed_catalog(session_factory)
    ids = [f"dotaciones-{i:02d}" for i in range(8)]
    add_campaign(session_factory, media_drive_ids=ids, max_per_week=3)
    _run(session_factory, clock, planner, 7)
    with session_factory() as s:
        posts = s.scalars(select(Post).order_by(Post.id)).all()
        with_campaign = [p for p in posts if p.campaign_id is not None]
    assert len(posts) == 14
    assert len(with_campaign) == 3  # frecuencia máxima semanal
    first_three = [p.campaign_id for p in posts[:3]]
    assert first_three[0] is not None  # la campaña manda desde la primera franja


def test_campana_de_mayor_prioridad_gana(
    session_factory: sessionmaker[Session], clock: FixedClock, planner: DeterministicContentPlanner
) -> None:
    mark_calendar_seeded(session_factory)
    seed_catalog(session_factory)
    add_campaign(session_factory, name="Baja", media_drive_ids=["bordados-01"], priority=10)
    high = add_campaign(
        session_factory, name="Alta", media_drive_ids=["estampados-01"], priority=90
    )
    _run(session_factory, clock, planner, 1)
    with session_factory() as s:
        assert s.scalars(select(Post.campaign_id).order_by(Post.id)).first() == high


def test_campana_borrador_o_fuera_de_fechas_no_se_usa(
    session_factory: sessionmaker[Session], clock: FixedClock, planner: DeterministicContentPlanner
) -> None:
    from app.models.enums import CampaignStatus

    mark_calendar_seeded(session_factory)
    seed_catalog(session_factory)
    add_campaign(
        session_factory, name="B", media_drive_ids=["bordados-01"], status=CampaignStatus.BORRADOR
    )
    add_campaign(session_factory, name="V", media_drive_ids=["bordados-02"], ends=date(2027, 3, 1))
    _run(session_factory, clock, planner, 3)
    with session_factory() as s:
        assert all(p.campaign_id is None for p in s.scalars(select(Post)))


def test_F6_02_promocion_vencida_no_se_planifica_y_bordes_inclusivos(
    session_factory: sessionmaker[Session], clock: FixedClock, planner: DeterministicContentPlanner
) -> None:
    mark_calendar_seeded(session_factory)
    seed_catalog(session_factory)
    end = datetime(2027, 3, 8, 23, 59, 59, tzinfo=BOG)
    cid = add_campaign(
        session_factory, media_drive_ids=["bordados-01", "bordados-03"], promo_to=end
    )
    # 08:30 y 17:30 del 8 de marzo: vigente (borde 23:59:59 inclusivo)
    just_before = datetime(2027, 3, 8, 23, 59, 59, tzinfo=BOG)
    clock.set(just_before)
    items = planner.plan_for_slot(just_before)
    assert items
    with session_factory() as s:
        assert s.scalars(select(Post.campaign_id)).first() == cid
    # 00:00:00 del día siguiente: vencida, la campaña queda bloqueada con motivo
    midnight = datetime(2027, 3, 9, 0, 0, 0, tzinfo=BOG)
    clock.set(midnight)
    planner.plan_for_slot(midnight)
    with session_factory() as s:
        last = s.scalars(select(Post).order_by(Post.id.desc())).first()
        assert last is not None and last.campaign_id is None
        reglas = (last.extra or {})["decision"]["reglas"]
        assert any("vencidas" in r["detalle"] for r in reglas if r["regla"].startswith("R1"))


def test_F6_02_promocion_que_vence_antes_de_publicar_nunca_sale(
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    planner: DeterministicContentPlanner,
    engine: AutomationEngine,
) -> None:
    mark_calendar_seeded(session_factory)
    seed_catalog(session_factory)
    slot = datetime(2027, 3, 8, 8, 30, tzinfo=BOG)
    add_campaign(
        session_factory, media_drive_ids=["bordados-01"], promo_to=slot + timedelta(hours=1)
    )
    clock.set(slot - timedelta(hours=1))  # ADR-021: se planifica con anticipación
    assert planner.plan_for_slot(slot)
    with session_factory() as s:
        job_ids = [j.id for j in s.scalars(select(Job))]
    for job_id in job_ids:  # el dueño aprueba a tiempo...
        engine.approvals.approve(job_id, session_ref=None)
    clock.set(slot + timedelta(hours=2))  # ...pero la promoción venció antes de publicar
    engine.worker.run_pending()
    with session_factory() as s:
        statuses = {t.status for t in s.scalars(select(PostTarget))}
    assert statuses == {S.OMITIDO}


def test_peso_cero_y_exclusion_del_administrador(
    session_factory: sessionmaker[Session], clock: FixedClock, planner: DeterministicContentPlanner
) -> None:
    mark_calendar_seeded(session_factory)
    seed_catalog(session_factory)
    with session_factory() as s:
        s.scalars(
            select(ContentCategory).where(ContentCategory.slug == "dotaciones")
        ).one().priority = 0
        s.commit()
        PriorityService(s, clock).set_admin_rule(
            name="sin polos", action="excluir", category="camisas_polos"
        )
    _run(session_factory, clock, planner, 10)
    cats = {p["cat"] for p in scheduled_posts(session_factory)}
    assert cats == {"bordados", "estampados"}


def test_regla_preferir_del_administrador_sube_el_reparto(
    session_factory: sessionmaker[Session], clock: FixedClock, make_planner: object
) -> None:
    mark_calendar_seeded(session_factory)
    seed_catalog(session_factory)
    with session_factory() as s:
        PriorityService(s, clock).set_admin_rule(
            name="mas polos", action="preferir", category="camisas_polos", factor=20
        )
    planner = make_planner()  # type: ignore[operator]
    _run(session_factory, clock, planner, 20)
    cats = [p["cat"] for p in scheduled_posts(session_factory)]
    assert cats.count("camisas_polos") >= 8


def test_temporada_aumenta_el_peso_de_las_categorias_sugeridas(
    session_factory: sessionmaker[Session], clock: FixedClock, planner: DeterministicContentPlanner
) -> None:
    seed_catalog(session_factory)  # sin marcar: se siembra el calendario real
    start = date(2027, 5, 1)  # Día de la Madre 9 may: bordados/estampados con 21 días de antelación
    _run(session_factory, clock, planner, 1, start)
    with session_factory() as s:
        events = s.scalars(select(AuditEvent).where(AuditEvent.action == "planner.decision")).all()
        pasos = [
            r["detalle"] for r in (events[0].payload or {})["reglas"] if r["regla"].startswith("R3")
        ]
    assert any("Día de la Madre" in p for p in pasos)


def test_anti_repeticion_se_relaja_solo_si_el_inventario_no_alcanza_y_se_registra(
    session_factory: sessionmaker[Session], clock: FixedClock, planner: DeterministicContentPlanner
) -> None:
    mark_calendar_seeded(session_factory)
    seed_catalog(session_factory, per_category=1)  # 4 archivos para 14 franjas
    _run(session_factory, clock, planner, 7)
    with session_factory() as s:
        details = [
            r["detalle"]
            for p in s.scalars(select(Post))
            for r in (p.extra or {})["decision"]["reglas"]
        ]
    assert any("RELAJADA" in d for d in details)


def test_sin_candidatos_no_publica_y_deja_constancia(
    session_factory: sessionmaker[Session], clock: FixedClock, planner: DeterministicContentPlanner
) -> None:
    mark_calendar_seeded(session_factory)
    slot = datetime(2027, 3, 8, 8, 30, tzinfo=UTC)
    assert planner.plan_for_slot(slot) == ()
    with session_factory() as s:
        assert s.scalars(
            select(AuditEvent).where(AuditEvent.action == "planner.no_content")
        ).first()


def test_limite_diario_no_se_supera(
    session_factory: sessionmaker[Session], clock: FixedClock, make_planner: object
) -> None:
    mark_calendar_seeded(session_factory)
    seed_catalog(session_factory)
    planner = make_planner(max_per_day=lambda: 1)  # type: ignore[operator]
    _run(session_factory, clock, planner, 2)
    assert len(scheduled_posts(session_factory)) == 2  # 1 por día
    with session_factory() as s:
        assert s.scalars(select(AuditEvent).where(AuditEvent.action == "planner.skipped")).first()


def test_reglas_protegidas_sembradas_no_son_reglas_de_administrador(
    session_factory: sessionmaker[Session],
) -> None:
    with session_factory() as s:
        assert s.scalars(select(PriorityRule)).first() is None
