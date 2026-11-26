"""Prioridades (admin e IA), presupuesto semanal y calendario comercial."""

from __future__ import annotations

import pathlib
from datetime import date, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.clock import FixedClock
from app.models.audit import AuditEvent
from app.models.campaigns import Campaign, PriorityRule, Promotion
from app.models.content import ContentCategory
from app.services.budget_service import BudgetGuard, BudgetService
from app.services.commercial_calendar_service import CommercialCalendarService
from app.services.priority_adjustment import PriorityAdjuster, ProposedAdjustment
from tests.planning.helpers import seed_catalog


def _weights(factory: sessionmaker[Session]) -> dict[str, int]:
    with factory() as s:
        return {c.slug: c.priority for c in s.scalars(select(ContentCategory))}


# ------------------------------------------------------------------ F6-01
def test_F6_01_ia_dentro_de_rango_se_aplica_y_fuera_de_rango_se_rechaza(
    session_factory: sessionmaker[Session], clock: FixedClock
) -> None:
    seed_catalog(session_factory)
    with session_factory() as s:
        adj = PriorityAdjuster(s, clock)
        adj.ensure_rules()
        out = adj.apply(
            [
                ProposedAdjustment("bordados", 60, "rinde mejor"),  # 50 +/- 20 -> ok
                ProposedAdjustment("estampados", 99, "x"),  # 30 +/- 20 -> fuera
                ProposedAdjustment("dotaciones", float("nan")),
            ]
        )
    assert [a.category for a in out.applied] == ["Bordados"]
    assert {r.target for r in out.rejected} == {"estampados", "dotaciones"}
    assert "fuera del rango" in next(r.reason for r in out.rejected if r.target == "estampados")
    weights = _weights(session_factory)
    assert weights["bordados"] == 60 and weights["estampados"] == 30
    with session_factory() as s:
        audit = s.scalars(
            select(AuditEvent).where(AuditEvent.action == "priorities.ai_adjustment")
        ).one()
        assert audit.actor == "ia" and len(audit.payload["rechazadas"]) == 2  # type: ignore[index]


def test_F6_01_reglas_protegidas_nunca_cambian(
    session_factory: sessionmaker[Session], clock: FixedClock
) -> None:
    seed_catalog(session_factory)
    with session_factory() as s:
        adj = PriorityAdjuster(s, clock)
        adj.ensure_rules()
        out = adj.apply(
            [
                ProposedAdjustment("productos_prioritarios_obligatorios", 0),
                ProposedAdjustment("limites_publicacion", 99),
                ProposedAdjustment("precios", 1),
                ProposedAdjustment("descuentos", 1),
                ProposedAdjustment("horarios", 1),
                ProposedAdjustment("no_existe", 1),
            ]
        )
        before = {
            r.name: (r.weight, r.min_weight, r.max_weight) for r in s.scalars(select(PriorityRule))
        }
    assert out.applied == () and len(out.rejected) == 6
    assert all("protegida" in r.reason for r in out.rejected[:5])
    with session_factory() as s:
        after = {
            r.name: (r.weight, r.min_weight, r.max_weight) for r in s.scalars(select(PriorityRule))
        }
    assert before == after


def test_F6_01_un_lote_no_mueve_dos_veces_la_misma_categoria(
    session_factory: sessionmaker[Session], clock: FixedClock
) -> None:
    seed_catalog(session_factory)
    with session_factory() as s:
        adj = PriorityAdjuster(s, clock)
        adj.ensure_rules()
        out = adj.apply([ProposedAdjustment("bordados", 55), ProposedAdjustment("Bordados", 65)])
    assert len(out.applied) == 1 and len(out.rejected) == 1


def test_rango_configurable_por_el_administrador(
    session_factory: sessionmaker[Session], clock: FixedClock
) -> None:
    seed_catalog(session_factory)
    with session_factory() as s:
        adj = PriorityAdjuster(s, clock)
        adj.ensure_rules()
        adj.set_range("estampados", 0, 100)
        assert len(adj.apply([ProposedAdjustment("estampados", 99)]).applied) == 1


def test_endpoints_de_prioridades(
    client: TestClient, csrf_headers: dict[str, str], api_factory: sessionmaker[Session]
) -> None:
    seed_catalog(api_factory)
    got = client.get("/api/priorities").json()
    assert set(got) == {"items", "total", "page", "page_size"}
    assert {"categoria": "Bordados", "peso": 50} in got["items"]
    ok = client.put(
        "/api/priorities",
        json={"items": [{"categoria": "Bordados", "peso": 80}]},
        headers=csrf_headers,
    )
    assert ok.status_code == 200 and {"categoria": "Bordados", "peso": 80} in ok.json()["items"]
    for bad in (
        {"items": [{"categoria": "Bordados", "peso": 101}]},
        {"items": [{"categoria": "Bordados", "peso": -1}]},
        {"items": [{"categoria": "Nada", "peso": 5}]},
        {"items": [{"categoria": "Bordados", "peso": 5}, {"categoria": "bordados", "peso": 6}]},
        {"items": []},
    ):
        assert client.put("/api/priorities", json=bad, headers=csrf_headers).status_code == 422
    assert _weights(api_factory)["bordados"] == 80  # lo inválido no cambió nada
    with api_factory() as s:
        assert s.scalars(select(AuditEvent).where(AuditEvent.action == "priorities.update")).first()


# ------------------------------------------------------------------ presupuesto
def test_endpoint_de_presupuesto_forma_y_validaciones(
    client: TestClient, csrf_headers: dict[str, str]
) -> None:
    assert client.get("/api/settings/budget").json() == {"semanal_cop": 0, "usado_cop": 0}
    put = client.put(
        "/api/settings/budget",
        json={"semanal_cop": 500_000, "usado_cop": 20_000},
        headers=csrf_headers,
    )
    assert put.status_code == 200 and put.json() == {"semanal_cop": 500_000, "usado_cop": 20_000}
    assert client.get("/api/settings/budget").json() == put.json()
    only_cap = client.put(
        "/api/settings/budget", json={"semanal_cop": 600_000}, headers=csrf_headers
    )
    assert only_cap.json() == {"semanal_cop": 600_000, "usado_cop": 20_000}
    for bad in ({"semanal_cop": -1}, {"semanal_cop": "10"}, {"semanal_cop": 1.5}, {}):
        assert client.put("/api/settings/budget", json=bad, headers=csrf_headers).status_code == 422
    spend = client.post(
        "/api/settings/budget/gasto", json={"monto_cop": 30_000}, headers=csrf_headers
    )
    assert spend.json() == {"semanal_cop": 600_000, "usado_cop": 50_000}
    assert (
        client.post(
            "/api/settings/budget/gasto", json={"monto_cop": 0}, headers=csrf_headers
        ).status_code
        == 422
    )


def test_presupuesto_nueva_semana_hereda_el_tope_y_reinicia_el_gasto(
    session_factory: sessionmaker[Session], clock: FixedClock
) -> None:
    with session_factory() as s:
        BudgetService(s, clock).set(100_000, 40_000)
    clock.advance(timedelta(days=7))
    with session_factory() as s:
        assert BudgetService(s, clock).current().model_dump() == {
            "semanal_cop": 100_000,
            "usado_cop": 0,
        }


def test_budget_guard_no_deja_superar_el_tope(
    session_factory: sessionmaker[Session], clock: FixedClock
) -> None:
    denied: list[str] = []
    guard = BudgetGuard(session_factory, clock, on_denied=lambda c: denied.append(c.reason))
    assert not guard.check(1).allowed  # sin presupuesto configurado
    with session_factory() as s:
        BudgetService(s, clock).set(100_000, 90_000)
    assert guard.check(10_000).allowed
    over = guard.check(10_001)
    assert not over.allowed and over.available_cop == 10_000 and denied
    with session_factory() as s:
        BudgetService(s, clock).register_spend(10_000)
    assert not guard.check(1).allowed


def test_F6_04_ningun_codigo_llama_a_la_marketing_api() -> None:
    root = pathlib.Path(__file__).resolve().parents[2] / "app"
    needles = ("ads_management", "/act_", "graph.facebook.com/act")
    own = [
        p
        for p in root.rglob("*.py")
        if "planning" in p.parts or p.name.startswith(("budget_", "campaign_", "manual_post"))
    ]
    assert own
    for path in own:
        text = path.read_text(encoding="utf-8")
        assert not any(n in text for n in needles), path


# ------------------------------------------------------------------ calendario
def test_fechas_2027_exactas(session_factory: sessionmaker[Session], clock: FixedClock) -> None:
    with session_factory() as s:
        service = CommercialCalendarService(s, clock)
        rows = service.rows_between(date(2027, 1, 1), date(2027, 12, 31))
        by_name: dict[str, list[date]] = {}
        for r in rows:
            by_name.setdefault(r.name, []).append(r.day)
    assert by_name["Carnaval de Barranquilla"] == [date(2027, 2, d) for d in (6, 7, 8, 9)]
    assert by_name["Día de la Madre"] == [date(2027, 5, 9)]
    assert by_name["Día del Padre"] == [date(2027, 6, 20)]
    assert by_name["Amor y Amistad"] == [date(2027, 9, 18)]
    assert by_name["Black Friday"] == [date(2027, 11, 26)]
    assert by_name["Halloween / Día de los niños"] == [date(2027, 10, 31)]
    assert by_name["Navidad"] == [date(2027, 12, 25)]
    assert by_name["Fin de año"] == [date(2027, 12, 31)]
    assert by_name["Día del Trabajo"] == [date(2027, 5, 1)]
    chiquinquira = next(v for k, v in by_name.items() if "Chiquinquir" in k)
    assert chiquinquira == [date(2027, 7, 12)] and chiquinquira[0].weekday() == 0
    assert "Regreso a clases (por confirmar)" in by_name


def test_19_festivos_2027_y_cobertura_2026_a_2028(
    session_factory: sessionmaker[Session], clock: FixedClock
) -> None:
    from app.models.enums import CalendarKind

    with session_factory() as s:
        service = CommercialCalendarService(s, clock)
        service.ensure_seeded()
        assert service.ensure_seeded() == 0  # idempotente
        rows = service.rows_between(date(2026, 1, 1), date(2028, 12, 31))
        festivos_2027 = [r for r in rows if r.day.year == 2027 and r.kind is CalendarKind.FESTIVO]
    assert len(festivos_2027) == 19
    assert {r.day.year for r in rows} == {2026, 2027, 2028}
    assert all(r.source and r.rule for r in rows)


def test_marca_verificada_y_por_confirmar(
    session_factory: sessionmaker[Session], clock: FixedClock
) -> None:
    with session_factory() as s:
        rows = CommercialCalendarService(s, clock).rows_between(
            date(2027, 1, 1), date(2027, 12, 31)
        )
        flags = {r.name: r.verified for r in rows}
    assert flags["Carnaval de Barranquilla"] is False
    assert flags["Regreso a clases (por confirmar)"] is False
    assert flags["Día de la Madre"] is True


def test_endpoint_calendario_forma_exacta(
    client: TestClient, api_factory: sessionmaker[Session]
) -> None:
    got = client.get("/api/calendar", params={"desde": "2027-02-01", "hasta": "2027-02-28"})
    assert got.status_code == 200
    body = got.json()
    assert set(body) == {"items", "fechas_comerciales"} and body["items"] == []
    assert {"fecha": "2027-02-06", "nombre": "Carnaval de Barranquilla"} in body[
        "fechas_comerciales"
    ]
    assert all(set(d) == {"fecha", "nombre"} for d in body["fechas_comerciales"])
    assert (
        client.get(
            "/api/calendar", params={"desde": "2027-03-01", "hasta": "2027-02-01"}
        ).status_code
        == 422
    )
    assert client.get("/api/calendar", params={"desde": "no-fecha"}).status_code == 422


def test_calendario_incluye_publicaciones_programadas(
    client: TestClient, api_factory: sessionmaker[Session], clock: FixedClock
) -> None:
    from app.automation.slots import SlotCalendar
    from tests.planning.helpers import SCHEDULE, mark_calendar_seeded

    mark_calendar_seeded(api_factory)
    seed_catalog(api_factory, per_category=1)
    from app.ai.factory import build_copy_service_factory
    from app.ai.simulated import SimulatedTextProvider
    from app.planning.planner import DeterministicContentPlanner
    from app.schemas.settings import IaConfig
    from tests.planning.helpers import FakeAdapter, FakeSource

    planner = DeterministicContentPlanner(
        factory=api_factory,
        clock=clock,
        adapter=FakeAdapter(),
        copy_factory=build_copy_service_factory(
            SimulatedTextProvider(), clock, IaConfig, lambda r: None
        ),
        media_source=FakeSource(),
    )
    slot = SlotCalendar(SCHEDULE).slots_on(date(2027, 3, 8))[0]
    started = clock.now()
    clock.set(slot)
    planner.plan_for_slot(slot)
    clock.set(started)  # la sesión del panel sigue vigente
    items = client.get(
        "/api/calendar", params={"desde": "2027-03-08", "hasta": "2027-03-08"}
    ).json()["items"]
    assert items and {i["red"] for i in items} <= {"instagram", "facebook", "tiktok", "whatsapp"}
    assert all(
        i["simulado"] is True and i["programada_para"].startswith("2027-03-08T08:30") for i in items
    )


def test_propuestas_nunca_crean_descuentos_ni_ofertas(
    session_factory: sessionmaker[Session], clock: FixedClock
) -> None:
    with session_factory() as s:
        service = CommercialCalendarService(s, clock)
        proposals = service.proposals(date(2027, 4, 1), date(2027, 6, 30))
        keys = {p.key for p in proposals}
        assert {"dia_de_la_madre", "dia_del_padre"} <= keys
        madre = next(p for p in proposals if p.key == "dia_de_la_madre")
        assert madre.publish_from == date(2027, 5, 9) - timedelta(days=21)
        assert set(madre.categories) == {"bordados", "estampados"}
        campaign = service.create_draft(madre)
        assert campaign.status.value == "BORRADOR"
        assert s.scalars(select(Promotion)).first() is None
        assert s.scalars(select(Campaign)).one().authorized_conditions is None
        assert "no crea descuentos" in (campaign.description or "")


def test_endpoint_de_propuestas(client: TestClient) -> None:
    body = client.get(
        "/api/calendar/propuestas", params={"desde": "2027-04-01", "hasta": "2027-06-30"}
    ).json()
    assert body["total"] == len(body["items"]) > 0
    assert all("descuentos" in i["nota"] for i in body["items"])
