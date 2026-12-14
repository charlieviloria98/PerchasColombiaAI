"""Etapa 2: cada cliente con su propia instancia, base y secretos (``app.tenancy``)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.secrets import InMemorySecretStore
from app.core.session import ROLE_ADMIN, ROLE_CLIENT, SESSION_COOKIE_NAME, Identity
from app.main import create_app
from app.tenancy.build import build_tenant_host
from app.tenancy.context import client_data_dir
from app.tenancy.host import TenantHost, is_tenant_path
from app.tenancy.secrets import INHERITABLE, FallbackSecretStore, client_service_name

BASE = "http://127.0.0.1:8765"
HORARIOS_PERCHAS = {"horas": ["09:00", "18:00"], "zona_horaria": "America/Bogota"}
HORARIOS_TIENDA = {"horas": ["07:30"], "zona_horaria": "America/Bogota"}
ADMIN = Identity(user_id=None, correo="acceso-local", nombre="Admin", rol=ROLE_ADMIN)


@pytest.fixture
def stores() -> dict[int, InMemorySecretStore]:
    return {}


@pytest.fixture
def host(settings: Settings, stores: dict[int, InMemorySecretStore]) -> TenantHost:
    platform_store = InMemorySecretStore()
    platform = create_app(settings, secret_store=platform_store)

    def store_for(client_id: int) -> FallbackSecretStore:
        own = stores.setdefault(client_id, InMemorySecretStore())
        return FallbackSecretStore(own, platform_store)

    return build_tenant_host(
        platform, settings=settings, secret_store_for=store_for, start_automation=False
    )


@pytest.fixture
def web(host: TenantHost) -> Iterator[TestClient]:
    with TestClient(host, base_url=BASE) as client:
        yield client


def _login(web: TestClient, host: TenantHost, identity: Identity = ADMIN) -> dict[str, str]:
    session_id = host.platform.state.sessions.create(identity)
    web.cookies.set(SESSION_COOKIE_NAME, session_id)
    csrf = web.get("/api/csrf").json()["csrf_token"]
    return {"Origin": BASE, "X-CSRF-Token": csrf}


def _set_horarios(web: TestClient, headers: dict[str, str], valor: dict[str, Any]) -> None:
    response = web.put("/api/settings/horarios", json={"valor": valor}, headers=headers)
    assert response.status_code == 200, response.text


def _horarios(web: TestClient) -> Any:
    response = web.get("/api/settings")
    assert response.status_code == 200, response.text
    data = response.json()
    items = data.get("ajustes", data) if isinstance(data, dict) else data
    return items


def _ver_cliente(web: TestClient, headers: dict[str, str], client_id: int) -> None:
    response = web.post("/api/auth/cliente-activo", json={"cliente_id": client_id}, headers=headers)
    assert response.status_code == 200, response.text


def test_rutas_de_la_plataforma_y_del_cliente() -> None:
    assert is_tenant_path("/api/settings")
    assert is_tenant_path("/api/oauth/google/callback")
    for path in ("/", "/login", "/api/auth/me", "/api/admin/clientes", "/api/health", "/api/csrf"):
        assert not is_tenant_path(path)
    assert not is_tenant_path("/api/confirmation/request")


def test_cada_cliente_tiene_su_propia_base(
    web: TestClient, host: TenantHost, settings: Settings
) -> None:
    headers = _login(web, host)
    nuevo = web.post("/api/admin/clientes", json={"nombre": "Tienda Dos"}, headers=headers)
    assert nuevo.status_code == 201, nuevo.text
    tienda = nuevo.json()["id"]
    assert nuevo.json()["operativo"] is True

    # Perchas (cliente 1, base de la plataforma).
    _set_horarios(web, headers, HORARIOS_PERCHAS)
    # Tienda Dos: su propia instancia y su propia base.
    _ver_cliente(web, headers, tienda)
    assert web.get("/api/auth/me").json()["cliente_activo"]["operativo"] is True
    _set_horarios(web, headers, HORARIOS_TIENDA)
    tienda_ve = _horarios(web)
    _ver_cliente(web, headers, 1)
    perchas_ve = _horarios(web)
    assert tienda_ve != perchas_ve
    assert "07:30" in str(tienda_ve) and "07:30" not in str(perchas_ve)

    base_tienda = client_data_dir(settings.data_dir, tienda) / "data" / "perchas.db"
    assert base_tienda.exists()
    assert tienda in host.running_client_ids()
    con = sqlite3.connect(base_tienda)
    try:
        assert con.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0] == 0
    finally:
        con.close()


def test_un_usuario_cliente_solo_llega_a_su_instancia(web: TestClient, host: TenantHost) -> None:
    admin = _login(web, host)
    tienda = web.post("/api/admin/clientes", json={"nombre": "Tienda"}, headers=admin).json()["id"]
    _set_horarios(web, admin, HORARIOS_PERCHAS)  # en Perchas

    persona = Identity(
        user_id=99, correo="p@tienda.co", nombre=None, rol=ROLE_CLIENT, cliente_id=tienda
    )
    headers = _login(web, host, persona)
    assert "09:00" not in str(_horarios(web))  # no ve los horarios de Perchas
    _set_horarios(web, headers, HORARIOS_TIENDA)
    assert "07:30" in str(_horarios(web))
    # No puede cambiarse a Perchas ni entrar a la administración.
    assert (
        web.post("/api/auth/cliente-activo", json={"cliente_id": 1}, headers=headers).status_code
        == 403
    )
    assert web.get("/api/admin/clientes").status_code == 403
    assert web.get("/api/backups").status_code == 403


def test_sin_sesion_las_rutas_de_cliente_piden_sesion(web: TestClient) -> None:
    assert web.get("/api/settings").status_code == 401


def test_cliente_inexistente_queda_en_preparacion(web: TestClient, host: TenantHost) -> None:
    headers = _login(web, host)
    sesion = web.cookies.get(SESSION_COOKIE_NAME)
    assert sesion is not None
    host.platform.state.sessions.set_active_client(sesion, 77)
    response = web.get("/api/settings", headers=headers)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "cliente_en_preparacion"


def test_secretos_por_cliente() -> None:
    plataforma = InMemorySecretStore()
    plataforma.set("google.client_id", "id-de-la-app")
    plataforma.set("composio.api_key", "FAKE-clave-de-perchas")
    plataforma.set("k_audit", "FAKE-k")
    propio = InMemorySecretStore()
    tienda = FallbackSecretStore(propio, plataforma)
    assert tienda.get("google.client_id") == "id-de-la-app"  # heredable
    assert tienda.get("composio.api_key") is None  # nunca las redes de otro
    assert tienda.get("k_audit") is None
    assert not tienda.exists("composio.api_key")
    tienda.set("google.client_id", "id-propio")
    assert tienda.get("google.client_id") == "id-propio"
    assert plataforma.get("google.client_id") == "id-de-la-app"  # escribir no toca la plataforma
    assert "composio.api_key" not in INHERITABLE
    assert client_service_name(3) == "PerchasColombiaAI.cliente-3"
    with pytest.raises(ValueError):
        client_service_name(0)
    assert "FAKE" not in repr(tienda)


def test_la_vuelta_de_google_va_a_la_instancia_que_la_inicio(host: TenantHost) -> None:
    class Estados:
        def __init__(self, propios: set[str]) -> None:
            self.propios = propios

        def owns(self, state: str | None) -> bool:
            return state in self.propios

    class Runtime:
        def __init__(self, propios: set[str]) -> None:
            self.oauth_states = Estados(propios)

    from app.tenancy.host import _Tenant

    for client_id, propios in ((2, {"s-dos"}), (3, {"s-tres"})):
        app = FastAPI()
        app.state.google_runtime = Runtime(propios)
        host._tenants[client_id] = _Tenant(app)
    assert host._client_from_google_state("s-tres") == 3
    assert host._client_from_google_state("s-dos") == 2
    assert host._client_from_google_state("otro") is None
    assert host._client_from_google_state(None) is None


def test_instancias_se_detienen_con_la_plataforma(
    host: TenantHost, settings: Settings, tmp_path: Path
) -> None:
    with TestClient(host, base_url=BASE) as web:
        headers = _login(web, host)
        tienda = web.post("/api/admin/clientes", json={"nombre": "T"}, headers=headers).json()["id"]
        _ver_cliente(web, headers, tienda)
        assert web.get("/api/settings").status_code == 200
        assert host.running_client_ids() == [tienda]
    assert host.running_client_ids() == []


def test_suspender_detiene_la_instancia_y_reactivar_la_arranca(
    web: TestClient, host: TenantHost
) -> None:
    import time

    headers = _login(web, host)
    tienda = web.post("/api/admin/clientes", json={"nombre": "T"}, headers=headers).json()["id"]
    _ver_cliente(web, headers, tienda)
    assert web.get("/api/settings").status_code == 200
    assert host.running_client_ids() == [tienda]
    _ver_cliente(web, headers, 1)

    def esperar(esperado: list[int]) -> None:
        limite = time.monotonic() + 30
        while host.running_client_ids() != esperado and time.monotonic() < limite:
            web.get("/api/health")  # deja correr el bucle del servidor de pruebas
            time.sleep(0.05)
        assert host.running_client_ids() == esperado

    r = web.patch(f"/api/admin/clientes/{tienda}", json={"estado": "suspendido"}, headers=headers)
    assert r.status_code == 200, r.text
    esperar([])
    assert tienda not in host.platform.state.accounts.active_client_ids()

    r = web.patch(f"/api/admin/clientes/{tienda}", json={"estado": "activo"}, headers=headers)
    assert r.status_code == 200, r.text
    esperar([tienda])
