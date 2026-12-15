"""Borrar un negocio cliente con todos sus datos (``DELETE /api/admin/clientes/{id}``)."""

from __future__ import annotations

import re
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.secrets import InMemorySecretStore
from app.core.session import ROLE_ADMIN, ROLE_CLIENT, SESSION_COOKIE_NAME, Identity
from app.main import create_app
from app.tenancy.build import build_tenant_host
from app.tenancy.context import client_data_dir
from app.tenancy.host import TenantHost
from app.tenancy.purge import PurgeError, purge_client_storage
from app.tenancy.secrets import CLIENT_SECRET_NAMES, FallbackSecretStore

BASE = "http://127.0.0.1:8765"
ADMIN = Identity(user_id=None, correo="acceso-local", nombre="Admin", rol=ROLE_ADMIN)
HORARIOS = {"horas": ["07:30"], "zona_horaria": "America/Bogota"}


@pytest.fixture
def stores() -> dict[int, InMemorySecretStore]:
    return {}


@pytest.fixture
def platform_store() -> InMemorySecretStore:
    store = InMemorySecretStore()
    store.set("google.client_id", "FAKE-id-de-la-plataforma")
    return store


@pytest.fixture
def host(
    settings: Settings,
    stores: dict[int, InMemorySecretStore],
    platform_store: InMemorySecretStore,
) -> TenantHost:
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


def _ver(web: TestClient, headers: dict[str, str], client_id: int) -> None:
    r = web.post("/api/auth/cliente-activo", json={"cliente_id": client_id}, headers=headers)
    assert r.status_code == 200, r.text


def _esperar(web: TestClient, host: TenantHost, esperado: list[int]) -> None:
    limite = time.monotonic() + 30
    while host.running_client_ids() != esperado and time.monotonic() < limite:
        web.get("/api/health")
        time.sleep(0.05)
    assert host.running_client_ids() == esperado


def _borrar(web: TestClient, headers: dict[str, str], client_id: int, nombre: str) -> Any:
    return web.request(
        "DELETE", f"/api/admin/clientes/{client_id}", json={"nombre": nombre}, headers=headers
    )


def _crear_tienda(web: TestClient, host: TenantHost, headers: dict[str, str]) -> int:
    tienda: int = web.post(
        "/api/admin/clientes", json={"nombre": "Tienda Uno"}, headers=headers
    ).json()["id"]
    r = web.post(
        f"/api/admin/clientes/{tienda}/usuarios",
        json={"correo": "dueno@tienda.example"},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    _ver(web, headers, tienda)
    r = web.put("/api/settings/horarios", json={"valor": HORARIOS}, headers=headers)
    assert r.status_code == 200, r.text
    return tienda


def test_borra_el_cliente_con_todos_sus_datos(
    web: TestClient,
    host: TenantHost,
    settings: Settings,
    stores: dict[int, InMemorySecretStore],
    platform_store: InMemorySecretStore,
) -> None:
    headers = _login(web, host)
    tienda = _crear_tienda(web, host, headers)
    stores[tienda].set("google.refresh_token", "FAKE-token-de-la-tienda")
    carpeta = client_data_dir(settings.data_dir, tienda)
    assert (carpeta / "data").is_dir()
    _ver(web, headers, 1)

    # Activo: hay que suspenderlo primero.
    assert _borrar(web, headers, tienda, "Tienda Uno").status_code == 409
    r = web.patch(f"/api/admin/clientes/{tienda}", json={"estado": "suspendido"}, headers=headers)
    assert r.status_code == 200, r.text
    _esperar(web, host, [])

    # Nombre equivocado: no borra nada.
    assert _borrar(web, headers, tienda, "Otra tienda").status_code == 422
    assert carpeta.is_dir()

    r = _borrar(web, headers, tienda, "  tienda   uno ")
    assert r.status_code == 204, r.text

    assert not carpeta.exists()
    assert all(stores[tienda].get(name) is None for name in CLIENT_SECRET_NAMES)
    # Lo de la plataforma sigue intacto.
    assert platform_store.get("google.client_id") == "FAKE-id-de-la-plataforma"
    assert settings.db_path.is_file()
    datos = web.get("/api/admin/clientes").json()
    assert [c["id"] for c in datos["clientes"]] == [1]
    assert host.platform.state.accounts.client(tienda) is None
    # El correo ya no tiene acceso y se puede volver a registrar en otro cliente.
    nuevo = web.post("/api/admin/clientes", json={"nombre": "Tienda Dos"}, headers=headers)
    otro = nuevo.json()["id"]
    r = web.post(
        f"/api/admin/clientes/{otro}/usuarios",
        json={"correo": "dueno@tienda.example"},
        headers=headers,
    )
    assert r.status_code == 201, r.text


def test_no_se_puede_borrar_la_plataforma_ni_un_cliente_inexistente(
    web: TestClient, host: TenantHost
) -> None:
    headers = _login(web, host)
    assert _borrar(web, headers, 1, "Perchas Colombia").status_code == 409
    assert _borrar(web, headers, 999, "Nadie").status_code == 404


def test_un_usuario_cliente_no_puede_borrar(web: TestClient, host: TenantHost) -> None:
    headers = _login(web, host)
    tienda = _crear_tienda(web, host, headers)
    persona = Identity(
        user_id=77, correo="x@tienda.example", nombre=None, rol=ROLE_CLIENT, cliente_id=tienda
    )
    r = _borrar(web, _login(web, host, persona), tienda, "Tienda Uno")
    assert r.status_code == 403


def test_si_falla_el_borrado_el_cliente_sigue_suspendido(
    web: TestClient, host: TenantHost, settings: Settings
) -> None:
    headers = _login(web, host)
    tienda = _crear_tienda(web, host, headers)
    _ver(web, headers, 1)
    web.patch(f"/api/admin/clientes/{tienda}", json={"estado": "suspendido"}, headers=headers)
    _esperar(web, host, [])

    def falla(_client_id: int) -> None:
        raise PurgeError("No se pudieron borrar todos los archivos del cliente.")

    host._purger = falla
    r = _borrar(web, headers, tienda, "Tienda Uno")
    assert r.status_code == 409
    assert "sigue suspendido" in r.json()["error"]["message"]
    cliente = host.platform.state.accounts.client(tienda)
    assert cliente is not None and cliente.estado == "suspendido"


def test_purge_nunca_toca_la_plataforma_ni_sale_de_clientes(tmp_path: Path) -> None:
    store = InMemorySecretStore()
    with pytest.raises(PurgeError):
        purge_client_storage(tmp_path, 1, store)
    with pytest.raises(PurgeError):
        purge_client_storage(tmp_path, 0, store)
    carpeta = client_data_dir(tmp_path, 5)
    (carpeta / "data").mkdir(parents=True)
    (carpeta / "data" / "perchas.db").write_bytes(b"x")
    (carpeta / "solo-lectura.txt").write_text("x")
    (carpeta / "solo-lectura.txt").chmod(0o444)
    store.set("k_audit", "FAKE-clave")
    purge_client_storage(tmp_path, 5, store)
    assert not carpeta.exists()
    assert store.get("k_audit") is None
    assert (tmp_path / "clientes").is_dir()


def test_la_lista_de_secretos_incluye_todos_los_de_la_app() -> None:
    """Si se agrega un secreto nuevo a la app, el borrado de clientes también debe borrarlo."""
    app_dir = Path(__file__).resolve().parents[2] / "app"
    pattern = re.compile(r'Final\[str\] = "([^"]+)"\s*#\s*noqa: S105 - nombre')
    found: set[str] = set()
    for path in app_dir.rglob("*.py"):
        found.update(pattern.findall(path.read_text(encoding="utf-8")))
    found.add("k_audit")
    assert found, "no se encontró ningún nombre de secreto"
    assert found <= CLIENT_SECRET_NAMES


def test_purge_rechaza_una_carpeta_que_es_enlace(tmp_path: Path) -> None:
    otro = client_data_dir(tmp_path, 3)
    (otro / "data").mkdir(parents=True)
    enlace = client_data_dir(tmp_path, 4)
    try:
        enlace.symlink_to(otro, target_is_directory=True)
    except OSError:
        pytest.skip("este Windows no permite crear enlaces sin privilegios")
    with pytest.raises(PurgeError):
        purge_client_storage(tmp_path, 4, InMemorySecretStore())
    assert (otro / "data").is_dir()


def test_no_se_puede_reactivar_mientras_se_borra(web: TestClient, host: TenantHost) -> None:
    headers = _login(web, host)
    tienda = _crear_tienda(web, host, headers)
    _ver(web, headers, 1)
    web.patch(f"/api/admin/clientes/{tienda}", json={"estado": "suspendido"}, headers=headers)
    host._deleting.add(tienda)
    try:
        r = web.patch(f"/api/admin/clientes/{tienda}", json={"estado": "activo"}, headers=headers)
        assert r.status_code == 409
    finally:
        host._deleting.discard(tienda)
