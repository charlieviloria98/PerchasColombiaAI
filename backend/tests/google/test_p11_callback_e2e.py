"""P-11: callback de Google con el ``SecurityMiddleware`` real (condición 8 de la auditoría)."""

from __future__ import annotations

import logging
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.integrations.google.runtime import GoogleRuntime
from tests.google.fake_google import FakeGoogle
from tests.google.helpers import CLIENT_ID, CLIENT_SECRET
from tests.google.test_oauth import BASE_SCOPES

BASE = "http://127.0.0.1:8765"
CALLBACK = "/api/oauth/google/callback"
COMPLETE = "/api/oauth/google/complete"
CODE = "codigo-valido"


def _start(client: TestClient, csrf: dict[str, str]) -> str:
    saved = client.post(
        "/api/oauth/google/credentials",
        json={"client_id": CLIENT_ID, "client_secret": CLIENT_SECRET},
        headers=csrf,
    )
    assert saved.status_code == 200, saved.text
    r = client.get("/api/oauth/google/start")
    assert r.status_code == 200, r.text
    return parse_qs(urlsplit(r.json()["url"]).query)["state"][0]


@pytest.fixture
def stranger(app: FastAPI) -> TestClient:
    """Navegador sin cookie: lo que llega desde Google (SameSite=Strict no viaja)."""
    return TestClient(app, base_url=BASE)


def test_F3_01_e2e_callback_sin_cookie_aparca_sin_set_cookie(
    client: TestClient,
    csrf_headers: dict[str, str],
    stranger: TestClient,
    fake: FakeGoogle,
    grt: GoogleRuntime,
) -> None:
    fake.scope_to_grant = BASE_SCOPES
    state = _start(client, csrf_headers)
    r = stranger.get(CALLBACK, params={"state": state, "code": CODE})
    assert r.status_code == 200
    assert "set-cookie" not in r.headers
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["referrer-policy"] == "no-referrer"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert CODE not in r.text and CODE not in r.headers.get("location", "")
    assert fake.token_posts == []  # aparcado, sin canje ni red
    # /complete con la sesión canjea.
    done = client.get(COMPLETE, params={"state": state}, headers={"Sec-Fetch-Site": "same-origin"})
    assert done.status_code == 200, done.text
    assert fake.token_posts[-1]["code"] == CODE


def test_F3_01_e2e_otros_metodos_y_rutas_sin_cookie_dan_401(stranger: TestClient) -> None:
    params = {"state": "x" * 20, "code": CODE}
    assert stranger.head(CALLBACK, params=params).status_code == 401
    assert stranger.post(CALLBACK, params=params).status_code == 401
    assert stranger.get(CALLBACK + "/", params=params).status_code == 401
    assert stranger.get(CALLBACK.upper(), params=params).status_code == 401
    assert stranger.get(CALLBACK + "x", params=params).status_code == 401
    assert stranger.options(CALLBACK, params=params).status_code == 405


def test_F3_01_e2e_complete_sin_cookie_da_401(stranger: TestClient) -> None:
    assert stranger.get(COMPLETE, params={"state": "x" * 20}).status_code == 401


def test_F3_01_e2e_complete_con_otra_sesion_da_400_y_quema_el_state(
    app: FastAPI,
    client: TestClient,
    csrf_headers: dict[str, str],
    stranger: TestClient,
    bootstrap_tokens: list[str],
    fake: FakeGoogle,
) -> None:
    fake.scope_to_grant = BASE_SCOPES
    state = _start(client, csrf_headers)
    assert stranger.get(CALLBACK, params={"state": state, "code": CODE}).status_code == 200
    # Otra sesión válida: se emite un segundo token de arranque.
    other = TestClient(app, base_url=BASE)
    token = app.state.bootstrap.issue()
    assert other.get("/bootstrap", params={"t": token}, follow_redirects=False).status_code == 303
    r = other.get(COMPLETE, params={"state": state}, headers={"Sec-Fetch-Site": "same-origin"})
    assert r.status_code == 400
    again = client.get(COMPLETE, params={"state": state}, headers={"Sec-Fetch-Site": "same-origin"})
    assert again.status_code == 400  # quemado también para la legítima
    assert fake.token_posts == []


@pytest.mark.parametrize("site", ["same-site", "cross-site"])
def test_F3_01_e2e_complete_con_sec_fetch_site_ajeno_da_403(
    client: TestClient,
    csrf_headers: dict[str, str],
    stranger: TestClient,
    fake: FakeGoogle,
    site: str,
) -> None:
    fake.scope_to_grant = BASE_SCOPES
    state = _start(client, csrf_headers)
    assert stranger.get(CALLBACK, params={"state": state, "code": CODE}).status_code == 200
    r = client.get(COMPLETE, params={"state": state}, headers={"Sec-Fetch-Site": site})
    assert r.status_code == 403
    assert fake.token_posts == []
    # El state sigue vivo: la petición ajena no lo consumió.
    ok = client.get(COMPLETE, params={"state": state}, headers={"Sec-Fetch-Site": "none"})
    assert ok.status_code == 200


def test_F3_01_e2e_segundo_callback_con_el_mismo_state_quema_el_state(
    client: TestClient,
    csrf_headers: dict[str, str],
    stranger: TestClient,
    fake: FakeGoogle,
) -> None:
    fake.scope_to_grant = BASE_SCOPES
    state = _start(client, csrf_headers)
    assert stranger.get(CALLBACK, params={"state": state, "code": CODE}).status_code == 200
    assert stranger.get(CALLBACK, params={"state": state, "code": "otro"}).status_code == 400
    done = client.get(COMPLETE, params={"state": state}, headers={"Sec-Fetch-Site": "same-origin"})
    assert done.status_code == 400
    assert fake.token_posts == []


def test_F3_01_e2e_host_ajeno_sigue_rechazado_en_el_callback(stranger: TestClient) -> None:
    r = stranger.get(
        CALLBACK, params={"state": "x" * 20, "code": CODE}, headers={"Host": "evil.com"}
    )
    assert r.status_code == 421


def test_F3_01_e2e_el_log_de_acceso_no_contiene_code_ni_state(
    client: TestClient,
    csrf_headers: dict[str, str],
    stranger: TestClient,
    fake: FakeGoogle,
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake.scope_to_grant = BASE_SCOPES
    state = _start(client, csrf_headers)
    with caplog.at_level(logging.DEBUG):
        stranger.get(CALLBACK, params={"state": state, "code": CODE})
        client.get(COMPLETE, params={"state": state}, headers={"Sec-Fetch-Site": "same-origin"})
    text = "\n".join(record.getMessage() + " " + str(record.__dict__) for record in caplog.records)
    assert "acceso" in text  # el log de acceso existe
    assert CODE not in text and state not in text
