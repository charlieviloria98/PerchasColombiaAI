"""Clave de Claude por el panel: solo en el SecretStore, con código F7-04 para cambiarla."""

from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.ai.claude_provider import API_KEY_SECRET
from app.api.ai_credentials import CODE_ACTION
from app.core.clock import FixedClock
from app.models.audit import AuditEvent

KEY = "sk-ant-api03-" + "A1b2C3d4E5f6G7h8I9j0" * 2
Sink = list[tuple[str, str]]


def _code(client: TestClient, csrf: dict[str, str], codes: Sink, clock: FixedClock) -> str:
    clock.advance(timedelta(seconds=30))
    r = client.post("/api/confirmation/request", json={"accion": CODE_ACTION}, headers=csrf)
    assert r.status_code == 200, r.text
    return codes[-1][1]


def test_estado_inicial_sin_clave(client: TestClient) -> None:
    r = client.get("/api/ai/credentials")
    assert r.status_code == 200 and r.json() == {"configurada": False, "requiere_reinicio": False}


def test_guardar_exige_codigo_y_nunca_devuelve_ni_audita_la_clave(
    app: FastAPI,
    client: TestClient,
    csrf_headers: dict[str, str],
    codes: Sink,
    clock: FixedClock,
    caplog: pytest.LogCaptureFixture,
) -> None:
    r = client.post("/api/ai/credentials", json={"api_key": KEY}, headers=csrf_headers)
    assert r.status_code == 428 and KEY not in r.text
    assert app.state.secret_store.get(API_KEY_SECRET) is None
    code = _code(client, csrf_headers, codes, clock)
    r = client.post(
        "/api/ai/credentials", json={"api_key": f"  {KEY} ", "codigo": code}, headers=csrf_headers
    )
    assert r.status_code == 200 and r.json()["configurada"] is True and KEY not in r.text
    assert app.state.secret_store.get(API_KEY_SECRET) == KEY
    assert client.get("/api/ai/credentials").json()["configurada"] is True
    with app.state.session_factory() as s:
        events = list(s.scalars(select(AuditEvent).where(AuditEvent.entity_id == API_KEY_SECRET)))
    assert [e.action for e in events] == ["ai.credentials.set"]
    assert KEY not in str([e.payload for e in events]) and KEY not in caplog.text
    # El motor de IA lee la clave en cada llamada: no hace falta reiniciar.
    assert app.state.text_provider._secrets.get(API_KEY_SECRET) == KEY


@pytest.mark.parametrize(
    "bad", ["", "abc", "sk-ant-corta", "sk-xyz-" + "a" * 40, "sk-ant- " + "a" * 40]
)
def test_formato_invalido_se_rechaza_sin_gastar_el_codigo(
    app: FastAPI, client: TestClient, csrf_headers: dict[str, str], bad: str
) -> None:
    r = client.post("/api/ai/credentials", json={"api_key": bad}, headers=csrf_headers)
    assert (r.status_code == 422 and bad not in r.text) or bad == ""
    assert app.state.secret_store.get(API_KEY_SECRET) is None


def test_borrar_sin_codigo_428_y_con_codigo_ok(
    app: FastAPI,
    client: TestClient,
    csrf_headers: dict[str, str],
    codes: Sink,
    clock: FixedClock,
) -> None:
    app.state.secret_store.set(API_KEY_SECRET, KEY)
    assert client.delete("/api/ai/credentials", headers=csrf_headers).status_code == 428
    assert app.state.secret_store.get(API_KEY_SECRET) == KEY
    code = _code(client, csrf_headers, codes, clock)
    r = client.request("DELETE", "/api/ai/credentials", json={"codigo": code}, headers=csrf_headers)
    assert r.status_code == 200 and r.json()["configurada"] is False
    assert app.state.secret_store.get(API_KEY_SECRET) is None


def test_sin_sesion_401(anon_client: TestClient) -> None:
    assert anon_client.get("/api/ai/credentials").status_code == 401


def test_exige_origen_y_csrf(client: TestClient) -> None:
    body = {"api_key": KEY}
    r = client.post("/api/ai/credentials", json=body, headers={"Origin": "http://x.test"})
    assert r.status_code == 403
    assert client.post("/api/ai/credentials", json=body).status_code == 403
