"""REDXORIA: el ID y el secreto de Google (inicio de sesión de toda la plataforma) solo los
guarda o borra el superadministrador; el acceso de emergencia solo la primera vez."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import oauth_google
from app.core.session import SESSION_COOKIE_NAME, Identity
from app.integrations.google.runtime import GoogleRuntime
from tests.google.helpers import CLIENT_ID, CLIENT_SECRET

BASE = "http://127.0.0.1:8765"
SUPER = "redxoria@gmail.com"
BODY = {"client_id": CLIENT_ID, "client_secret": CLIENT_SECRET}
PATHS = ("/api/oauth/google/credentials", "/api/admin/google/credentials")


@pytest.fixture
def plataforma(app: FastAPI) -> FastAPI:
    app.include_router(oauth_google.admin_router)
    app.state.accounts.superadmin_email = SUPER  # regla REDXORIA activa
    return app


@pytest.fixture
def web(plataforma: FastAPI) -> Iterator[TestClient]:
    with TestClient(plataforma, base_url=BASE) as client:
        yield client


def _as(web: TestClient, app: FastAPI, identity: Identity | None) -> dict[str, str]:
    """Pone en el navegador una sesión de ``identity`` (``None``: acceso de emergencia)."""
    web.cookies.set(SESSION_COOKIE_NAME, app.state.sessions.create(identity))
    token = web.get("/api/csrf").json()["csrf_token"]
    return {"Origin": BASE, "X-CSRF-Token": token, "Content-Type": "application/json"}


def _super() -> Identity:
    return Identity(1, SUPER, "Dueño", "admin")


@pytest.mark.parametrize("path", PATHS)
def test_el_superadmin_guarda_y_reemplaza_las_credenciales(
    web: TestClient, plataforma: FastAPI, grt: GoogleRuntime, path: str
) -> None:
    headers = _as(web, plataforma, _super())
    assert web.post(path, json=BODY, headers=headers).status_code == 200
    assert grt.auth.has_credentials()
    otra = {**BODY, "client_id": "999999999999-zzzzzzzzzzzz.apps.googleusercontent.com"}
    assert web.post(path, json=otra, headers=headers).status_code == 200
    estado = web.get("/api/admin/google/status").json()
    assert estado["configurada"] is True


@pytest.mark.parametrize("path", PATHS)
def test_un_admin_con_otro_correo_recibe_403(
    web: TestClient, plataforma: FastAPI, grt: GoogleRuntime, path: str
) -> None:
    headers = _as(web, plataforma, Identity(7, "otro-admin@gmail.com", None, "admin"))
    r = web.post(path, json=BODY, headers=headers)
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "prohibido"
    assert not grt.auth.has_credentials()


@pytest.mark.parametrize("path", PATHS)
def test_un_usuario_de_negocio_recibe_403(
    web: TestClient, plataforma: FastAPI, grt: GoogleRuntime, path: str
) -> None:
    headers = _as(web, plataforma, Identity(8, "tienda@gmail.com", None, "cliente", 1))
    r = web.post(path, json=BODY, headers=headers)
    assert r.status_code == 403
    assert "error" in r.json()
    assert not grt.auth.has_credentials()


def test_emergencia_solo_la_primera_vez(
    web: TestClient, plataforma: FastAPI, grt: GoogleRuntime
) -> None:
    headers = _as(web, plataforma, None)
    assert web.post(PATHS[1], json=BODY, headers=headers).status_code == 200  # primer arranque
    assert grt.auth.has_credentials()
    for path in PATHS:
        r = web.post(path, json=BODY, headers=headers)
        assert r.status_code == 403, path
        assert r.json()["error"]["code"] == "prohibido"
        assert "administrador de REDXORIA" in r.json()["error"]["message"]


def test_borrar_credenciales_al_desconectar_solo_superadmin(
    web: TestClient, plataforma: FastAPI, grt: GoogleRuntime
) -> None:
    headers = _as(web, plataforma, _super())
    assert web.post(PATHS[0], json=BODY, headers=headers).status_code == 200
    otro = _as(web, plataforma, Identity(7, "otro-admin@gmail.com", None, "admin"))
    r = web.post("/api/oauth/google/disconnect", json={"borrar_credenciales": True}, headers=otro)
    assert r.status_code == 403
    emergencia = _as(web, plataforma, None)
    r = web.post(
        "/api/oauth/google/disconnect", json={"borrar_credenciales": True}, headers=emergencia
    )
    assert r.status_code == 403
    assert grt.auth.has_credentials()
    # Desconectar sin borrar las credenciales sigue igual para el administrador.
    r = web.post("/api/oauth/google/disconnect", json={}, headers=emergencia)
    assert r.status_code == 200
    headers = _as(web, plataforma, _super())
    r = web.post(
        "/api/oauth/google/disconnect", json={"borrar_credenciales": True}, headers=headers
    )
    assert r.status_code == 200
    assert not grt.auth.has_credentials()
