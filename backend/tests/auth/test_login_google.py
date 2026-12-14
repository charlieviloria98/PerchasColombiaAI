"""Login multicliente (Etapa 1): inicio de sesión con Google, roles y cliente activo."""

from __future__ import annotations

import base64
import json
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth.google_login import FLOW_COOKIE_NAME
from app.core.config import Settings
from app.core.http import SafeHttpClient
from app.core.secrets import InMemorySecretStore
from app.core.session import SESSION_COOKIE_NAME
from app.integrations.google.constants import (
    GOOGLE_API_HOSTS,
    SECRET_CLIENT_ID,
    SECRET_CLIENT_SECRET,
)
from app.main import create_app
from app.tools import usuarios as usuarios_tool

BASE = "http://127.0.0.1:8765"
CLIENT_ID = "123-abc.apps.googleusercontent.com"
ADMIN = "dueno@gmail.com"
PERCHAS_USER = "perchas@gmail.com"


def _b64(data: dict[str, object]) -> str:
    raw = json.dumps(data).encode("utf-8")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def make_id_token(claims: dict[str, object]) -> str:
    return f"{_b64({'alg': 'RS256', 'kid': 'k1'})}.{_b64(claims)}.firma"


@dataclass
class FakeGoogle:
    """Endpoint de tokens de Google simulado: ``code`` -> afirmaciones del ``id_token``."""

    pending: dict[str, dict[str, object]] = field(default_factory=dict)
    status: int = 200

    def handler(self, request: httpx.Request) -> httpx.Response:
        assert request.url.host == "oauth2.googleapis.com"
        form = parse_qs(request.content.decode("ascii"))
        assert form["grant_type"] == ["authorization_code"]
        assert form["code_verifier"][0]
        assert form["redirect_uri"] == [f"{BASE}/api/auth/google/callback"]
        claims = self.pending.pop(form["code"][0], None)
        if claims is None or self.status != 200:
            return httpx.Response(400, json={"error": "invalid_grant"})
        return httpx.Response(
            200,
            json={
                "access_token": "FAKE-acceso-de-prueba",
                "id_token": make_id_token(claims),
                "expires_in": 3599,
                "token_type": "Bearer",
            },
        )

    def http(self) -> SafeHttpClient:
        return SafeHttpClient(
            GOOGLE_API_HOSTS,
            resolver=lambda host, port: ["142.250.1.1"],
            transport=httpx.MockTransport(self.handler),
        )


@pytest.fixture
def google() -> FakeGoogle:
    return FakeGoogle()


@pytest.fixture
def store() -> InMemorySecretStore:
    secrets = InMemorySecretStore()
    secrets.set(SECRET_CLIENT_ID, CLIENT_ID)
    secrets.set(SECRET_CLIENT_SECRET, "secreto-de-prueba")
    return secrets


@pytest.fixture
def login_app(settings: Settings, store: InMemorySecretStore, google: FakeGoogle) -> FastAPI:
    app = create_app(settings, bootstrap_sink=lambda _t: None, secret_store=store)
    app.state.login_http_factory = google.http
    return app


@pytest.fixture
def web(login_app: FastAPI) -> Iterator[TestClient]:
    with TestClient(login_app, base_url=BASE) as client:
        yield client


def seed(app: FastAPI) -> None:
    accounts = app.state.accounts
    accounts.add_user(ADMIN, rol="admin", cliente_id=None, nombre="Dueño", actor="prueba")
    accounts.add_user(PERCHAS_USER, rol="cliente", cliente_id=1, nombre=None, actor="prueba")


def claims_for(email: str, flow_nonce: str, **extra: object) -> dict[str, object]:
    now = int(time.time())
    data: dict[str, object] = {
        "iss": "https://accounts.google.com",
        "aud": CLIENT_ID,
        "azp": CLIENT_ID,
        "sub": f"sub-{email}",
        "email": email,
        "email_verified": True,
        "name": "Persona de Prueba",
        "iat": now,
        "exp": now + 3600,
        "nonce": flow_nonce,
    }
    data.update(extra)
    return data


def start(web: TestClient) -> tuple[str, str]:
    """Inicia el flujo y devuelve (state, nonce) de la URL de Google."""
    response = web.get("/api/auth/google/start", follow_redirects=False)
    assert response.status_code == 303
    url = urlparse(response.headers["location"])
    assert url.netloc == "accounts.google.com"
    query = parse_qs(url.query)
    assert query["scope"] == ["openid email profile"]
    assert query["code_challenge_method"] == ["S256"]
    assert query["prompt"] == ["select_account"]
    assert FLOW_COOKIE_NAME in web.cookies
    return query["state"][0], query["nonce"][0]


def test_otra_pagina_web_no_puede_iniciar_el_flujo(web: TestClient) -> None:
    response = web.get(
        "/api/auth/google/start",
        headers={"Sec-Fetch-Site": "cross-site"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"].endswith("/login?error=enlace_invalido")
    assert FLOW_COOKIE_NAME not in web.cookies


def login(web: TestClient, google: FakeGoogle, email: str, **extra: object) -> Any:
    state, nonce = start(web)
    google.pending["codigo-1"] = claims_for(email, nonce, **extra)
    return web.get(
        "/api/auth/google/callback",
        params={"state": state, "code": "codigo-1"},
        follow_redirects=False,
    )


def csrf(web: TestClient) -> dict[str, str]:
    token = web.get("/api/csrf").json()["csrf_token"]
    return {"Origin": BASE, "X-CSRF-Token": token, "Content-Type": "application/json"}


# ---------------------------------------------------------------------------- pantalla
def test_pantalla_de_login_sin_sesion_y_sin_reflejar_la_url(web: TestClient) -> None:
    page = web.get("/login")
    assert page.status_code == 200
    assert "Continuar con Google" in page.text
    assert page.headers["cache-control"] == "no-store"
    assert "script-src 'self'" in page.headers["content-security-policy"]
    assert "<script" not in page.text
    raro = web.get("/login", params={"error": "<b>hola</b>"})
    assert "<b>hola</b>" not in raro.text and "&lt;b&gt;" not in raro.text
    conocido = web.get("/login", params={"error": "no_autorizado"})
    assert "no tiene acceso" in conocido.text
    assert web.get("/auth/login.css").headers["content-type"].startswith("text/css")


def test_navegacion_sin_sesion_va_al_login_y_la_api_responde_401(web: TestClient) -> None:
    html = web.get("/", headers={"Accept": "text/html"}, follow_redirects=False)
    assert html.status_code == 303 and html.headers["location"] == "/login"
    assert web.get("/").status_code == 401  # sin Accept HTML: igual que antes
    assert web.get("/api/settings").status_code == 401
    assert web.get("/api/auth/me").status_code == 401


def test_sin_credenciales_de_google_avisa_y_no_redirige_a_google(
    settings: Settings,
) -> None:
    app = create_app(settings, bootstrap_sink=lambda _t: None, secret_store=InMemorySecretStore())
    with TestClient(app, base_url=BASE) as client:
        response = client.get("/api/auth/google/start", follow_redirects=False)
    assert response.headers["location"] == "/login?error=no_configurado"


# ---------------------------------------------------------------------------- flujo
def test_admin_entra_con_google_y_ve_a_perchas(
    web: TestClient, login_app: FastAPI, google: FakeGoogle
) -> None:
    seed(login_app)
    response = login(web, google, ADMIN)
    assert response.status_code == 200
    assert 'http-equiv="refresh"' in response.text
    cookie = response.headers.get_list("set-cookie")
    session_cookie = next(c for c in cookie if c.startswith(SESSION_COOKIE_NAME))
    assert "httponly" in session_cookie.lower() and "samesite=strict" in session_cookie.lower()
    me = web.get("/api/auth/me").json()
    assert me["usuario"] == {"correo": ADMIN, "nombre": "Dueño", "rol": "admin"}
    assert me["emergencia"] is False
    assert me["cliente_activo"]["nombre"] == "Perchas Colombia"
    assert me["cliente_activo"]["operativo"] is True
    assert web.get("/api/settings").status_code == 200
    assert web.get("/api/admin/clientes").status_code == 200


def test_correo_no_registrado_no_entra(
    web: TestClient, login_app: FastAPI, google: FakeGoogle
) -> None:
    seed(login_app)
    response = login(web, google, "intruso@gmail.com")
    assert response.status_code == 303
    assert response.headers["location"] == "/login?error=no_autorizado"
    assert web.get("/api/auth/me").status_code == 401


@pytest.mark.parametrize(
    ("extra", "error"),
    [
        ({"email_verified": False}, "correo_no_verificado"),
        ({"aud": "otro-cliente"}, "google_rechazo"),
        ({"iss": "https://evil.example"}, "google_rechazo"),
        ({"nonce": "otro-nonce"}, "enlace_invalido"),
        ({"exp": int(time.time()) - 3600}, "enlace_invalido"),
    ],
)
def test_id_token_invalido_se_rechaza(
    web: TestClient,
    login_app: FastAPI,
    google: FakeGoogle,
    extra: dict[str, object],
    error: str,
) -> None:
    seed(login_app)
    response = login(web, google, ADMIN, **extra)
    assert response.headers["location"] == f"/login?error={error}"
    assert web.get("/api/auth/me").status_code == 401


def test_state_de_un_solo_uso_y_ligado_al_navegador(
    web: TestClient, login_app: FastAPI, google: FakeGoogle
) -> None:
    seed(login_app)
    state, nonce = start(web)
    # Otro navegador (sin la cookie del flujo) no puede usar el state: «login CSRF».
    with TestClient(login_app, base_url=BASE) as otro:
        google.pending["c1"] = claims_for(ADMIN, nonce)
        ajeno = otro.get(
            "/api/auth/google/callback",
            params={"state": state, "code": "c1"},
            follow_redirects=False,
        )
        assert ajeno.headers["location"] == "/login?error=enlace_invalido"
    # El state ya se quemó: tampoco sirve en el navegador original.
    google.pending["c2"] = claims_for(ADMIN, nonce)
    repetido = web.get(
        "/api/auth/google/callback", params={"state": state, "code": "c2"}, follow_redirects=False
    )
    assert repetido.headers["location"] == "/login?error=enlace_invalido"


def test_cancelar_en_google(web: TestClient, login_app: FastAPI) -> None:
    seed(login_app)
    state, _ = start(web)
    response = web.get(
        "/api/auth/google/callback",
        params={"state": state, "error": "access_denied"},
        follow_redirects=False,
    )
    assert response.headers["location"] == "/login?error=cancelado"


def test_el_correo_queda_ligado_a_la_cuenta_de_google(
    web: TestClient, login_app: FastAPI, google: FakeGoogle
) -> None:
    seed(login_app)
    assert login(web, google, ADMIN).status_code == 200
    web.post("/api/auth/logout", headers=csrf(web))
    # Mismo correo, OTRA cuenta de Google (sub distinto): no entra.
    response = login(web, google, ADMIN, sub="otra-cuenta")
    assert response.headers["location"] == "/login?error=no_autorizado"


# ---------------------------------------------------------------------------- roles
def test_cliente_opera_su_panel_pero_no_lo_exclusivo_del_admin(
    web: TestClient, login_app: FastAPI, google: FakeGoogle
) -> None:
    seed(login_app)
    assert login(web, google, PERCHAS_USER).status_code == 200
    me = web.get("/api/auth/me").json()
    assert me["usuario"]["rol"] == "cliente"
    assert me["cliente_activo"]["id"] == 1
    headers = csrf(web)
    assert web.get("/api/settings").status_code == 200  # opera su panel
    assert web.get("/api/real-mode").status_code in (200, 404)  # consultar sí
    for method, path in (
        ("GET", "/api/admin/clientes"),
        ("GET", "/api/backups"),
        ("POST", "/api/backups"),
        ("POST", "/api/real-mode/facebook/deactivate"),
        ("POST", "/api/ai/credentials"),
        ("PUT", "/api/settings/ai"),
        ("POST", "/api/composio/credentials"),
        ("POST", "/api/oauth/google/credentials"),
        ("GET", "/api/oauth/google/start"),
        ("PUT", "/api/drive/root"),
    ):
        response = web.request(method, path, headers=headers, json={})
        assert response.status_code == 403, (method, path)
        assert response.json()["error"]["code"] == "solo_administrador"
    cambio = web.post("/api/auth/cliente-activo", headers=headers, json={"cliente_id": None})
    assert cambio.status_code == 403
    assert web.get("/api/settings").status_code == 200


def test_cliente_nuevo_queda_en_preparacion_y_no_ve_datos_de_perchas(
    web: TestClient, login_app: FastAPI, google: FakeGoogle
) -> None:
    seed(login_app)
    assert login(web, google, ADMIN).status_code == 200
    headers = csrf(web)
    nuevo = web.post("/api/admin/clientes", headers=headers, json={"nombre": "Tienda Dos"})
    assert nuevo.status_code == 201
    cid = nuevo.json()["id"]
    assert nuevo.json()["operativo"] is False
    alta = web.post(
        f"/api/admin/clientes/{cid}/usuarios",
        headers=headers,
        json={"correo": "Tienda2@Gmail.com", "nombre": "Ana"},
    )
    assert alta.status_code == 201 and alta.json()["correo"] == "tienda2@gmail.com"
    duplicado = web.post(
        f"/api/admin/clientes/{cid}/usuarios", headers=headers, json={"correo": "tienda2@gmail.com"}
    )
    assert duplicado.status_code == 409

    # El administrador entra al panel del cliente 2: la API operativa no le muestra datos.
    me = web.post("/api/auth/cliente-activo", headers=headers, json={"cliente_id": cid}).json()
    assert me["cliente_activo"]["operativo"] is False
    bloqueo = web.get("/api/settings")
    assert bloqueo.status_code == 403
    assert bloqueo.json()["error"]["code"] == "cliente_en_preparacion"
    assert web.get("/api/admin/clientes").status_code == 200  # la administración sigue
    sin = web.post("/api/auth/cliente-activo", headers=headers, json={"cliente_id": None})
    assert sin.json()["cliente_activo"] is None
    assert web.get("/api/settings").json()["error"]["code"] == "sin_cliente_activo"
    web.post("/api/auth/logout", headers=headers)

    # La usuaria del cliente 2 entra, pero no ve nada de Perchas.
    assert login(web, google, "tienda2@gmail.com").status_code == 200
    assert web.get("/api/auth/me").json()["cliente_activo"]["id"] == cid
    assert web.get("/api/settings").json()["error"]["code"] == "cliente_en_preparacion"
    assert web.get("/api/notifications").status_code == 403


def test_suspender_cliente_cierra_sus_sesiones_e_impide_entrar(
    login_app: FastAPI, google: FakeGoogle
) -> None:
    with (
        TestClient(login_app, base_url=BASE) as admin,
        TestClient(login_app, base_url=BASE) as cliente,
    ):
        seed(login_app)
        assert login(admin, google, ADMIN).status_code == 200
        assert login(cliente, google, PERCHAS_USER).status_code == 200
        assert cliente.get("/api/settings").status_code == 200
        r = admin.patch("/api/admin/clientes/1", headers=csrf(admin), json={"estado": "suspendido"})
        assert r.status_code == 200 and r.json()["estado"] == "suspendido"
        assert cliente.get("/api/settings").status_code == 401
        assert admin.get("/api/auth/me").json()["cliente_activo"] is None
        cliente.cookies.clear()
        again = login(cliente, google, PERCHAS_USER)
        assert again.headers["location"] == "/login?error=cliente_suspendido"
        admin.patch("/api/admin/clientes/1", headers=csrf(admin), json={"estado": "activo"})
        assert login(cliente, google, PERCHAS_USER).status_code == 200


def test_desactivar_usuario_cierra_su_sesion_y_no_se_queda_sin_admin(
    login_app: FastAPI, google: FakeGoogle
) -> None:
    with (
        TestClient(login_app, base_url=BASE) as admin,
        TestClient(login_app, base_url=BASE) as cliente,
    ):
        seed(login_app)
        assert login(admin, google, ADMIN).status_code == 200
        assert login(cliente, google, PERCHAS_USER).status_code == 200
        listado = admin.get("/api/admin/clientes").json()
        perchas = next(c for c in listado["clientes"] if c["id"] == 1)
        uid = perchas["usuarios"][0]["id"]
        r = admin.patch(f"/api/admin/usuarios/{uid}", headers=csrf(admin), json={"activo": False})
        assert r.status_code == 200 and r.json()["activo"] is False
        assert cliente.get("/api/settings").status_code == 401
        admin_id = listado["administradores"][0]["id"]
        ultimo = admin.patch(
            f"/api/admin/usuarios/{admin_id}", headers=csrf(admin), json={"activo": False}
        )
        assert ultimo.status_code == 409
        borrar = admin.request(
            "DELETE", f"/api/admin/usuarios/{admin_id}", headers=csrf(admin), json={}
        )
        assert borrar.status_code == 409


def test_cerrar_sesion(web: TestClient, login_app: FastAPI, google: FakeGoogle) -> None:
    seed(login_app)
    assert login(web, google, ADMIN).status_code == 200
    out = web.post("/api/auth/logout", headers=csrf(web))
    assert out.status_code == 200 and out.json()["destino"].startswith("/login")
    assert web.get("/api/auth/me").status_code == 401


def test_el_acceso_de_emergencia_sigue_funcionando(settings: Settings) -> None:
    tokens: list[str] = []
    app = create_app(settings, bootstrap_sink=tokens.append)
    with TestClient(app, base_url=BASE) as client:
        r = client.get("/bootstrap", params={"t": tokens[0]}, follow_redirects=False)
        assert r.status_code == 303
        me = client.get("/api/auth/me").json()
        assert me["emergencia"] is True and me["usuario"]["rol"] == "admin"
        assert me["cliente_activo"]["id"] == 1


def test_auditoria_sin_correos(web: TestClient, login_app: FastAPI, google: FakeGoogle) -> None:
    seed(login_app)
    login(web, google, ADMIN)
    login(web, google, "intruso@gmail.com")
    import sqlite3

    con = sqlite3.connect(login_app.state.settings.db_path)
    rows = con.execute("SELECT action, payload FROM audit_events").fetchall()
    con.close()
    acciones = {r[0] for r in rows}
    assert {"auth.login", "auth.login_rechazado", "usuarios.crear"} <= acciones
    assert all("@" not in (r[1] or "") for r in rows)


# ---------------------------------------------------------------------------- consola
def test_herramienta_de_consola_crea_y_lista_administradores(settings: Settings) -> None:
    salida: list[str] = []
    store = InMemorySecretStore()
    assert (
        usuarios_tool.run(
            ["crear-admin", "--correo", "Dueno@Gmail.com"],
            settings=settings,
            secret_store=store,
            out=salida.append,
        )
        == 0
    )
    assert (
        usuarios_tool.run(["listar"], settings=settings, secret_store=store, out=salida.append) == 0
    )
    assert any("dueno@gmail.com (activo)" in line for line in salida)
    repetido = usuarios_tool.run(
        ["crear-admin", "--correo", "dueno@gmail.com"],
        settings=settings,
        secret_store=store,
        out=salida.append,
    )
    assert repetido == 1
