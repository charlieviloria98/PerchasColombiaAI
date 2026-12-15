"""Etapa 3 (ADR-028): modo servidor (hosting detrás de un proxy HTTPS)."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from app.core.config import (
    MASTER_KEY_ENV,
    SERVER_BIND_HOST,
    Settings,
    ensure_no_secrets_in_config,
    server_mode_requested,
)
from app.core.errors import SecretStoreError
from app.core.secrets import InMemorySecretStore
from app.integrations.google.constants import SECRET_CLIENT_ID, SECRET_CLIENT_SECRET
from app.integrations.google.runtime import install_google
from app.main import create_app
from app.server.run import client_secret_store, platform_secret_store
from app.server.secrets import (
    EncryptedFileSecretStore,
    derive_key,
    generate_master_key,
    load_master_key,
    parse_master_key,
)
from app.tools import clave_maestra

PUBLIC = "https://panel.ejemplo.co"


@pytest.fixture
def server_settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path / "datos", port=8080, modo="servidor", url_publica=PUBLIC)


# ------------------------------------------------------------------ configuración
def test_modo_local_no_cambia(tmp_path: Path) -> None:
    local = Settings(data_dir=tmp_path, port=8765)
    assert not local.is_server
    assert local.host == "127.0.0.1"
    assert local.allowed_hosts == frozenset({"127.0.0.1:8765", "localhost:8765"})
    assert local.public_base_url == "http://127.0.0.1:8765"


def test_modo_servidor_exige_url_https_sin_ruta(tmp_path: Path) -> None:
    for bad in (
        None,
        "http://panel.ejemplo.co",
        "https://panel.ejemplo.co/panel",
        "panel.co",
        "https://u:p@panel.ejemplo.co",
        "https://panel.ejemplo.co/?a=1",
    ):
        with pytest.raises(ValueError):
            Settings(data_dir=tmp_path, modo="servidor", url_publica=bad)
    ok = Settings(data_dir=tmp_path, modo="servidor", url_publica="https://Panel.Ejemplo.co/")
    assert ok.public_base_url == PUBLIC
    assert ok.host == SERVER_BIND_HOST


def test_hosts_y_origenes_del_servidor(tmp_path: Path) -> None:
    s = Settings(
        data_dir=tmp_path,
        modo="servidor",
        url_publica=PUBLIC,
        hosts_extra="healthcheck.railway.app, API.ejemplo.co",
    )
    assert s.allowed_hosts == frozenset(
        {"panel.ejemplo.co", "healthcheck.railway.app", "api.ejemplo.co"}
    )
    assert s.allowed_origins == frozenset({PUBLIC})


def test_la_clave_maestra_solo_se_admite_del_entorno_en_modo_servidor(tmp_path: Path) -> None:
    clave = generate_master_key()
    env = {"PERCHAS_MODO": "servidor", MASTER_KEY_ENV: clave}
    assert server_mode_requested(env)
    ensure_no_secrets_in_config(env, env_files=[], allowed_env=(MASTER_KEY_ENV,))
    with pytest.raises(SystemExit):  # sin permiso explícito (modo local) se rechaza
        ensure_no_secrets_in_config(env, env_files=[])
    dotenv = tmp_path / ".env"
    dotenv.write_text(f"{MASTER_KEY_ENV}={clave}\n", encoding="utf-8")
    with pytest.raises(SystemExit):  # nunca desde un .env
        ensure_no_secrets_in_config({}, env_files=[dotenv], allowed_env=(MASTER_KEY_ENV,))
    with pytest.raises(SystemExit):  # otros secretos siguen prohibidos
        ensure_no_secrets_in_config(
            {**env, "PERCHAS_API_KEY": "x"}, env_files=[], allowed_env=(MASTER_KEY_ENV,)
        )


# ------------------------------------------------------------------ secretos cifrados
def test_clave_maestra_se_valida_y_se_retira_del_entorno() -> None:
    clave = generate_master_key()
    env = {MASTER_KEY_ENV: clave}
    assert load_master_key(env) == parse_master_key(clave)
    assert MASTER_KEY_ENV not in env  # FFmpeg y otros procesos hijos no la heredan
    with pytest.raises(SystemExit):
        load_master_key({})
    with pytest.raises(SystemExit):
        parse_master_key("corta")


def test_archivo_cifrado_guarda_y_no_deja_texto_plano(tmp_path: Path) -> None:
    master = parse_master_key(generate_master_key())
    path = tmp_path / "secretos.bin"
    store = EncryptedFileSecretStore(path, derive_key(master, "plataforma"))
    assert store.get("composio.api_key") is None
    store.set("composio.api_key", "FAKE-valor-secreto")
    assert b"FAKE-valor-secreto" not in path.read_bytes()
    otra = EncryptedFileSecretStore(path, derive_key(master, "plataforma"))
    assert otra.get("composio.api_key") == "FAKE-valor-secreto"
    assert otra.exists("composio.api_key")
    otra.delete("composio.api_key")
    otra.delete("no-existe")
    assert store.get("composio.api_key") is None
    assert "FAKE" not in repr(store)


def test_otra_clave_o_archivo_alterado_no_se_leen(tmp_path: Path) -> None:
    master = parse_master_key(generate_master_key())
    path = tmp_path / "secretos.bin"
    EncryptedFileSecretStore(path, derive_key(master, "cliente-2")).set("a", "FAKE-1")
    with pytest.raises(SecretStoreError):  # la subclave de otro cliente no sirve
        EncryptedFileSecretStore(path, derive_key(master, "cliente-3")).get("a")
    data = bytearray(path.read_bytes())
    data[-5] ^= 1
    path.write_bytes(bytes(data))
    with pytest.raises(SecretStoreError):
        EncryptedFileSecretStore(path, derive_key(master, "cliente-2")).get("a")


def test_cada_cliente_su_archivo_y_hereda_solo_lo_permitido(server_settings: Settings) -> None:
    master = parse_master_key(generate_master_key())
    plataforma = platform_secret_store(server_settings, master)
    plataforma.set(SECRET_CLIENT_ID, "id-app")
    plataforma.set("composio.api_key", "FAKE-perchas")
    tienda = client_secret_store(server_settings, master, 2, plataforma)
    assert tienda.get(SECRET_CLIENT_ID) == "id-app"
    assert tienda.get("composio.api_key") is None
    tienda.set("composio.api_key", "FAKE-tienda")
    assert plataforma.get("composio.api_key") == "FAKE-perchas"
    assert (server_settings.data_dir / "clientes" / "2" / "secretos.bin").exists()


def test_herramienta_de_clave_maestra() -> None:
    lineas: list[str] = []
    assert clave_maestra.run(lineas.append) == 0
    nombre, _, valor = lineas[-1].partition("=")
    assert nombre == MASTER_KEY_ENV
    assert len(parse_master_key(valor)) == 32


# ------------------------------------------------------------------ app detrás del proxy
def test_app_en_servidor_solo_acepta_la_url_publica_y_usa_cookies_secure(
    server_settings: Settings,
) -> None:
    store = InMemorySecretStore()
    store.set(SECRET_CLIENT_ID, "123-abc.apps.googleusercontent.com")
    store.set(SECRET_CLIENT_SECRET, "FAKE-secreto-cliente")
    app = create_app(server_settings, bootstrap_sink=lambda _t: None, secret_store=store)
    with TestClient(app, base_url=PUBLIC) as web:
        salud = web.get("/api/health")
        assert salud.status_code == 200
        assert salud.headers["strict-transport-security"].startswith("max-age=")
        # Otro Host (DNS-rebinding o IP directa) se rechaza.
        assert web.get("/api/health", headers={"Host": "127.0.0.1:8080"}).status_code == 421
        start = web.get("/api/auth/google/start", follow_redirects=False)
        assert start.status_code == 303
        query = parse_qs(urlparse(start.headers["location"]).query)
        assert query["redirect_uri"] == [f"{PUBLIC}/api/auth/google/callback"]
        assert "secure" in start.headers["set-cookie"].lower()
    runtime = install_google(app, secret_store=store, settings=server_settings)
    assert runtime.redirect_uri == f"{PUBLIC}/api/oauth/google/callback"


def test_arranque_en_modo_servidor_confia_en_el_proxy_y_cifra_los_secretos(
    server_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    import socket

    import uvicorn

    from app.server import run as server_run
    from app.server.secrets import EncryptedFileSecretStore as Cifrado
    from app.tenancy.host import TenantHost

    visto: dict[str, object] = {}
    monkeypatch.setenv(MASTER_KEY_ENV, generate_master_key())
    monkeypatch.setattr(server_run, "bind_server_socket", lambda host, port: socket.socket())

    def fake_run(self: uvicorn.Server, sockets: list[socket.socket]) -> None:
        visto["config"] = self.config
        for s in sockets:
            s.close()

    monkeypatch.setattr(uvicorn.Server, "run", fake_run)
    server_run.run_server(server_settings)
    config = visto["config"]
    assert isinstance(config, uvicorn.Config)
    assert config.proxy_headers is True
    assert config.host == SERVER_BIND_HOST and config.port == 8080
    assert isinstance(config.app, TenantHost)
    assert isinstance(config.app.platform.state.secret_store, Cifrado)
    import os

    assert MASTER_KEY_ENV not in os.environ  # retirada del entorno al leerla


def test_clave_maestra_desde_archivo_secreto(tmp_path: Path) -> None:
    from app.server.secrets import MASTER_KEY_FILE_ENV

    clave = generate_master_key()
    archivo = tmp_path / "clave"
    archivo.write_text(clave + "\n", encoding="ascii")
    env = {MASTER_KEY_FILE_ENV: str(archivo)}
    assert load_master_key(env) == parse_master_key(clave)
    assert MASTER_KEY_FILE_ENV not in env
    with pytest.raises(SystemExit):
        load_master_key({MASTER_KEY_FILE_ENV: str(tmp_path / "no-existe")})


def test_en_servidor_las_cookies_son_secure_aunque_llegue_por_http(
    server_settings: Settings,
) -> None:
    store = InMemorySecretStore()
    store.set(SECRET_CLIENT_ID, "123-abc.apps.googleusercontent.com")
    store.set(SECRET_CLIENT_SECRET, "FAKE-secreto-cliente")
    app = create_app(server_settings, bootstrap_sink=lambda _t: None, secret_store=store)
    # Sin X-Forwarded-Proto el esquema visto es http: la cookie igual debe ser Secure.
    with TestClient(app, base_url="http://panel.ejemplo.co") as web:
        start = web.get("/api/auth/google/start", follow_redirects=False)
        assert start.status_code == 303
        assert "secure" in start.headers["set-cookie"].lower()
