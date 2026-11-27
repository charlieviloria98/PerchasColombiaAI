"""Endpoints del dashboard, estadísticas, métricas, informes y CSV (forma, sesión y CSRF)."""

from __future__ import annotations

import csv
import io
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.clock import FixedClock
from app.models.ai_analytics import AIUsageDaily
from app.models.audit import ErrorLog
from app.models.enums import MediaType, Platform, PublishStatus
from app.services.budget_service import BudgetService
from tests.analytics.helpers import (
    NOW,
    WEEK47_MORNING,
    WEEK48_AFTERNOON,
    WEEK48_MORNING,
    make_campaign,
    make_category,
    make_published,
)

BASE = "http://127.0.0.1:8765"

GETS = [
    "/api/dashboard/summary",
    "/api/stats",
    "/api/analytics/metrics",
    "/api/analytics/recommendations",
    "/api/analytics/proposals",
    "/api/reports",
    "/api/competitors",
    "/api/notifications/unread",
    "/api/notifications",
    "/api/settings/notifications",
    "/api/backups",
]
POSTS = [
    ("/api/analytics/metrics/manual", {"publicacion_id": 1, "alcance": 1}),
    ("/api/analytics/metrics/refresh", None),
    ("/api/analytics/recommendations/generate", None),
    ("/api/analytics/proposals/1/accept", None),
    ("/api/reports/generate", {"tipo": "semanal"}),
    ("/api/competitors", {"nombre": "X"}),
    ("/api/notifications/read-all", None),
    ("/api/backups", {"frase_de_paso": "una frase de paso larga"}),
    ("/api/backups/1/restore", {"confirmacion": "RESTAURAR", "frase_de_paso": "x"}),
]


@pytest.mark.parametrize("url", GETS)
def test_sin_sesion_todo_es_401(anon_client: TestClient, url: str) -> None:
    response = anon_client.get(url)
    assert response.status_code == 401
    assert set(response.json()["error"]) == {"code", "message"}


@pytest.mark.parametrize(("url", "body"), POSTS)
def test_mutaciones_exigen_csrf(
    client: TestClient, url: str, body: dict[str, object] | None
) -> None:
    response = client.post(url, json=body, headers={"Origin": BASE})
    assert response.status_code == 403  # sin X-CSRF-Token
    assert response.json()["error"]["code"] == "csrf_invalido"


@pytest.mark.parametrize("url", GETS)
def test_los_get_responden_200_con_sesion(client: TestClient, url: str) -> None:
    assert client.get(url).status_code == 200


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


def test_resumen_del_dashboard_tiene_la_forma_del_contrato(
    client: TestClient, factory: sessionmaker[Session], csrf_headers: dict[str, str]
) -> None:
    # hoy (2026-12-02): una publicada y una programada para el jueves de la misma semana
    make_published(factory, published_at=NOW - timedelta(hours=1))
    make_published(
        factory,
        status=PublishStatus.PROGRAMADO,
        published_at=NOW + timedelta(days=2),
        media_type=None,
    )
    with factory() as session:
        session.add(ErrorLog(source="publicador", message="falló", resolved=False))
        session.add(AIUsageDaily(day=NOW.date(), model="SIMULADO", cost_micro_usd=2_000_000))
        session.commit()
    with factory() as session:
        BudgetService(session, FixedClock(NOW)).set(100_000, 25_000)
    body = client.get("/api/dashboard/summary").json()
    assert set(body) == {
        "publicaciones_hoy",
        "programadas_semana",
        "fallidas_por_revisar",
        "consumo_ia_mes_cop",
        "presupuesto_publicidad_usado_cop",
        "presupuesto_publicidad_semanal_cop",
        "proximas",
        "por_dia",
    }
    assert body["publicaciones_hoy"] == 1  # la programada es del jueves
    assert body["programadas_semana"] == 1
    assert body["fallidas_por_revisar"] == 1
    assert body["consumo_ia_mes_cop"] == 8000  # USD 2 a 4.000 COP
    assert (
        body["presupuesto_publicidad_usado_cop"],
        body["presupuesto_publicidad_semanal_cop"],
    ) == (
        25_000,
        100_000,
    )
    assert len(body["por_dia"]) == 7 and body["por_dia"][-1] == {
        "dia": "2026-12-02",
        "publicadas": 1,
        "listas_a_mano": 0,
    }
    assert len(body["proximas"]) == 1
    assert {"id", "red", "estado", "simulado"} <= set(body["proximas"][0])
    assert body["proximas"][0]["estado"] == "programado"


def test_stats_por_red_y_serie_solo_con_datos_reales(
    client: TestClient, factory: sessionmaker[Session]
) -> None:
    _seed(factory)
    make_published(factory, platform=Platform.TIKTOK, published_at=WEEK48_MORNING)  # sin métricas
    body = client.get("/api/stats", params={"desde": "2026-11-23", "hasta": "2026-11-29"}).json()
    by_network = {r["red"]: r for r in body["por_red"]}
    assert set(by_network) == {"instagram", "facebook"}  # TikTok sin lecturas: no se inventa
    assert by_network["instagram"] == {
        "red": "instagram",
        "alcance": 1500,
        "interacciones": 200,
        "clics": 0,
    }
    assert by_network["facebook"]["clics"] == 5
    assert body["serie"] == [{"dia": "2026-11-24", "instagram": 1500, "facebook": 300}]
    for bad in ({"desde": "2026-12-01", "hasta": "2026-11-01"}, {"desde": "no-fecha"}):
        assert client.get("/api/stats", params=bad).status_code == 422


def test_metricas_agrupadas_con_comparacion_semana_anterior(
    client: TestClient, factory: sessionmaker[Session]
) -> None:
    _seed(factory)
    body = client.get(
        "/api/analytics/metrics", params={"por": "categoria", "anterior": "true"}
    ).json()
    assert body["periodo"]["etiqueta"] == "2026-W48" and body["anterior"]["etiqueta"] == "2026-W47"
    by_key = {g["clave"]: g for g in body["grupos"]}
    assert by_key["Bordados"]["alcance"] == 1500
    assert body["comparacion"]["alcance_pct"] == 125.0
    for por in ("red", "franja", "tipo", "campana"):
        assert client.get("/api/analytics/metrics", params={"por": por}).status_code == 200
    assert client.get("/api/analytics/metrics", params={"por": "inventada"}).status_code == 422
    month = client.get("/api/analytics/metrics", params={"periodo": "mes"}).json()
    assert month["periodo"]["etiqueta"] == "2026-12"


def test_registro_manual_de_metricas_por_api(
    client: TestClient, factory: sessionmaker[Session], csrf_headers: dict[str, str]
) -> None:
    tiktok = make_published(
        factory, platform=Platform.TIKTOK, published_at=NOW - timedelta(hours=2)
    )
    facebook = make_published(factory, platform=Platform.FACEBOOK)
    ok = client.post(
        "/api/analytics/metrics/manual",
        json={"publicacion_id": tiktok, "alcance": 900, "vistas": 1500},
        headers=csrf_headers,
    )
    assert ok.status_code == 200 and ok.json() == {"guardadas": 2}
    stats = client.get("/api/stats").json()
    assert {"red": "tiktok", "alcance": 900, "interacciones": 0, "clics": 0} in stats["por_red"]
    for body in (
        {"publicacion_id": facebook, "alcance": 5},  # red automática
        {"publicacion_id": tiktok, "alcance": -3},  # negativo
        {"publicacion_id": tiktok, "alcance": "9"},  # texto, no entero
        {"publicacion_id": tiktok},  # vacío
        {"publicacion_id": tiktok, "alcance": 1, "extra": 1},  # campo desconocido
    ):
        response = client.post("/api/analytics/metrics/manual", json=body, headers=csrf_headers)
        assert response.status_code in (422, 404), body
        assert "message" in response.json()["error"]
    assert (
        client.post(
            "/api/analytics/metrics/manual",
            json={"publicacion_id": 99999, "alcance": 1},
            headers=csrf_headers,
        ).status_code
        == 404
    )


def test_refresco_manual_usa_la_fuente_enchufada(
    client: TestClient, factory: sessionmaker[Session], csrf_headers: dict[str, str]
) -> None:
    make_published(factory, published_at=NOW - timedelta(days=1))
    body = client.post("/api/analytics/metrics/refresh", headers=csrf_headers).json()
    assert body == {"leidas": 1, "no_disponibles": 0, "con_error": 0, "omitidas_recientes": 0}


# ------------------------------------------------------------------------ informes
def test_informes_se_generan_se_listan_y_se_consultan(
    client: TestClient, factory: sessionmaker[Session], csrf_headers: dict[str, str]
) -> None:
    _seed(factory)
    created = client.post("/api/reports/generate", json={"tipo": "semanal"}, headers=csrf_headers)
    assert created.status_code == 200
    item = created.json()
    assert set(item) == {"id", "tipo", "periodo", "creado_en"}
    assert (item["tipo"], item["periodo"]) == ("semanal", "2026-W48")
    again = client.post("/api/reports/generate", json={"tipo": "semanal"}, headers=csrf_headers)
    assert again.json()["id"] == item["id"]  # un informe por periodo
    client.post("/api/reports/generate", json={"tipo": "mensual"}, headers=csrf_headers)

    page = client.get("/api/reports").json()
    assert page["total"] == 2 and {i["tipo"] for i in page["items"]} == {"semanal", "mensual"}
    assert client.get("/api/reports", params={"tipo": "mensual"}).json()["total"] == 1
    detail = client.get(f"/api/reports/{item['id']}").json()
    assert detail["contenido"]["totales"]["alcance"] == 1800
    assert detail["contenido"]["comparacion"]["alcance_pct"] == 125.0
    assert any("Correlación, no causalidad" in line for line in detail["contenido"]["resumen"])
    assert client.get("/api/reports/9999").status_code == 404
    assert (
        client.post(
            "/api/reports/generate", json={"tipo": "anual"}, headers=csrf_headers
        ).status_code
        == 422
    )


def test_csv_sin_inyeccion_de_formulas(
    client: TestClient, factory: sessionmaker[Session], csrf_headers: dict[str, str]
) -> None:
    evil = [
        '=HYPERLINK("http://malo","x")',
        "+cmd|' /C calc'!A0",
        "-2+3",
        "@SUM(1+1)",
        "\tTAB",
        "  =oculta",
    ]
    for i, name in enumerate(evil):
        category = make_category(factory, f"c{i}", name)
        campaign = make_campaign(factory, name)
        make_published(
            factory,
            category_id=category,
            campaign_id=campaign,
            published_at=WEEK48_MORNING,
            metrics={"reach": 10, "interactions": 1},
        )
    item = client.post(
        "/api/reports/generate", json={"tipo": "semanal"}, headers=csrf_headers
    ).json()
    response = client.get(f"/api/reports/{item['id']}/export.csv")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert (
        response.headers["content-disposition"]
        == 'attachment; filename="informe-semanal-2026-W48.csv"'
    )
    text = response.content.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))
    assert rows[0][:3] == ["seccion", "clave", "publicaciones"]
    cells = [cell for row in rows[1:] for cell in row]
    assert not [c for c in cells if c[:1] in "=+-@\t\r"]  # ninguna celda empieza como fórmula
    claves = {row[1] for row in rows[1:]}
    assert '\'=HYPERLINK("http://malo","x")' in claves and "'-2+3" in claves
    assert "'@SUM(1+1)" in claves and "'  =oculta" in claves


def test_informe_sin_datos_dice_que_no_hay_metricas(
    client: TestClient, csrf_headers: dict[str, str]
) -> None:
    item = client.post(
        "/api/reports/generate", json={"tipo": "mensual"}, headers=csrf_headers
    ).json()
    detail = client.get(f"/api/reports/{item['id']}").json()["contenido"]
    assert detail["totales"]["alcance"] is None  # "no disponible", no 0
    assert any("Aún no hay métricas" in line for line in detail["resumen"])
