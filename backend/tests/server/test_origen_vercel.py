"""M-2 (secreto de origen Vercel -> Railway), M-1 (token de arranque por IP) y B-2 (fuentes)."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.auth import login_page
from app.core.clock import FixedClock
from app.core.config import (
    MASTER_KEY_ENV,
    ORIGIN_SECRET_ENV,
    Settings,
    ensure_no_secrets_in_config,
    get_settings,
)
from app.core.logging import redact_text
from app.core.secrets import InMemorySecretStore
from app.core.session import BootstrapTokenStore
from app.main import create_app

PUBLIC = "https://panel.ejemplo.co"


def _clock() -> FixedClock:
    return FixedClock(datetime(2026, 12, 21, 12, 0, tzinfo=UTC))


SECRETO = "s" * 20 + "-secreto-de-origen-de-prueba-0123456789"
CABECERA = {"x-origin-secret": SECRETO}


def _server(tmp_path: Path, **extra: Any) -> Settings:
    return Settings(
        data_dir=tmp_path / "datos", port=8080, modo="servidor", url_publica=PUBLIC, **extra
    )


# ------------------------------------------------------------------ configuración
def test_local_ignora_el_secreto_de_origen(tmp_path: Path) -> None:
    local = Settings(data_dir=tmp_path, port=8765, origin_secret=SecretStr(SECRETO))
    assert local.origin_secret_value is None
    # En el equipo local la variable sigue prohibida en el entorno (F1-08).
    with pytest.raises(SystemExit):
        ensure_no_secrets_in_config({ORIGIN_SECRET_ENV: SECRETO}, env_files=[])


def test_servidor_admite_el_secreto_solo_del_entorno(tmp_path: Path) -> None:
    env = {"PERCHAS_MODO": "servidor", ORIGIN_SECRET_ENV: SECRETO}
    ensure_no_secrets_in_config(env, env_files=[], allowed_env=(MASTER_KEY_ENV, ORIGIN_SECRET_ENV))
    dotenv = tmp_path / ".env"
    dotenv.write_text(f"{ORIGIN_SECRET_ENV}={SECRETO}\n", encoding="utf-8")
    with pytest.raises(SystemExit):  # nunca desde un .env
        ensure_no_secrets_in_config(
            {}, env_files=[dotenv], allowed_env=(MASTER_KEY_ENV, ORIGIN_SECRET_ENV)
        )


def test_secreto_corto_se_rechaza_sin_mostrar_el_valor(tmp_path: Path) -> None:
    corto = "corto-pero-secreto-123"
    with pytest.raises(ValueError) as exc:
        _server(tmp_path, origin_secret=corto)
    assert corto not in str(exc.value)
    assert "32" in str(exc.value)


def test_obligatorio_si_se_pide_y_opcional_si_no(tmp_path: Path) -> None:
    assert _server(tmp_path).origin_secret_value is None
    with pytest.raises(ValueError):
        _server(tmp_path, requiere_origen_vercel=True)
    activo = _server(tmp_path, requiere_origen_vercel=True, origin_secret=f"  {SECRETO} ")
    assert activo.origin_secret_value == SECRETO
    assert SECRETO not in repr(activo)
    assert SECRETO not in redact_text(f"cabecera={SECRETO}")


def test_get_settings_lee_y_retira_el_secreto_del_entorno(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)  # sin .env alrededor
    monkeypatch.setenv("PERCHAS_MODO", "servidor")
    monkeypatch.setenv("PERCHAS_URL_PUBLICA", PUBLIC)
    monkeypatch.setenv("PERCHAS_DATA_DIR", str(tmp_path / "datos"))
    monkeypatch.setenv(ORIGIN_SECRET_ENV, SECRETO)
    monkeypatch.setattr("app.core.config._default_env_files", lambda: [])
    get_settings.cache_clear()
    try:
        settings = get_settings()
        assert settings.origin_secret_value == SECRETO
        import os

        assert ORIGIN_SECRET_ENV not in os.environ  # FFmpeg y otros hijos no lo heredan
    finally:
        get_settings.cache_clear()


# ------------------------------------------------------------------ middleware
def test_con_secreto_toda_peticion_sin_cabecera_da_403(tmp_path: Path) -> None:
    settings = _server(tmp_path, origin_secret=SECRETO)
    app = create_app(settings, bootstrap_sink=lambda _t: None, secret_store=InMemorySecretStore())
    with TestClient(app, base_url=PUBLIC) as web:
        for ruta in ("/api/auth/me", "/login", "/bootstrap?t=x", "/auth/login.css", "/"):
            r = web.get(ruta, follow_redirects=False)
            assert r.status_code == 403, ruta
            assert r.json() == {"error": {"code": "prohibido", "message": "Acceso no permitido."}}
            assert SECRETO not in r.text
        malo = web.get("/login", headers={"x-origin-secret": SECRETO + "x"})
        assert malo.status_code == 403
        doble = web.get(
            "/login", headers=[("x-origin-secret", SECRETO), ("x-origin-secret", SECRETO)]
        )
        assert doble.status_code == 403
        escritura = web.post(
            "/api/admin/clientes", json={}, headers={"Origin": PUBLIC}, follow_redirects=False
        )
        assert escritura.status_code == 403
        # Con el secreto correcto, la petición sigue su camino normal.
        assert web.get("/login", headers=CABECERA).status_code == 200
        assert web.get("/api/auth/me", headers=CABECERA).status_code == 401


def test_salud_exenta_para_el_chequeo_de_railway(tmp_path: Path) -> None:
    settings = _server(tmp_path, origin_secret=SECRETO, hosts_extra="healthcheck.railway.app")
    app = create_app(settings, bootstrap_sink=lambda _t: None, secret_store=InMemorySecretStore())
    with TestClient(app, base_url="https://healthcheck.railway.app") as web:
        assert web.get("/api/health").status_code == 200
        assert web.head("/api/health").status_code in (200, 405)
        assert web.post("/api/health", headers={"Origin": PUBLIC}).status_code == 403
        assert web.get("/api/health/detalle").status_code == 403


def test_la_aplicacion_no_ve_la_cabecera_del_secreto(tmp_path: Path) -> None:
    from starlette.types import Message, Receive, Scope, Send

    from app.core.security import SecurityMiddleware

    vistos: list[list[tuple[bytes, bytes]]] = []

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return
        vistos.append(list(scope["headers"]))
        start: Message = {"type": "http.response.start", "status": 200, "headers": []}
        await send(start)
        await send({"type": "http.response.body", "body": b"ok"})

    mw = SecurityMiddleware(
        app,
        allowed_hosts=["panel.ejemplo.co"],
        allowed_origins=[PUBLIC],
        csrf_token="x",
        origin_secret=SECRETO,
    )
    web = TestClient(mw, base_url=PUBLIC)  # sin «with»: no hace falta el ciclo de vida
    assert web.get("/cualquiera", headers=CABECERA).status_code == 200
    assert vistos and all(k != b"x-origin-secret" for k, _ in vistos[0])


def test_sin_secreto_el_servidor_avisa_y_funciona_como_antes(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    settings = _server(tmp_path)
    app = create_app(settings, bootstrap_sink=lambda _t: None, secret_store=InMemorySecretStore())
    with caplog.at_level(logging.WARNING), TestClient(app, base_url=PUBLIC) as web:
        assert web.get("/login").status_code == 200
    assert any(ORIGIN_SECRET_ENV in r.getMessage() for r in caplog.records)


def test_modo_local_identico_sin_comprobacion_de_origen(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "datos", port=8765)
    app = create_app(settings, bootstrap_sink=lambda _t: None, secret_store=InMemorySecretStore())
    with TestClient(app, base_url="http://127.0.0.1:8765") as web:
        assert web.get("/login").status_code == 200
        assert web.get("/api/health").status_code == 200


# ------------------------------------------------------------------ M-1: token por IP
def test_local_conserva_el_quemado_global_tras_5_fallos() -> None:
    store = BootstrapTokenStore(_clock())
    token = store.issue()
    for _ in range(5):
        assert not store.redeem("malo", "10.0.0.1")
    assert not store.redeem(token, "10.0.0.2")  # quemado para todos (comportamiento previo)


def test_servidor_cuenta_fallos_por_ip_y_no_quema_el_token() -> None:
    store = BootstrapTokenStore(_clock(), per_client=True)
    token = store.issue()
    for _ in range(10):
        assert not store.redeem("malo", "203.0.113.9")
    assert not store.redeem(token, "203.0.113.9")  # el atacante queda bloqueado
    assert store.redeem(token, "198.51.100.7")  # el dueño sigue pudiendo entrar
    assert not store.redeem(token, "198.51.100.7")  # y sigue siendo de un solo uso


def test_servidor_quema_el_token_ante_ataque_distribuido() -> None:
    store = BootstrapTokenStore(_clock(), per_client=True, max_failing_clients=3)
    token = store.issue()
    for i in range(4):
        assert not store.redeem("malo", f"10.0.0.{i}")
    assert not store.redeem(token, "198.51.100.7")


def test_servidor_respeta_la_caducidad() -> None:
    clock = _clock()
    store = BootstrapTokenStore(clock, per_client=True)
    token = store.issue()
    clock.advance(timedelta(seconds=121))
    assert not store.redeem(token, "198.51.100.7")


def test_bootstrap_http_en_servidor_no_se_quema_por_otra_ip(tmp_path: Path) -> None:
    tokens: list[str] = []
    settings = _server(tmp_path)
    app = create_app(settings, bootstrap_sink=tokens.append, secret_store=InMemorySecretStore())
    with TestClient(app, base_url=PUBLIC) as web:
        for _ in range(6):
            r = web.get(
                "/bootstrap?t=malo",
                headers={"X-Forwarded-For": "203.0.113.9"},
                follow_redirects=False,
            )
            assert r.status_code == 401
    # TestClient no aplica X-Forwarded-For (no hay ProxyHeadersMiddleware): la prueba de IPs
    # distintas está en las pruebas del almacén. Aquí: el canje desde el mismo cliente HTTP
    # queda bloqueado tras sus 5 fallos, sin tocar el token para otros clientes.
    store: BootstrapTokenStore = app.state.bootstrap
    assert store.redeem(tokens[0], "198.51.100.7")


# ------------------------------------------------------------------ B-2: fuentes en memoria
def test_fuentes_del_login_se_leen_una_sola_vez(monkeypatch: pytest.MonkeyPatch) -> None:
    login_page._read_login_font.cache_clear()
    lecturas: list[str] = []
    original = Path.read_bytes

    def contar(self: Path) -> bytes:
        lecturas.append(self.name)
        return original(self)

    monkeypatch.setattr(Path, "read_bytes", contar)
    nombre = sorted(login_page.LOGIN_FONT_FILES)[0]
    primera = login_page.login_font(nombre)
    segunda = login_page.login_font(nombre)
    assert primera is not None and primera == segunda
    assert lecturas.count(nombre) == 1
    assert login_page.login_font("../secretos.bin") is None
    login_page._read_login_font.cache_clear()
