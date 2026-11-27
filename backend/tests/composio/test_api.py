"""``/api/composio/*``: clave nunca devuelta, estado, cuentas, desconexión, sesión, CSRF, Origin."""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.integrations.composio import constants as c
from app.integrations.composio.runtime import ComposioRuntime
from app.models.audit import AuditEvent
from app.models.config_models import SecretRef
from tests.composio.fake_composio import (
    API_KEY,
    FB_ACCOUNT,
    IG_ACCOUNT,
    IG_USER,
    PAGE_ID,
    FakeComposio,
)

BASE = "http://127.0.0.1:8765"
FB_CHOICE = {"connected_account_id": FB_ACCOUNT, "target_id": PAGE_ID, "etiqueta": "Perchas"}
IG_CHOICE = {"connected_account_id": IG_ACCOUNT, "target_id": IG_USER}


def runtime_of(app: FastAPI) -> ComposioRuntime:
    runtime: ComposioRuntime = app.state.composio_runtime
    return runtime


def save_key(client: TestClient, headers: dict[str, str], key: str = API_KEY) -> Any:
    return client.post("/api/composio/credentials", json={"api_key": key}, headers=headers)


def choose(client: TestClient, headers: dict[str, str], **body: Any) -> Any:
    return client.put("/api/composio/accounts", json=body, headers=headers)


def test_exige_sesion_origin_y_csrf(client: TestClient, csrf_headers: dict[str, str]) -> None:
    fresh = TestClient(client.app, base_url=BASE)
    assert fresh.get("/api/composio/status").status_code == 401  # sin sesión
    body = {"api_key": API_KEY}
    assert client.post("/api/composio/credentials", json=body).status_code == 403  # sin CSRF/Origin
    bad_origin = {**csrf_headers, "Origin": "https://evil.example.com"}
    assert (
        client.post("/api/composio/credentials", json=body, headers=bad_origin).status_code == 403
    )
    for method, path in (("PUT", "/api/composio/accounts"), ("POST", "/api/composio/disconnect")):
        assert client.request(method, path, json={}).status_code == 403
    assert not runtime_of(client.app).configured  # nada se guardó


def test_guardar_clave_va_solo_al_secret_store_y_nunca_se_devuelve(
    client: TestClient, csrf_headers: dict[str, str]
) -> None:
    response = save_key(client, csrf_headers)
    assert response.status_code == 200 and response.json() == {"configurada": True}
    assert API_KEY not in response.text
    runtime = runtime_of(client.app)
    assert runtime.secrets.get(c.SECRET_API_KEY) == API_KEY
    with runtime.session_factory() as session:
        assert session.scalar(select(SecretRef).where(SecretRef.name == c.SECRET_API_KEY))
        events = list(session.scalars(select(AuditEvent)))
    assert "composio.credentials_saved" in [e.action for e in events]
    assert all(API_KEY not in json.dumps(e.payload) for e in events)
    for path in ("/api/composio/status", "/api/composio/accounts"):
        assert API_KEY not in client.get(path).text


@pytest.mark.parametrize("bad", ["corta", "con espacios dentro de la clave", " " * 12, ""])
def test_clave_invalida_se_rechaza_sin_guardar(
    client: TestClient, csrf_headers: dict[str, str], bad: str
) -> None:
    response = save_key(client, csrf_headers, bad)
    assert response.status_code == 422
    assert bad.strip() == "" or bad not in response.text
    assert not runtime_of(client.app).configured


def test_clave_con_campos_extra_se_rechaza(
    client: TestClient, csrf_headers: dict[str, str]
) -> None:
    response = client.post(
        "/api/composio/credentials", json={"api_key": API_KEY, "otro": 1}, headers=csrf_headers
    )
    assert response.status_code == 422


def test_estado_sin_clave(client: TestClient) -> None:
    data = client.get("/api/composio/status").json()
    assert data["configurada"] is False and data["alcanzable"] is None
    assert {r["estado"] for r in data["redes"]} == {"SIN_ELEGIR"}
    assert data["version_herramientas"] == c.DEFAULT_TOOLKIT_VERSION


def test_cuentas_exige_clave(client: TestClient) -> None:
    response = client.get("/api/composio/accounts")
    assert response.status_code == 409 and response.json()["error"]["code"] == "composio_sin_clave"


def test_listar_cuentas_con_paginas_y_sin_otras_apps(
    client: TestClient, csrf_headers: dict[str, str]
) -> None:
    save_key(client, csrf_headers)
    data = client.get("/api/composio/accounts").json()
    by_red = {a["red"]: a for a in data["cuentas"]}
    assert set(by_red) == {"FACEBOOK", "INSTAGRAM"}  # TikTok no se ofrece (asistido, ADR-023)
    assert by_red["FACEBOOK"]["destinos"] == [{"id": PAGE_ID, "nombre": "Perchas Colombia"}]
    assert by_red["INSTAGRAM"]["destinos"][0]["id"] == IG_USER
    assert by_red["FACEBOOK"]["activa"] is True and by_red["FACEBOOK"]["estado"] == "ACTIVE"


def test_elegir_cuentas_y_ver_el_estado_por_red(
    client: TestClient, csrf_headers: dict[str, str]
) -> None:
    save_key(client, csrf_headers)
    response = choose(client, csrf_headers, facebook=FB_CHOICE, instagram=IG_CHOICE)
    assert response.status_code == 200, response.text
    redes = {r["red"]: r for r in response.json()["redes"]}
    assert redes["FACEBOOK"]["estado"] == "ACTIVE" and redes["FACEBOOK"]["cuenta_id"] == FB_ACCOUNT
    assert redes["INSTAGRAM"]["destino_id"] == IG_USER
    assert API_KEY not in response.text
    assert len(runtime_of(client.app).settings.all()) == 2


def test_estado_marca_cuenta_no_activa_y_composio_caido(
    client: TestClient, csrf_headers: dict[str, str], fake: FakeComposio
) -> None:
    save_key(client, csrf_headers)
    choose(client, csrf_headers, facebook=FB_CHOICE, instagram=IG_CHOICE)
    fake.accounts[0]["status"] = "EXPIRED"
    redes = {r["red"]: r for r in client.get("/api/composio/status").json()["redes"]}
    assert redes["FACEBOOK"]["estado"] == "EXPIRED" and redes["INSTAGRAM"]["estado"] == "ACTIVE"
    fake.accounts_status = 503
    data = client.get("/api/composio/status").json()
    assert data["alcanzable"] is False
    assert {r["estado"] for r in data["redes"]} == {"SIN_VERIFICAR"}


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"facebook": {**FB_CHOICE, "connected_account_id": "ca_no_existe"}},
        {"facebook": IG_CHOICE},  # cuenta de otra red
        {"instagram": FB_CHOICE},
        {"facebook": {**FB_CHOICE, "target_id": "abc"}},
        {"facebook": {**FB_CHOICE, "connected_account_id": "../../x"}},
        {"facebook": {**FB_CHOICE, "extra": 1}},
        {"tiktok": FB_CHOICE},
    ],
)
def test_elegir_cuentas_invalidas(
    client: TestClient, csrf_headers: dict[str, str], body: dict[str, Any]
) -> None:
    save_key(client, csrf_headers)
    assert choose(client, csrf_headers, **body).status_code == 422
    assert runtime_of(client.app).settings.all() == {}


def test_no_se_elige_una_cuenta_inactiva(
    client: TestClient, csrf_headers: dict[str, str], fake: FakeComposio
) -> None:
    save_key(client, csrf_headers)
    fake.accounts[0]["status"] = "INITIATED"
    assert choose(client, csrf_headers, facebook=FB_CHOICE).status_code == 422


def test_composio_rechaza_la_clave_mensaje_fijo(
    client: TestClient, csrf_headers: dict[str, str], fake: FakeComposio
) -> None:
    save_key(client, csrf_headers)
    fake.accounts_status = 401
    response = client.get("/api/composio/accounts")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "composio_acceso_rechazado"
    assert API_KEY not in response.text
    fake.accounts_status = 503
    assert client.get("/api/composio/accounts").status_code == 502


def test_desconectar_borra_clave_y_elecciones_y_explica_la_revocacion(
    client: TestClient, csrf_headers: dict[str, str]
) -> None:
    save_key(client, csrf_headers)
    choose(client, csrf_headers, facebook=FB_CHOICE)
    response = client.post("/api/composio/disconnect", headers=csrf_headers)
    assert response.status_code == 200
    data = response.json()
    assert data["desconectada"] is True
    assert "Composio" in data["nota"] and "revocación real" in data["nota"]
    runtime = runtime_of(client.app)
    assert not runtime.configured and runtime.settings.all() == {}
    with runtime.session_factory() as session:
        assert session.scalar(select(SecretRef).where(SecretRef.name == c.SECRET_API_KEY)) is None
    assert client.get("/api/composio/status").json()["configurada"] is False
