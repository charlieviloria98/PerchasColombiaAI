"""API ``/api/fuentes``: códigos F7-04, validaciones, pausa, baja con pendientes y topes."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.audit import verify_chain
from app.fuentes.runtime import FuentesRuntime
from app.models.audit import AuditEvent
from app.models.publishing import Job
from tests.fuentes.fakes import FakeCdn, FakeScrape
from tests.fuentes.test_pipeline import _publish_feed


def test_alta_sin_codigo_es_428_y_no_crea_nada(
    ready: FuentesRuntime, client: TestClient, register: Callable[..., Any]
) -> None:
    response = register(codigo=None)
    assert response.status_code == 428
    assert client.get("/api/fuentes").json()["items"] == []


def test_alta_con_casilla_en_false_o_formato_invalido_es_422(
    ready: FuentesRuntime, register: Callable[..., Any]
) -> None:
    assert register(permiso_confirmado=False, codigo="123456").status_code == 422
    assert register(declaracion_version="v2", codigo="123456").status_code == 422
    assert register("https://evil.com/ana", codigo="123456").status_code == 422
    assert register("https://www.instagram.com/p/ABC/", codigo="123456").status_code == 422


def test_alta_correcta_duplicada_y_maximo(
    ready: FuentesRuntime, client: TestClient, register: Callable[..., Any]
) -> None:
    created = register()
    assert created.status_code == 201
    body = created.json()
    assert body["red"] == "instagram" and body["cuenta"] == "@ana.gomez"
    assert body["redes_destino"] == ["instagram", "facebook"]
    assert body["contadores"] == {
        "descargadas": 0,
        "pendientes_aprobacion": 0,
        "publicadas": 0,
        "descartadas": 0,
    }
    assert register("ANA.GOMEZ").status_code == 409  # misma cuenta, otra escritura
    for number in range(19):
        assert register(f"@usuario{number}").status_code == 201
    assert register("@uno_mas").status_code == 422  # máximo de 20
    assert len(client.get("/api/fuentes").json()["items"]) == 20


def test_el_codigo_no_se_gasta_si_la_cuenta_es_invalida(
    ready: FuentesRuntime,
    client: TestClient,
    csrf_headers: dict[str, str],
    codes: list[tuple[str, str]],
    register: Callable[..., Any],
) -> None:
    assert register("https://evil.com/ana").status_code in (422, 428)
    client.post(
        "/api/confirmation/request", json={"accion": "registrar_fuente"}, headers=csrf_headers
    )
    code = codes[-1][1]
    assert register("https://evil.com/ana", codigo=code).status_code == 422
    assert register(codigo=code).status_code == 201  # el mismo código sigue valiendo


def test_auditoria_encadenada_tras_alta_pausa_y_baja(
    ready: FuentesRuntime,
    client: TestClient,
    csrf_headers: dict[str, str],
    register: Callable[..., Any],
) -> None:
    fuente_id = register().json()["id"]
    assert (
        client.patch(
            f"/api/fuentes/{fuente_id}", json={"estado": "PAUSADA"}, headers=csrf_headers
        ).json()["estado"]
        == "PAUSADA"
    )
    resumed = client.patch(
        f"/api/fuentes/{fuente_id}", json={"estado": "ACTIVA"}, headers=csrf_headers
    ).json()
    assert resumed["estado"] == "ACTIVA" and resumed["motivo_pausa"] is None
    assert (
        client.delete(
            f"/api/fuentes/{fuente_id}?retirar_pendientes=false", headers=csrf_headers
        ).status_code
        == 200
    )
    assert client.delete(f"/api/fuentes/{fuente_id}", headers=csrf_headers).status_code == 404
    with ready.app.state.session_factory() as session:
        actions = [e.action for e in session.scalars(select(AuditEvent))]
        assert {
            "fuentes.source_registered",
            "fuentes.source_updated",
            "fuentes.source_removed",
        } <= set(actions)
        assert verify_chain(session, ready.app.state.audit_key).ok


def test_baja_rechaza_los_trabajos_pendientes_de_aprobacion(
    ready: FuentesRuntime,
    client: TestClient,
    csrf_headers: dict[str, str],
    register: Callable[..., Any],
    composio: FakeScrape,
    cdn: FakeCdn,
) -> None:
    fuente_id = register().json()["id"]
    _publish_feed(composio, cdn, "C1")
    ready.runner.run_daily()
    listing = client.get("/api/fuentes").json()["items"][0]
    assert listing["contadores"]["pendientes_aprobacion"] == 2
    removed = client.delete(
        f"/api/fuentes/{fuente_id}?retirar_pendientes=true", headers=csrf_headers
    )
    assert removed.json()["pendientes_rechazadas"] == 2
    with ready.app.state.session_factory() as session:
        assert {j.status.value for j in session.scalars(select(Job))} == {"OMITIDO"}


def test_publicaciones_sin_url_ni_texto_de_origen(
    ready: FuentesRuntime,
    client: TestClient,
    register: Callable[..., Any],
    composio: FakeScrape,
    cdn: FakeCdn,
) -> None:
    fuente_id = register().json()["id"]
    _publish_feed(composio, cdn, "C1")
    ready.runner.run_daily()
    page = client.get(f"/api/fuentes/{fuente_id}/publicaciones?page=1")
    assert page.status_code == 200
    item = page.json()["items"][0]
    assert item["estado"] == "EN_COLA" and item["estado_trabajo"] == "PENDIENTE_APROBACION"
    assert set(item) == {
        "id",
        "fecha_origen",
        "tipo",
        "estado",
        "motivo",
        "post_id",
        "estado_trabajo",
    }
    assert "http" not in page.text and "Texto privado" not in page.text


def test_leer_ahora_topes_y_precondiciones(
    ready: FuentesRuntime,
    client: TestClient,
    csrf_headers: dict[str, str],
    register: Callable[..., Any],
) -> None:
    launched: list[int] = []
    ready.launcher = launched.append
    fuente_id = register().json()["id"]
    url = f"/api/fuentes/{fuente_id}/leer-ahora"
    assert client.post("/api/fuentes/999/leer-ahora", headers=csrf_headers).status_code == 404
    assert client.post(url, headers=csrf_headers).status_code == 202 and launched == [fuente_id]
    # Una lectura en curso -> 409.
    ready.runner._lock.acquire()
    try:
        assert client.post(url, headers=csrf_headers).status_code == 409
    finally:
        ready.runner._lock.release()
    # Presupuesto en pausa -> 412.
    ready.budget.pause_month()
    assert client.post(url, headers=csrf_headers).status_code == 412


def test_leer_ahora_429_por_menos_de_6_horas_y_por_tope_diario(
    ready: FuentesRuntime,
    client: TestClient,
    csrf_headers: dict[str, str],
    register: Callable[..., Any],
) -> None:
    ready.launcher = lambda _id: None
    fuente_id = register().json()["id"]
    url = f"/api/fuentes/{fuente_id}/leer-ahora"
    from app.models.fuentes import FuenteAutorizada, FuenteLectura

    now = ready.app.state.clock.now()
    with ready.app.state.session_factory() as session:
        row = session.get(FuenteAutorizada, fuente_id)
        assert row is not None
        row.ultima_lectura_en = now - timedelta(hours=2)
        session.commit()
    assert client.post(url, headers=csrf_headers).status_code == 429
    with ready.app.state.session_factory() as session:
        row = session.get(FuenteAutorizada, fuente_id)
        assert row is not None
        row.ultima_lectura_en = now - timedelta(hours=7)
        for _ in range(5):
            session.add(
                FuenteLectura(
                    fuente_id=fuente_id,
                    herramienta="x",
                    origen="MANUAL",
                    iniciada_en=now,
                    resultado="OK",
                    items_recibidos=0,
                    costo_micro_usd=0,
                    mes_local="2027-02",
                )
            )
        session.commit()
    assert client.post(url, headers=csrf_headers).status_code == 429


def test_presupuesto_subir_pide_codigo_y_bajar_no(
    ready: FuentesRuntime,
    client: TestClient,
    csrf_headers: dict[str, str],
    codes: list[tuple[str, str]],
) -> None:
    assert (
        client.put(
            "/api/fuentes/config", json={"presupuesto_mensual_usd": 5}, headers=csrf_headers
        ).status_code
        == 428
    )
    lowered = client.put(
        "/api/fuentes/config", json={"presupuesto_mensual_usd": 1}, headers=csrf_headers
    )
    assert lowered.status_code == 200 and lowered.json()["limite_usd"] == 1
    client.post(
        "/api/confirmation/request",
        json={"accion": "subir_presupuesto_fuentes"},
        headers=csrf_headers,
    )
    raised = client.put(
        "/api/fuentes/config",
        json={"presupuesto_mensual_usd": 3, "codigo": codes[-1][1]},
        headers=csrf_headers,
    )
    assert raised.status_code == 200 and raised.json()["limite_usd"] == 3


def test_conexion_y_listado(ready: FuentesRuntime, client: TestClient) -> None:
    assert client.get("/api/fuentes/conexion").json() == {
        "estado": "OK",
        "mensaje": "Conexión lista",
    }
    data = client.get("/api/fuentes").json()
    assert set(data) == {"items", "conexion", "presupuesto", "proxima_lectura", "lectura_en_curso"}
    assert data["presupuesto"]["limite_usd"] == 2.0 and data["lectura_en_curso"] is False


def test_sin_clave_de_composio_la_conexion_lo_dice(app: Any, client: TestClient) -> None:
    body = client.get("/api/fuentes/conexion").json()
    assert body == {"estado": "SIN_CLAVE_COMPOSIO", "mensaje": "Falta la clave de Composio"}
