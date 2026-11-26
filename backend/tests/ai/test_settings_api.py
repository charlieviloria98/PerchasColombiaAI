"""GET/PUT /api/settings/ai con la forma exacta del Contrato API."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.schemas.ai import COP_PER_USD


def test_get_devuelve_la_forma_del_contrato_con_valores_por_defecto(client: TestClient) -> None:
    response = client.get("/api/settings/ai")
    assert response.status_code == 200
    assert response.json() == {
        "proveedor": "claude",
        "modelo": "claude-opus-5-5",
        "limite_mensual_cop": 10 * COP_PER_USD,
    }


def test_put_guarda_modelo_y_limite_y_conserva_el_resto(
    client: TestClient, csrf_headers: dict[str, str]
) -> None:
    response = client.put(
        "/api/settings/ai",
        json={"proveedor": "claude", "modelo": "claude-haiku-5-5", "limite_mensual_cop": 80_000},
        headers=csrf_headers,
    )
    assert response.status_code == 200, response.text
    assert response.json() == {
        "proveedor": "claude",
        "modelo": "claude-haiku-5-5",
        "limite_mensual_cop": 80_000,
    }
    assert client.get("/api/settings/ai").json()["limite_mensual_cop"] == 80_000
    # la configuración interna conserva el esfuerzo y guarda el tope en USD
    internal = client.get("/api/settings").json()["settings"]["ia"]
    assert internal["tope_mensual_usd"] == 80_000 / COP_PER_USD
    assert internal["effort_copy"] == "low" and internal["effort_analisis"] == "medium"
    assert internal["modelo"] == "claude-haiku-5-5"


def test_put_parcial_solo_cambia_lo_enviado(
    client: TestClient, csrf_headers: dict[str, str]
) -> None:
    client.put("/api/settings/ai", json={"modelo": "claude-sonnet-5-5"}, headers=csrf_headers)
    body = client.get("/api/settings/ai").json()
    assert body["modelo"] == "claude-sonnet-5-5" and body["limite_mensual_cop"] == 40_000


def test_put_rechaza_modelos_fuera_de_la_lista_blanca(
    client: TestClient, csrf_headers: dict[str, str]
) -> None:
    for modelo in ("gpt-4o", "claude-opus-4-8", "claude-opus-5-5-20261001", ""):
        response = client.put("/api/settings/ai", json={"modelo": modelo}, headers=csrf_headers)
        assert response.status_code == 422, modelo
        assert response.json()["error"]["code"] == "validacion"
    assert client.get("/api/settings/ai").json()["modelo"] == "claude-opus-5-5"


def test_put_rechaza_proveedor_desconocido_limites_invalidos_y_campos_extra(
    client: TestClient, csrf_headers: dict[str, str]
) -> None:
    bad_bodies = [
        {"proveedor": "openai"},
        {"limite_mensual_cop": -1},
        {"limite_mensual_cop": 10**10},
        {"limite_mensual_cop": 1.5},
        {"limite_mensual_cop": "mucho"},
        {"modelo": "claude-opus-5-5", "temperature": 1},
    ]
    for body in bad_bodies:
        response = client.put("/api/settings/ai", json=body, headers=csrf_headers)
        assert response.status_code == 422, body


def test_put_exige_csrf_y_sesion(
    client: TestClient, anon_client: TestClient, csrf_headers: dict[str, str]
) -> None:
    sin_csrf = {k: v for k, v in csrf_headers.items() if k != "X-CSRF-Token"}
    assert client.put("/api/settings/ai", json={}, headers=sin_csrf).status_code == 403


def test_get_con_modelo_heredado_fuera_de_la_lista_muestra_el_predeterminado(
    client: TestClient, csrf_headers: dict[str, str]
) -> None:
    # La ruta genérica (clave ``ia``) acepta cualquier nombre de modelo bien formado...
    client.put("/api/settings/ia", json={"valor": {"modelo": "gpt-4o-mini"}}, headers=csrf_headers)
    # ...pero el contrato del panel nunca expone un modelo fuera de la lista blanca.
    body = client.get("/api/settings/ai").json()
    assert body["modelo"] == "claude-opus-5-5"
