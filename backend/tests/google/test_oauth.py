"""OAuth de escritorio (loopback + PKCE S256), state, revocación y tokens (F3-01, 02, 04, 05)."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi import FastAPI, Request
from fastapi.responses import Response
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api import oauth_google
from app.core.clock import FixedClock
from app.core.errors import register_error_handlers
from app.core.session import SessionStore
from app.integrations.google.constants import (
    SCOPE_CALENDAR_APP,
    SCOPE_DRIVE_FILE,
    SCOPE_DRIVE_READONLY,
    SECRET_CLIENT_SECRET,
    SECRET_REFRESH_TOKEN,
)
from app.integrations.google.errors import GoogleReauthRequiredError, OAuthRejectedError
from app.integrations.google.oauth import OAuthStateStore
from app.integrations.google.pkce import code_challenge_s256, new_code_verifier, new_state
from app.integrations.google.runtime import GoogleRuntime
from app.models.audit import AuditEvent
from app.models.config_models import Setting
from tests.google.fake_google import FakeGoogle
from tests.google.fake_google import Rule as _Rule
from tests.google.helpers import CLIENT_ID, CLIENT_SECRET, REFRESH, audit_actions, notifications

BASE = "http://127.0.0.1:8765"
BASE_SCOPES = f"{SCOPE_DRIVE_READONLY} {SCOPE_DRIVE_FILE}"
CALLBACK = "/api/oauth/google/callback"


def mini_app(runtime: GoogleRuntime) -> FastAPI:
    """Solo el router OAuth; la «sesión» llega en una cabecera de prueba (sin middleware)."""
    app = FastAPI()
    register_error_handlers(app)
    app.state.google_runtime = runtime

    @app.middleware("http")
    async def _session(request: Request, call_next: Any) -> Response:
        request.state.session_id = request.headers.get("x-test-session")
        response: Response = await call_next(request)
        return response

    app.include_router(oauth_google.router)
    return app


@pytest.fixture
def oauth(runtime: GoogleRuntime) -> TestClient:
    return TestClient(mini_app(runtime), base_url=BASE, headers={"x-test-session": "sesion-A"})


def save_credentials(client: TestClient) -> None:
    r = client.post(
        "/api/oauth/google/credentials",
        json={"client_id": CLIENT_ID, "client_secret": CLIENT_SECRET},
    )
    assert r.status_code == 200, r.text


def start(client: TestClient, calendar: bool = False) -> dict[str, str]:
    r = client.get("/api/oauth/google/start", params={"calendar": str(calendar).lower()})
    assert r.status_code == 200, r.text
    query = parse_qs(urlsplit(r.json()["url"]).query)
    return {k: v[0] for k, v in query.items()}


def callback(client: TestClient, state: str, code: str = "codigo-valido") -> httpx.Response:
    return client.get(CALLBACK, params={"state": state, "code": code})


def finish_ok(oauth: TestClient, fake: FakeGoogle, calendar: bool = False) -> dict[str, str]:
    fake.scope_to_grant = BASE_SCOPES + (f" {SCOPE_CALENDAR_APP}" if calendar else "")
    save_credentials(oauth)
    q = start(oauth, calendar)
    assert callback(oauth, q["state"]).status_code == 200
    return q


# ------------------------------------------------------------------------------------- PKCE
def test_F3_01_pkce_vector_rfc7636() -> None:
    verifier = "dBjftJeZ4CVP-mB92K27u" + "hbUJU1p1r_wW1gFWFOEjXk"
    assert code_challenge_s256(verifier) == "E9Melhoa2OwvFrEMTJgu" + "CHaoeK1t8URWbuGJSstw-cM"


def test_F3_01_verificador_y_state_son_aleatorios_y_largos() -> None:
    verifiers = {new_code_verifier() for _ in range(50)}
    states = {new_state() for _ in range(50)}
    assert len(verifiers) == len(states) == 50
    assert all(43 <= len(v) <= 128 for v in verifiers)
    assert all(len(s) >= 43 for s in states)


def test_F3_01_start_construye_url_con_pkce_s256_loopback_y_scopes_minimos(
    oauth: TestClient,
) -> None:
    save_credentials(oauth)
    q = start(oauth)
    assert q["code_challenge_method"] == "S256"
    assert len(q["code_challenge"]) == 43
    assert q["redirect_uri"] == f"{BASE}{CALLBACK}"
    assert q["response_type"] == "code"
    assert q["access_type"] == "offline"
    assert q["prompt"] == "consent"  # primera vez: sin refresh token
    assert q["client_id"] == CLIENT_ID
    assert set(q["scope"].split()) == {SCOPE_DRIVE_READONLY, SCOPE_DRIVE_FILE}
    assert len(q["state"]) >= 43
    assert "code_verifier" not in q  # el verificador nunca sale del proceso


def test_F3_02_calendar_es_opcional_y_solo_calendar_app_created(oauth: TestClient) -> None:
    save_credentials(oauth)
    scopes = set(start(oauth, calendar=True)["scope"].split())
    assert scopes == {SCOPE_DRIVE_READONLY, SCOPE_DRIVE_FILE, SCOPE_CALENDAR_APP}
    assert SCOPE_CALENDAR_APP.endswith("calendar.app.created")
    for scope in scopes:  # nunca los scopes amplios
        assert not scope.endswith(("/auth/drive", "/auth/calendar"))


def test_F3_05_prompt_consent_solo_sin_refresh_token(
    oauth: TestClient, runtime: GoogleRuntime
) -> None:
    save_credentials(oauth)
    runtime.secrets.set(SECRET_REFRESH_TOKEN, REFRESH)
    assert "prompt" not in start(oauth)


def test_F3_01_start_sin_credenciales_pide_configurarlas(oauth: TestClient) -> None:
    r = oauth.get("/api/oauth/google/start")
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "google_sin_configurar"


def test_F3_01_start_exige_sesion_del_panel(runtime: GoogleRuntime) -> None:
    client = TestClient(mini_app(runtime), base_url=BASE)  # sin cabecera de sesión
    save_credentials(client)
    assert client.get("/api/oauth/google/start").status_code == 400


# ----------------------------------------------------------------------------------- flujo
def test_F3_01_flujo_completo_canjea_con_verificador_y_guarda_refresh_en_secretstore(
    oauth: TestClient, fake: FakeGoogle, runtime: GoogleRuntime
) -> None:
    q = finish_ok(oauth, fake)
    sent = fake.token_posts[-1]
    assert sent["grant_type"] == "authorization_code"
    assert sent["redirect_uri"] == f"{BASE}{CALLBACK}"
    assert code_challenge_s256(sent["code_verifier"]) == q["code_challenge"]  # PKCE verificable
    assert runtime.secrets.get(SECRET_REFRESH_TOKEN) == fake.refresh_token_issued
    status = oauth.get("/api/oauth/google/status").json()
    assert status["estado"] == "conectada" and status["conectada"] is True
    assert status["permisos"] == {
        "drive_lectura": True,
        "drive_archivos": True,
        "calendario": False,
    }
    with runtime.session_factory() as s:
        assert "google.connected" in audit_actions(s)


def test_F3_01_callback_no_expone_el_codigo_ni_tokens_y_es_no_store(
    oauth: TestClient, fake: FakeGoogle
) -> None:
    fake.scope_to_grant = BASE_SCOPES
    save_credentials(oauth)
    r = callback(oauth, start(oauth)["state"])
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["referrer-policy"] == "no-referrer"
    assert "codigo-valido" not in r.text
    assert fake.refresh_token_issued is not None and fake.refresh_token_issued not in r.text


def test_F3_02_scopes_de_mas_se_revocan_y_se_rechaza(
    oauth: TestClient, fake: FakeGoogle, runtime: GoogleRuntime
) -> None:
    fake.scope_to_grant = BASE_SCOPES + " https://www.googleapis.com/auth/drive"
    save_credentials(oauth)
    assert callback(oauth, start(oauth)["state"]).status_code == 400
    assert fake.calls("/revoke", "POST")  # se revoca lo concedido
    assert runtime.secrets.get(SECRET_REFRESH_TOKEN) is None
    assert oauth.get("/api/oauth/google/status").json()["conectada"] is False


def test_F3_02_permisos_parciales_se_informan(oauth: TestClient, fake: FakeGoogle) -> None:
    fake.scope_to_grant = SCOPE_DRIVE_READONLY  # el dueño desmarcó drive.file y calendar
    save_credentials(oauth)
    assert callback(oauth, start(oauth, calendar=True)["state"]).status_code == 200
    status = oauth.get("/api/oauth/google/status").json()
    assert status["estado"] == "parcial"
    assert set(status["funciones_no_disponibles"]) == {"carpetas_de_campana", "calendario"}


# ----------------------------------------------------------------------------------- state
def test_F3_01_state_de_un_solo_uso(oauth: TestClient, fake: FakeGoogle) -> None:
    q = finish_ok(oauth, fake)
    posts = len(fake.token_posts)
    assert callback(oauth, q["state"]).status_code == 400
    assert len(fake.token_posts) == posts  # no hubo segundo canje


def test_F3_01_state_desconocido_no_llega_a_google(oauth: TestClient, fake: FakeGoogle) -> None:
    save_credentials(oauth)
    assert callback(oauth, "inventado" * 8).status_code == 400
    assert fake.token_posts == []


def test_F3_01_state_ligado_a_la_sesion_otra_sesion_se_rechaza(
    runtime: GoogleRuntime, fake: FakeGoogle
) -> None:
    app = mini_app(runtime)
    a = TestClient(app, base_url=BASE, headers={"x-test-session": "sesion-A"})
    b = TestClient(app, base_url=BASE, headers={"x-test-session": "sesion-B"})
    save_credentials(a)
    q = start(a)
    assert callback(b, q["state"]).status_code == 400
    assert fake.token_posts == []
    assert callback(a, q["state"]).status_code == 400  # quedó quemado también para la legítima


def test_F3_01_state_caduca_a_los_10_minutos(
    oauth: TestClient, fake: FakeGoogle, clock: FixedClock
) -> None:
    save_credentials(oauth)
    q = start(oauth)
    clock.advance(timedelta(minutes=10, seconds=1))
    assert callback(oauth, q["state"]).status_code == 400
    assert fake.token_posts == []


def test_F3_01_state_store_unidad(clock: FixedClock) -> None:
    store = OAuthStateStore(clock)
    state, _ = store.create("s1", (SCOPE_DRIVE_READONLY,))
    assert store.consume(state, "s1").session_ref == "s1"
    with pytest.raises(OAuthRejectedError):
        store.consume(state, "s1")  # reuso
    state2, _ = store.create("s1", (SCOPE_DRIVE_READONLY,))
    with pytest.raises(OAuthRejectedError):
        store.consume(state2, None)  # sin sesión
    state3, _ = store.create("s1", (SCOPE_DRIVE_READONLY,))
    clock.advance(timedelta(minutes=11))
    with pytest.raises(OAuthRejectedError):
        store.consume(state3, "s1")  # caducado
    assert store.pending() == 0


def test_F3_01_error_de_google_en_callback_quema_el_state(
    oauth: TestClient, fake: FakeGoogle
) -> None:
    save_credentials(oauth)
    q = start(oauth)
    r = oauth.get(CALLBACK, params={"state": q["state"], "error": "access_denied"})
    assert r.status_code == 400
    assert callback(oauth, q["state"]).status_code == 400
    assert fake.token_posts == []


def test_F3_01_callback_sin_cookie_aparca_el_codigo_y_se_completa_con_sesion(
    runtime: GoogleRuntime, fake: FakeGoogle
) -> None:
    """Sin cookie (Strict) el código se aparca y /complete lo canjea con la sesión."""
    fake.scope_to_grant = BASE_SCOPES
    app = mini_app(runtime)
    with_session = TestClient(app, base_url=BASE, headers={"x-test-session": "sesion-A"})
    no_cookie = TestClient(app, base_url=BASE)
    save_credentials(with_session)
    q = start(with_session)
    r = callback(no_cookie, q["state"])
    assert r.status_code == 200 and "refresh" in r.text.lower()
    assert fake.token_posts == []  # todavía no se canjeó
    done = with_session.get("/api/oauth/google/complete", params={"state": q["state"]})
    assert done.status_code == 200
    assert fake.token_posts[-1]["code"] == "codigo-valido"


def test_F3_01_complete_con_otra_sesion_se_rechaza(
    runtime: GoogleRuntime, fake: FakeGoogle
) -> None:
    app = mini_app(runtime)
    a = TestClient(app, base_url=BASE, headers={"x-test-session": "sesion-A"})
    b = TestClient(app, base_url=BASE, headers={"x-test-session": "sesion-B"})
    save_credentials(a)
    q = start(a)
    assert callback(TestClient(app, base_url=BASE), q["state"]).status_code == 200
    assert b.get("/api/oauth/google/complete", params={"state": q["state"]}).status_code == 400
    assert fake.token_posts == []


# ------------------------------------------------------------------------- credenciales y tokens
def test_F3_01_credenciales_solo_en_secretstore_y_nunca_se_devuelven(
    oauth: TestClient, runtime: GoogleRuntime
) -> None:
    r = oauth.post(
        "/api/oauth/google/credentials",
        json={"client_id": CLIENT_ID, "client_secret": CLIENT_SECRET},
    )
    assert r.json() == {"configurada": True}
    assert CLIENT_SECRET not in r.text
    assert runtime.secrets.get(SECRET_CLIENT_SECRET) == CLIENT_SECRET
    status = oauth.get("/api/oauth/google/status")
    assert CLIENT_SECRET not in status.text and CLIENT_ID not in status.text
    with runtime.session_factory() as s:
        assert "google.credentials_saved" in audit_actions(s)
        blob = " ".join(str(e.payload) for e in s.scalars(select(AuditEvent)))
        blob += " ".join(str(x.value) for x in s.scalars(select(Setting)))
        assert CLIENT_SECRET not in blob and REFRESH not in blob


def test_F3_01_credenciales_invalidas_se_rechazan(oauth: TestClient) -> None:
    r = oauth.post(
        "/api/oauth/google/credentials",
        json={"client_id": "no-es-un-id-valido", "client_secret": "corto12345"},
    )
    assert r.status_code == 422


def test_F3_01_tokens_nunca_en_logs(
    oauth: TestClient, fake: FakeGoogle, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    finish_ok(oauth, fake)
    oauth.get("/api/oauth/google/status")
    assert fake.refresh_token_issued is not None
    # El log de httpx2 es del cliente de PRUEBA (la URL que él mismo llama), no de la app.
    app_logs = " ".join(r.getMessage() for r in caplog.records if not r.name.startswith("httpx"))
    for secret in (fake.refresh_token_issued, "AT-secreto-", CLIENT_SECRET, "codigo-valido"):
        assert secret not in app_logs


# ----------------------------------------------------------------------- invalid_grant y revocar
def test_F3_04_invalid_grant_pide_reconectar_y_notifica_una_sola_vez(
    oauth: TestClient, fake: FakeGoogle, runtime: GoogleRuntime
) -> None:
    finish_ok(oauth, fake)
    fake.invalid_grant = True
    runtime.auth.clear_cache()

    async def attempt() -> None:
        async with runtime.open_http() as http:
            await runtime.auth.access_token(http)

    with pytest.raises(GoogleReauthRequiredError):
        asyncio.run(attempt())
    assert runtime.secrets.get(SECRET_REFRESH_TOKEN) is None  # el token inservible se borra
    with pytest.raises(GoogleReauthRequiredError):
        asyncio.run(attempt())  # sin reconectar, no se vuelve a llamar a Google
    runtime.auth.mark_reauth()  # un segundo aviso no duplica la notificación
    status = oauth.get("/api/oauth/google/status").json()
    assert status["estado"] == "requiere_reconexion"
    assert "Vuelva a conectar Google Drive" in status["mensaje"]
    assert runtime.secrets.get(SECRET_REFRESH_TOKEN) is None
    with runtime.session_factory() as s:
        titles = [n.title for n in notifications(s)]
        assert titles.count("Vuelva a conectar Google Drive") == 1
        assert "google.reauth_required" in audit_actions(s)


def test_F3_04_desconectar_revoca_en_google_y_borra_local(
    oauth: TestClient, fake: FakeGoogle, runtime: GoogleRuntime
) -> None:
    finish_ok(oauth, fake)
    r = oauth.post("/api/oauth/google/disconnect")
    assert r.json() == {"desconectada": True, "revocada_en_google": True, "aviso": None}
    revoke = fake.calls("/revoke", "POST")[-1]
    assert fake.refresh_token_issued is not None
    assert fake.refresh_token_issued in revoke.content.decode()  # se revoca el refresh token
    assert runtime.secrets.get(SECRET_REFRESH_TOKEN) is None
    assert runtime.secrets.get(SECRET_CLIENT_SECRET) == CLIENT_SECRET  # credenciales se conservan
    assert oauth.get("/api/oauth/google/status").json()["estado"] == "sin_conectar"


def test_F3_04_si_la_revocacion_falla_igual_se_borra_en_local_y_se_avisa(
    oauth: TestClient, fake: FakeGoogle, runtime: GoogleRuntime
) -> None:
    finish_ok(oauth, fake)
    fake.revoke_status = 500
    body = oauth.post("/api/oauth/google/disconnect", json={"borrar_credenciales": True}).json()
    assert body["desconectada"] is True and body["revocada_en_google"] is False
    assert "permissions" in body["aviso"]
    assert runtime.secrets.get(SECRET_REFRESH_TOKEN) is None
    assert runtime.secrets.get(SECRET_CLIENT_SECRET) is None
    assert oauth.get("/api/oauth/google/status").json()["estado"] == "sin_configurar"


def test_F3_01_refresh_rotado_se_guarda_en_el_secretstore(
    oauth: TestClient, fake: FakeGoogle, runtime: GoogleRuntime
) -> None:
    finish_ok(oauth, fake)
    runtime.auth.clear_cache()
    original = fake.handle

    def rotate(request: httpx.Request) -> httpx.Response:
        response = original(request)
        if request.url.path == "/token" and b"grant_type=refresh_token" in request.content:
            data = json.loads(response.content)
            data["refresh_token"] = "RT-rotado-0002"
            return httpx.Response(200, json=data)
        return response

    fake.handle = rotate  # type: ignore[method-assign]

    async def go() -> None:
        async with runtime.open_http() as http:
            await runtime.auth.access_token(http)

    asyncio.run(go())
    assert runtime.secrets.get(SECRET_REFRESH_TOKEN) == "RT-rotado-0002"


def test_F3_01_session_public_id_es_derivado() -> None:
    assert SessionStore.public_id("abc") != "abc"


# ----------------------------------------------------------------- H3-01: cambio de cuenta
def _otro(n: str) -> str:
    return f"RT-rotado-{n}"


def _seed_inventory(runtime: GoogleRuntime) -> None:
    with runtime.session_factory() as s:
        s.add(Setting(key="google.drive.root", value={"id": "ROOT00001"}))
        s.add(Setting(key="google.master_doc", value={"doc_id": "DOC000001"}))
        s.add(Setting(key="google.drive.sync", value={"start_page_token": "tok-9"}))
        s.commit()


def _inventory_keys(runtime: GoogleRuntime) -> set[str]:
    with runtime.session_factory() as s:
        keys = set(s.scalars(select(Setting.key)))
    return keys & {"google.drive.root", "google.master_doc", "google.drive.sync"}


def _reconnect(oauth: TestClient) -> httpx.Response:
    return callback(oauth, start(oauth)["state"])


def test_H3_01_otra_cuenta_sin_refresh_token_no_queda_conectada(
    oauth: TestClient,
    fake: FakeGoogle,
    runtime: GoogleRuntime,
    caplog: pytest.LogCaptureFixture,
) -> None:
    finish_ok(oauth, fake)
    _seed_inventory(runtime)
    old_refresh = runtime.secrets.get(SECRET_REFRESH_TOKEN)
    fake.account_permission_id = "perm-cuenta-B"
    fake.refresh_token_issued = None  # Google no reentrega refresh token sin prompt=consent
    with caplog.at_level(logging.DEBUG):
        r = _reconnect(oauth)
    assert r.status_code == 400
    assert "Desconecte primero y vuelva a conectar con la cuenta correcta" in r.text
    status = oauth.get("/api/oauth/google/status").json()
    assert status["estado"] == "requiere_reconexion" and status["conectada"] is False
    assert "Desconecte primero" in status["mensaje"]
    assert runtime.secrets.get(SECRET_REFRESH_TOKEN) == old_refresh  # se conserva el anterior
    assert _inventory_keys(runtime) == {
        "google.drive.root",
        "google.master_doc",
        "google.drive.sync",
    }
    access_revoked = fake.calls("/revoke", "POST")[-1].content.decode()
    assert "AT-secreto" in access_revoked  # se revocó el access token de la cuenta ajena
    assert fake.account_email not in caplog.text and fake.account_email not in r.text
    with runtime.session_factory() as s:
        assert "google.account_mismatch" in audit_actions(s)
        events = json.dumps([e.payload for e in s.scalars(select(AuditEvent))], default=str)
        assert fake.account_email not in events and "perm-cuenta-B" not in events


def test_H3_01_otra_cuenta_con_refresh_token_reemplaza_y_reinicia_el_inventario(
    oauth: TestClient, fake: FakeGoogle, runtime: GoogleRuntime
) -> None:
    finish_ok(oauth, fake)
    _seed_inventory(runtime)
    old_refresh = runtime.secrets.get(SECRET_REFRESH_TOKEN)
    assert old_refresh
    fake.account_permission_id = "perm-cuenta-B"
    fake.refresh_token_issued = _otro("0002")
    assert _reconnect(oauth).status_code == 200
    assert runtime.secrets.get(SECRET_REFRESH_TOKEN) == _otro("0002")
    assert old_refresh in fake.calls("/revoke", "POST")[-1].content.decode()
    assert _inventory_keys(runtime) == set()  # el dueño debe volver a elegir carpeta y documento
    assert oauth.get("/api/oauth/google/status").json()["estado"] == "conectada"
    with runtime.session_factory() as s:
        row = s.get(Setting, "google.connection")
        assert row is not None and row.value["cuenta_id"] == "perm-cuenta-B"


def test_H3_01_misma_cuenta_conserva_el_inventario(
    oauth: TestClient, fake: FakeGoogle, runtime: GoogleRuntime
) -> None:
    finish_ok(oauth, fake)
    _seed_inventory(runtime)
    fake.refresh_token_issued = None
    assert _reconnect(oauth).status_code == 200
    assert len(_inventory_keys(runtime)) == 3
    assert oauth.get("/api/oauth/google/status").json()["estado"] == "conectada"


def test_H3_01_desconectar_y_conectar_otra_cuenta_reinicia_el_inventario(
    oauth: TestClient, fake: FakeGoogle, runtime: GoogleRuntime
) -> None:
    finish_ok(oauth, fake)
    _seed_inventory(runtime)
    oauth.post("/api/oauth/google/disconnect")
    fake.account_permission_id = "perm-cuenta-B"
    assert _reconnect(oauth).status_code == 200
    assert _inventory_keys(runtime) == set()


def test_H3_01_identidad_no_verificable_no_pisa_la_conexion(
    oauth: TestClient, fake: FakeGoogle, runtime: GoogleRuntime
) -> None:
    finish_ok(oauth, fake)
    old_refresh = runtime.secrets.get(SECRET_REFRESH_TOKEN)
    fake.refresh_token_issued = _otro("0003")
    fake.rules.append(
        _Rule(
            match=lambda r: r.url.path.endswith("/about"),
            make=lambda r: httpx.Response(500, json={}),
        )
    )
    assert _reconnect(oauth).status_code == 400
    assert runtime.secrets.get(SECRET_REFRESH_TOKEN) == old_refresh
    assert _otro("0003") in fake.calls("/revoke", "POST")[-1].content.decode()
