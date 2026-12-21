"""REDXORIA: superadministrador único, siembra sin consola y funcionamiento detrás de Vercel."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.auth.accounts import AccountsService
from app.core.clock import SystemClock
from app.core.config import DEFAULT_SUPERADMIN_EMAIL, Settings
from app.core.errors import ConflictError, ForbiddenError
from app.core.secrets import InMemorySecretStore
from app.core.session import SESSION_COOKIE_NAME, Identity
from app.integrations.google.constants import SECRET_CLIENT_ID, SECRET_CLIENT_SECRET
from app.main import create_app
from app.models.accounts import Usuario
from app.storage.db import create_db_engine, create_session_factory
from app.storage.migrate import upgrade_to_head
from tests.auth.test_login_google import CLIENT_ID, FakeGoogle, claims_for, csrf, start

BASE = "http://127.0.0.1:8765"
SUPER = DEFAULT_SUPERADMIN_EMAIL
VIEJO_ADMIN = "viejo-admin@gmail.com"
CLIENTE = "tienda@gmail.com"


@pytest.fixture
def unico(tmp_path: Path) -> Settings:
    """Modo local con la regla activada (el login de prueba usa http://127.0.0.1)."""
    return Settings(data_dir=tmp_path / "datos", port=8765, admin_unico=True)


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
def login_app(unico: Settings, store: InMemorySecretStore, google: FakeGoogle) -> FastAPI:
    app = create_app(unico, bootstrap_sink=lambda _t: None, secret_store=store)
    app.state.login_http_factory = google.http
    return app


@pytest.fixture
def web(login_app: FastAPI) -> Iterator[TestClient]:
    with TestClient(login_app, base_url=BASE) as client:
        yield client


def _login(web: TestClient, google: FakeGoogle, email: str, **extra: object) -> Any:
    state, nonce = start(web)
    google.pending["codigo-1"] = claims_for(email, nonce, **extra)
    return web.get(
        "/api/auth/google/callback",
        params={"state": state, "code": "codigo-1"},
        follow_redirects=False,
    )


def _insert_legacy_admin(app: FastAPI, email: str = VIEJO_ADMIN) -> int:
    """Un admin que ya estaba en la base (p. ej. de antes de REDXORIA)."""
    with app.state.session_factory() as db:
        user = Usuario(correo=email, rol="admin", cliente_id=None, activo=True)
        db.add(user)
        db.commit()
        return user.id


# ------------------------------------------------------------------ configuración
def test_config_superadmin_por_defecto_y_solo_en_servidor(tmp_path: Path) -> None:
    local = Settings(data_dir=tmp_path, port=8765)
    assert local.admin_correo == SUPER
    assert local.superadmin_email is None  # en local no cambia nada salvo opt-in
    server = Settings(data_dir=tmp_path, modo="servidor", url_publica="https://redxoria.vercel.app")
    assert server.superadmin_email == SUPER
    otro = Settings(
        data_dir=tmp_path,
        modo="servidor",
        url_publica="https://redxoria.vercel.app",
        admin_correo="  Jefe@Gmail.COM ",
    )
    assert otro.superadmin_email == "jefe@gmail.com"
    with pytest.raises(ValueError):
        Settings(
            data_dir=tmp_path,
            modo="servidor",
            url_publica="https://redxoria.vercel.app",
            admin_correo="no-es-correo",
        )


def test_config_lee_la_variable_de_entorno(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PERCHAS_ADMIN_CORREO", "Duena@Gmail.com")
    monkeypatch.setenv("PERCHAS_ADMIN_UNICO", "true")
    s = Settings(data_dir=tmp_path, port=8765)
    assert s.superadmin_email == "duena@gmail.com"


# ------------------------------------------------------------------ siembra
def _service(tmp_path: Path, superadmin: str | None = SUPER) -> AccountsService:
    engine = create_db_engine(tmp_path / "cuentas.db")
    upgrade_to_head(engine)
    return AccountsService(
        create_session_factory(engine), SystemClock(), superadmin_email=superadmin
    )


def test_siembra_idempotente(tmp_path: Path) -> None:
    service = _service(tmp_path)
    assert service.ensure_superadmin() == "creado"
    assert service.ensure_superadmin() == "existe"
    admins = service.list_admins()
    assert [a.correo for a in admins] == [SUPER]
    with service._factory() as db:  # legado: alguien lo dejó desactivado
        user = db.scalar(select(Usuario).where(Usuario.correo == SUPER))
        assert user is not None
        user.activo = False
        db.commit()
    assert service.ensure_superadmin() == "reactivado"
    assert service.list_admins()[0].activo is True


def test_siembra_no_convierte_a_un_usuario_cliente(tmp_path: Path) -> None:
    service = _service(tmp_path, superadmin=None)
    service.add_user(SUPER, rol="cliente", cliente_id=1, nombre=None, actor="prueba")
    service.superadmin_email = SUPER
    assert service.ensure_superadmin() == "conflicto"
    assert service.list_admins() == []


def test_sin_regla_no_siembra(tmp_path: Path) -> None:
    assert _service(tmp_path, superadmin=None).ensure_superadmin() == "desactivado"


def test_se_siembra_al_arrancar_y_la_consola_sigue_igual(login_app: FastAPI) -> None:
    with TestClient(login_app, base_url=BASE):
        admins = login_app.state.accounts.list_admins()
    assert [a.correo for a in admins] == [SUPER]


def test_en_local_sin_opt_in_no_se_siembra(settings: Settings) -> None:
    app = create_app(settings, bootstrap_sink=lambda _t: None)
    with TestClient(app, base_url=BASE):
        assert app.state.accounts.list_admins() == []


# ------------------------------------------------------------------ reglas del servicio
def test_no_se_pueden_crear_otros_admins_ni_usar_su_correo_como_cliente(tmp_path: Path) -> None:
    service = _service(tmp_path)
    service.ensure_superadmin()
    with pytest.raises(ForbiddenError):
        service.add_user(VIEJO_ADMIN, rol="admin", cliente_id=None, nombre=None, actor="p")
    with pytest.raises(ConflictError):
        service.add_user(SUPER.upper(), rol="cliente", cliente_id=1, nombre=None, actor="p")
    assert service.add_user(CLIENTE, rol="cliente", cliente_id=1, nombre=None, actor="p").id


def test_el_superadmin_no_se_puede_desactivar_ni_borrar(tmp_path: Path) -> None:
    service = _service(tmp_path)
    service.ensure_superadmin()
    uid = service.list_admins()[0].id
    with pytest.raises(ConflictError):
        service.set_user_active(uid, False, actor="p")
    with pytest.raises(ConflictError):
        service.delete_user(uid, actor="p")


def test_identidad_efectiva_de_administrador(tmp_path: Path) -> None:
    service = _service(tmp_path)
    assert service.identity_is_superadmin(Identity(1, SUPER, None, "admin"))
    assert not service.identity_is_superadmin(Identity(2, VIEJO_ADMIN, None, "admin"))
    assert not service.identity_is_superadmin(Identity(3, SUPER, None, "cliente", 1))
    assert service.identity_is_superadmin(Identity(None, "acceso-local", None, "admin"))
    (tmp_path / "otra").mkdir()
    sin_regla = _service(tmp_path / "otra", superadmin=None)
    assert sin_regla.identity_is_superadmin(Identity(2, VIEJO_ADMIN, None, "admin"))


# ------------------------------------------------------------------ login y API
def test_el_superadmin_entra_con_google_y_administra(web: TestClient, google: FakeGoogle) -> None:
    assert _login(web, google, "RedXoria@Gmail.com").status_code == 200
    me = web.get("/api/auth/me").json()
    assert me["usuario"]["correo"] == SUPER and me["usuario"]["rol"] == "admin"
    assert web.get("/api/admin/clientes").status_code == 200
    creado = web.post("/api/admin/clientes", headers=csrf(web), json={"nombre": "Tienda Uno"})
    assert creado.status_code == 201


def test_el_superadmin_sin_correo_verificado_no_entra(web: TestClient, google: FakeGoogle) -> None:
    r = _login(web, google, SUPER, email_verified=False)
    assert r.headers["location"] == "/login?error=correo_no_verificado"
    assert web.get("/api/auth/me").status_code == 401


def test_un_admin_antiguo_de_la_base_no_obtiene_acceso(
    web: TestClient, login_app: FastAPI, google: FakeGoogle
) -> None:
    uid = _insert_legacy_admin(login_app)
    r = _login(web, google, VIEJO_ADMIN)
    assert r.status_code == 303 and r.headers["location"] == "/login?error=no_autorizado"
    assert web.get("/api/admin/clientes").status_code == 401
    assert uid not in login_app.state.accounts.enabled_user_ids()


def test_una_sesion_admin_con_otro_correo_no_usa_la_api_admin(
    web: TestClient, login_app: FastAPI
) -> None:
    """Defensa en profundidad: aunque existiera la sesión, el servidor decide por el correo."""
    uid = _insert_legacy_admin(login_app)
    sid = login_app.state.sessions.create(Identity(uid, VIEJO_ADMIN, None, "admin"))
    web.cookies.set(SESSION_COOKIE_NAME, sid)
    assert web.get("/api/admin/clientes").status_code == 403
    r = web.post("/api/auth/cliente-activo", headers=csrf(web), json={"cliente_id": None})
    assert r.status_code == 403


def test_agregar_administradores_queda_bloqueado(web: TestClient, google: FakeGoogle) -> None:
    assert _login(web, google, SUPER).status_code == 200
    otro = web.post("/api/admin/administradores", headers=csrf(web), json={"correo": VIEJO_ADMIN})
    assert otro.status_code == 403
    mismo = web.post("/api/admin/administradores", headers=csrf(web), json={"correo": SUPER})
    assert mismo.status_code == 409
    uid = web.get("/api/admin/clientes").json()["administradores"][0]["id"]
    assert web.request(
        "DELETE", f"/api/admin/usuarios/{uid}", headers=csrf(web), json={}
    ).status_code in (409, 428)  # 428 si pide el código antes; nunca se borra
    assert web.get("/api/auth/me").status_code == 200


def test_un_cliente_no_administra_ni_cambia_de_negocio(
    login_app: FastAPI, google: FakeGoogle
) -> None:
    with (
        TestClient(login_app, base_url=BASE) as admin,
        TestClient(login_app, base_url=BASE) as cliente,
    ):
        assert _login(admin, google, SUPER).status_code == 200
        tienda = admin.post("/api/admin/clientes", headers=csrf(admin), json={"nombre": "T2"})
        tid = tienda.json()["id"]
        alta = admin.post(
            f"/api/admin/clientes/{tid}/usuarios", headers=csrf(admin), json={"correo": CLIENTE}
        )
        assert alta.status_code == 201
        assert _login(cliente, google, CLIENTE).status_code == 200
        me = cliente.get("/api/auth/me").json()
        assert me["usuario"]["rol"] == "cliente" and me["cliente_activo"]["id"] == tid
        assert cliente.get("/api/admin/clientes").status_code == 403
        cambio = cliente.post(
            "/api/auth/cliente-activo", headers=csrf(cliente), json={"cliente_id": 1}
        )
        assert cambio.status_code == 403
        # Sigue viendo SOLO su negocio (sin IDOR hacia Perchas, el cliente 1).
        assert cliente.get("/api/auth/me").json()["cliente_activo"]["id"] == tid


# ------------------------------------------------------------------ detrás de Vercel
PUBLICA = "https://redxoria.vercel.app"
RAILWAY = "redxoria-production.up.railway.app"


@pytest.fixture
def detras_de_vercel(tmp_path: Path, store: InMemorySecretStore) -> tuple[FastAPI, list[str]]:
    tokens: list[str] = []
    s = Settings(
        data_dir=tmp_path / "srv",
        port=8080,
        modo="servidor",
        url_publica=PUBLICA,
        hosts_extra=RAILWAY,
    )
    return create_app(s, bootstrap_sink=tokens.append, secret_store=store), tokens


def test_rewrite_de_vercel_host_de_railway_y_origin_publico(
    detras_de_vercel: tuple[FastAPI, list[str]],
) -> None:
    app, tokens = detras_de_vercel
    # Vercel reenvía a Railway: Host = dominio de Railway; el navegador pone Origin = Vercel.
    with TestClient(app, base_url=f"https://{RAILWAY}") as web:
        assert [a.correo for a in app.state.accounts.list_admins()] == [SUPER]
        start_r = web.get("/api/auth/google/start", follow_redirects=False)
        query = parse_qs(urlparse(start_r.headers["location"]).query)
        assert query["redirect_uri"] == [f"{PUBLICA}/api/auth/google/callback"]
        flujo = start_r.headers["set-cookie"].lower()
        assert "secure" in flujo and "samesite=lax" in flujo and "domain" not in flujo
        # Redirecciones relativas: el navegador se queda en el dominio de Vercel.
        nav = web.get("/clientes", headers={"Accept": "text/html"}, follow_redirects=False)
        assert nav.status_code == 303 and nav.headers["location"] == "/login"
        r = web.get("/bootstrap", params={"t": tokens[0]}, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/"
        sesion = r.headers["set-cookie"].lower()
        assert "secure" in sesion and "samesite=strict" in sesion and "domain" not in sesion
        token = web.get("/api/csrf").json()["csrf_token"]
        base = {"X-CSRF-Token": token, "Content-Type": "application/json"}
        malo = web.post("/api/auth/logout", headers={**base, "Origin": f"https://{RAILWAY}"})
        assert malo.status_code == 403  # escribir directo contra Railway no vale
        bueno = web.post("/api/auth/logout", headers={**base, "Origin": PUBLICA})
        assert bueno.status_code == 200
        assert web.get("/api/health", headers={"Host": "otro.up.railway.app"}).status_code == 421
