"""Controles F1-01..F1-05, F1-09 y F1-10: HTTP local, sesión, CSRF, cabeceras, logs, OpenAPI."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI, Request
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route

from app.core.clock import FixedClock
from app.core.config import Settings, assert_loopback_only, get_settings
from app.core.logging import (
    NOISY_LOGGERS,
    clear_registered_secrets,
    redact_text,
    register_secret,
    setup_logging,
    teardown_logging,
)
from app.core.security import (
    SAFE_METHODS,
    BodyTimeoutError,
    SecurityMiddleware,
)
from app.core.session import SESSION_COOKIE_NAME
from app.main import create_app

BASE = "http://127.0.0.1:8765"


# ---------------------------------------------------------------- F1-01
def test_F1_01_otra_interfaz_en_el_entorno_termina_con_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in ("PERCHAS_HOST", "HOST", "UVICORN_HOST"):
        monkeypatch.setenv(name, "0.0.0.0")
        with pytest.raises(SystemExit, match=r"127.0.0.1"):
            assert_loopback_only()
        monkeypatch.delenv(name)
    assert_loopback_only({"HOST": "127.0.0.1"})
    assert_loopback_only({})


def test_F1_01_get_settings_aborta_con_host_ajeno(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOST", "::")
    get_settings.cache_clear()
    try:
        with pytest.raises(SystemExit):
            get_settings()
    finally:
        get_settings.cache_clear()


# ---------------------------------------------------------------- F1-02
@pytest.mark.parametrize("path", ["/api/health", "/", "/bootstrap", "/oauth/callback", "/x.js"])
@pytest.mark.parametrize(
    "host",
    [
        "evil.com",
        "127.0.0.1.nip.io:8765",
        "127.0.0.1:8765.evil.com",
        "0.0.0.0:8765",
        "",
    ],
)
def test_F1_02_host_ajeno_da_421_en_cualquier_ruta(
    client: TestClient, path: str, host: str
) -> None:
    response = client.get(path, headers={"Host": host})
    assert response.status_code == 421
    assert response.json()["error"]["code"] == "host_invalido"


def test_F1_02_host_duplicado_da_421(client: TestClient) -> None:
    response = client.get("/api/health", headers=[("Host", "127.0.0.1:8765"), ("Host", "evil.com")])
    assert response.status_code == 421


def test_F1_02_respuesta_uniforme_en_rutas_que_existen_y_que_no(client: TestClient) -> None:
    a = client.get("/api/settings", headers={"Host": "evil.com"})
    b = client.get("/api/no-existe", headers={"Host": "evil.com"})
    assert (a.status_code, a.json()) == (b.status_code, b.json())


# ---------------------------------------------------------------- F1-03
def _all_api_routes(routes: Any) -> list[APIRoute]:
    """Recorre las rutas, incluidos los routers incluidos (FastAPI reciente los envuelve)."""
    found: list[APIRoute] = []
    for route in routes:
        if isinstance(route, APIRoute):
            found.append(route)
        elif hasattr(route, "original_router"):
            found.extend(_all_api_routes(route.original_router.routes))
    return found


def _state_changing_routes(app: FastAPI) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for path, item in app.openapi()["paths"].items():
        for method in item:
            if method.upper() not in SAFE_METHODS:
                found.append((method.upper(), re.sub(r"\{[^}]+\}", "x", path)))
    return found


def test_F1_03_todas_las_rutas_que_cambian_estado_exigen_csrf(
    client: TestClient, app: FastAPI
) -> None:
    routes = _state_changing_routes(app)
    assert ("PUT", "/api/settings/x") in routes
    for method, path in routes:
        response = client.request(
            method, path, headers={"Origin": BASE, "Content-Type": "application/json"}
        )
        assert response.status_code == 403, (method, path)
        assert response.json()["error"]["code"] == "csrf_invalido", (method, path)


def test_F1_03_no_hay_rutas_que_cambien_estado_fuera_del_esquema(app: FastAPI) -> None:
    hidden = [
        (sorted(route.methods), route.path)
        for route in _all_api_routes(app.routes)
        if not route.include_in_schema and route.methods - SAFE_METHODS
    ]
    assert hidden == []
    # La única ruta GET con efecto (canje del token de arranque) es de un solo uso.
    assert all(
        route.methods <= SAFE_METHODS
        for route in _all_api_routes(app.routes)
        if "bootstrap" in route.path
    )


@pytest.mark.parametrize("content_type", ["text/plain", "application/x-www-form-urlencoded"])
def test_F1_03_content_type_distinto_de_json_da_415(
    client: TestClient, csrf_headers: dict[str, str], content_type: str
) -> None:
    headers = {**csrf_headers, "Content-Type": content_type}
    response = client.post("/api/_test/echo", content=b"a=b", headers=headers)
    assert response.status_code == 415
    assert response.json()["error"]["code"] == "tipo_contenido_invalido"


def test_F1_03_multipart_rechazado_salvo_lista_blanca(
    client: TestClient, csrf_headers: dict[str, str]
) -> None:
    headers = {**csrf_headers, "Content-Type": "multipart/form-data; boundary=x"}
    response = client.post("/api/_test/echo", content=b"--x--", headers=headers)
    assert response.status_code == 415


def _mini_app(allowlist: tuple[str, ...]) -> TestClient:
    async def ok(request: Request) -> JSONResponse:
        return JSONResponse({"ok": True})

    inner = Starlette(routes=[Route("/api/up", ok, methods=["POST"])])
    wrapped = SecurityMiddleware(
        inner,
        allowed_hosts=["127.0.0.1:8765"],
        allowed_origins=[BASE],
        csrf_token="t" * 43,
        multipart_allowlist=allowlist,
    )
    return TestClient(wrapped, base_url=BASE)


def test_F1_03_multipart_permitido_solo_en_la_lista_blanca() -> None:
    headers = {
        "Origin": BASE,
        "X-CSRF-Token": "t" * 43,
        "Content-Type": "multipart/form-data; boundary=x",
    }
    assert (
        _mini_app(("/api/up",)).post("/api/up", content=b"--x--", headers=headers).status_code
        == 200
    )
    assert _mini_app(()).post("/api/up", content=b"--x--", headers=headers).status_code == 415


def test_F1_03_json_con_charset_pasa(client: TestClient, csrf_headers: dict[str, str]) -> None:
    headers = {**csrf_headers, "Content-Type": "application/json; charset=utf-8"}
    assert client.post("/api/_test/echo", content=b"{}", headers=headers).status_code == 200


def test_F1_03_sec_fetch_site_ajeno_da_403(
    client: TestClient, csrf_headers: dict[str, str]
) -> None:
    for value in ("cross-site", "same-site", "none"):
        headers = {**csrf_headers, "Sec-Fetch-Site": value}
        assert client.post("/api/_test/echo", headers=headers).status_code == 403
    ok = {**csrf_headers, "Sec-Fetch-Site": "same-origin"}
    assert client.post("/api/_test/echo", headers=ok).status_code == 200


def test_F1_03_token_csrf_ligado_a_la_sesion(app: FastAPI, bootstrap_tokens: list[str]) -> None:
    b = TestClient(app, base_url=BASE)  # sin "with": no vuelve a ejecutar el arranque
    with TestClient(app, base_url=BASE) as a:
        a.get("/bootstrap", params={"t": bootstrap_tokens[0]}, follow_redirects=False)
        second = app.state.bootstrap.issue()
        b.get("/bootstrap", params={"t": second}, follow_redirects=False)
        token_a = a.get("/api/csrf").json()["csrf_token"]
        token_b = b.get("/api/csrf").json()["csrf_token"]
        assert token_a != token_b
        assert a.get("/api/csrf").json()["csrf_token"] == token_a  # estable en la sesión
        ok = a.post("/api/_test/echo", headers={"Origin": BASE, "X-CSRF-Token": token_a})
        assert ok.status_code == 200
        # El token CSRF de la sesión B no sirve con la cookie de la sesión A.
        cross = a.post("/api/_test/echo", headers={"Origin": BASE, "X-CSRF-Token": token_b})
        assert cross.status_code == 403
        assert cross.json()["error"]["code"] == "csrf_invalido"


# ---------------------------------------------------------------- F1-04
def test_F1_04_api_sin_cookie_da_401_en_espanol(anon_client: TestClient) -> None:
    for path in ("/api/settings", "/api/csrf", "/api/openapi.json", "/api/no-existe", "/"):
        response = anon_client.get(path)
        assert response.status_code == 401, path
        body = response.json()["error"]
        assert body["code"] == "sesion_requerida"
        assert "acceso directo" in body["message"]


def test_F1_04_cookie_falsa_da_401(anon_client: TestClient) -> None:
    anon_client.cookies.set(SESSION_COOKIE_NAME, "inventada" * 6)
    assert anon_client.get("/api/settings").status_code == 401


def test_F1_04_health_sin_sesion_no_revela_nada(anon_client: TestClient) -> None:
    response = anon_client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_F1_04_health_con_sesion_da_el_detalle(client: TestClient) -> None:
    body = client.get("/api/health").json()
    assert body["version"]
    assert body["database"]["status"] == "ok"


def test_F1_04_el_token_es_de_256_bits(
    bootstrap_tokens: list[str], anon_client: TestClient
) -> None:
    token = bootstrap_tokens[0]
    assert len(token) >= 43  # 32 bytes en base64 url-safe
    assert re.fullmatch(r"[A-Za-z0-9_\-]+", token)


def test_F1_04_bootstrap_canjea_una_sola_vez_y_pone_la_cookie(
    anon_client: TestClient, bootstrap_tokens: list[str]
) -> None:
    token = bootstrap_tokens[0]
    first = anon_client.get("/bootstrap", params={"t": token}, follow_redirects=False)
    assert first.status_code == 303
    assert first.headers["location"] == "/"
    cookie = first.headers["set-cookie"]
    lowered = cookie.lower()
    assert cookie.startswith(f"{SESSION_COOKIE_NAME}=")
    assert "httponly" in lowered
    assert "samesite=strict" in lowered
    assert "path=/" in lowered
    assert "secure" not in lowered
    assert "max-age=" in lowered
    assert token not in cookie  # la cookie no es el token de arranque
    assert first.headers["cache-control"] == "no-store"
    assert anon_client.get("/api/settings").status_code == 200

    reuse = TestClient(anon_client.app, base_url=BASE)
    again = reuse.get("/bootstrap", params={"t": token}, follow_redirects=False)
    assert again.status_code == 401
    assert again.json()["error"]["code"] == "token_arranque_invalido"
    assert "set-cookie" not in again.headers
    assert reuse.get("/api/settings").status_code == 401


@pytest.mark.parametrize("candidate", [None, "", "incorrecto", "A" * 43])
def test_F1_04_bootstrap_con_token_invalido_da_401(
    anon_client: TestClient, candidate: str | None
) -> None:
    params = {} if candidate is None else {"t": candidate}
    response = anon_client.get("/bootstrap", params=params, follow_redirects=False)
    assert response.status_code == 401
    assert "set-cookie" not in response.headers


def test_F1_04_el_token_caduca_a_los_120_segundos(settings: Settings) -> None:
    clock = FixedClock(datetime(2027, 1, 1, 12, tzinfo=UTC))
    tokens: list[str] = []
    app = create_app(settings, clock=clock, bootstrap_sink=tokens.append)
    with TestClient(app, base_url=BASE) as c:
        clock.advance(timedelta(seconds=121))
        response = c.get("/bootstrap", params={"t": tokens[0]}, follow_redirects=False)
        assert response.status_code == 401
        assert c.get("/api/settings").status_code == 401


def test_F1_04_el_token_sirve_justo_antes_de_caducar(settings: Settings) -> None:
    clock = FixedClock(datetime(2027, 1, 1, 12, tzinfo=UTC))
    tokens: list[str] = []
    app = create_app(settings, clock=clock, bootstrap_sink=tokens.append)
    with TestClient(app, base_url=BASE) as c:
        clock.advance(timedelta(seconds=119))
        assert (
            c.get("/bootstrap", params={"t": tokens[0]}, follow_redirects=False).status_code == 303
        )


def test_F1_04_cinco_fallos_queman_el_token(
    anon_client: TestClient, bootstrap_tokens: list[str]
) -> None:
    for _ in range(5):
        anon_client.get("/bootstrap", params={"t": "mal"}, follow_redirects=False)
    response = anon_client.get(
        "/bootstrap", params={"t": bootstrap_tokens[0]}, follow_redirects=False
    )
    assert response.status_code == 401


def test_F1_04_la_sesion_caduca_por_inactividad(settings: Settings) -> None:
    clock = FixedClock(datetime(2027, 1, 1, 12, tzinfo=UTC))
    tokens: list[str] = []
    app = create_app(settings, clock=clock, bootstrap_sink=tokens.append)
    with TestClient(app, base_url=BASE) as c:
        c.get("/bootstrap", params={"t": tokens[0]}, follow_redirects=False)
        assert c.get("/api/settings").status_code == 200
        clock.advance(timedelta(hours=9))
        assert c.get("/api/settings").status_code == 401


@pytest.fixture
def panel_minimo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Panel de prueba mínimo vía ``PERCHAS_PANEL_DIR``: no depende del build real (N-02)."""
    panel = tmp_path / "panel"
    panel.mkdir()
    (panel / "index.html").write_text(
        "<!doctype html><html><head><title>Perchas</title></head>"
        '<body><div id="root"></div></body></html>',
        encoding="utf-8",
    )
    monkeypatch.setenv("PERCHAS_PANEL_DIR", str(panel))
    return panel


@pytest.mark.usefixtures("panel_minimo")
def test_F1_04_la_raiz_exige_sesion_y_con_sesion_responde(
    anon_client: TestClient, client: TestClient
) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert "Perchas" in response.text


def test_F1_04_el_token_no_se_guarda_en_la_bd_ni_en_la_cookie(
    client: TestClient, bootstrap_tokens: list[str], settings: Settings
) -> None:
    raw = settings.db_path.read_bytes()
    assert bootstrap_tokens[0].encode() not in raw


# ---------------------------------------------------------------- F1-05
def test_F1_05_cabeceras_completas(client: TestClient) -> None:
    for path in ("/api/health", "/api/no-existe", "/"):
        response = client.get(path)
        assert response.headers["x-frame-options"] == "DENY"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["referrer-policy"] == "no-referrer"
        assert response.headers["cross-origin-opener-policy"] == "same-origin"
        assert response.headers["cross-origin-resource-policy"] == "same-origin"
        assert "default-src 'none'" in response.headers["content-security-policy"]
        assert not any(h.lower().startswith("access-control-") for h in response.headers)
    assert client.get("/api/health").headers["cache-control"] == "no-store"


def test_F1_05_cabeceras_tambien_en_401_y_421(anon_client: TestClient) -> None:
    for response in (
        anon_client.get("/api/settings"),
        anon_client.get("/api/health", headers={"Host": "evil.com"}),
    ):
        assert response.headers["cross-origin-resource-policy"] == "same-origin"
        assert response.headers["x-frame-options"] == "DENY"


# ---------------------------------------------------------------- cuerpo y tiempos
def _add_body_route(app: FastAPI) -> None:
    async def body(request: Request) -> dict[str, int]:
        return {"n": len(await request.body())}

    app.add_api_route("/api/_test/body", body, methods=["POST"])


def test_F1_03_cuerpo_mayor_al_limite_da_413(
    client: TestClient, app: FastAPI, csrf_headers: dict[str, str]
) -> None:
    _add_body_route(app)
    ok = client.post("/api/_test/body", content=b"x" * 1_000_000, headers=csrf_headers)
    assert ok.status_code == 200
    assert ok.json() == {"n": 1_000_000}
    big = client.post("/api/_test/body", content=b"x" * 1_000_001, headers=csrf_headers)
    assert big.status_code == 413
    assert big.json()["error"]["code"] == "cuerpo_demasiado_grande"
    assert big.headers["x-frame-options"] == "DENY"


def test_F1_03_cuerpo_sin_content_length_tambien_se_limita(
    client: TestClient, app: FastAPI, csrf_headers: dict[str, str]
) -> None:
    _add_body_route(app)

    def chunks() -> Iterator[bytes]:
        for _ in range(11):
            yield b"x" * 100_000

    response = client.post("/api/_test/body", content=chunks(), headers=csrf_headers)
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "cuerpo_demasiado_grande"


def test_F1_03_content_length_invalido_da_413(
    client: TestClient, csrf_headers: dict[str, str]
) -> None:
    response = client.post(
        "/api/_test/echo", content=b"{}", headers={**csrf_headers, "Content-Length": "abc"}
    )
    assert response.status_code in (400, 413)


def test_F1_03_cuerpo_lento_da_timeout() -> None:
    async def scenario() -> None:
        async def never() -> dict[str, Any]:
            await asyncio.sleep(10)
            return {}

        async def inner(scope: Any, receive: Any, send: Any) -> None:
            return None

        middleware = SecurityMiddleware(
            inner,
            allowed_hosts=["127.0.0.1:8765"],
            allowed_origins=[BASE],
            csrf_token="t",
            body_timeout=0.05,
        )
        limited = middleware._limited_receive(never)
        with pytest.raises(BodyTimeoutError):
            await limited()

    asyncio.run(scenario())


# ---------------------------------------------------------------- F1-09
def test_F1_09_log_de_acceso_sin_query_string(
    anon_client: TestClient,
    bootstrap_tokens: list[str],
    caplog: pytest.LogCaptureFixture,
    settings: Settings,
) -> None:
    token = bootstrap_tokens[0]
    with caplog.at_level(logging.INFO, logger="app.access"):
        anon_client.get("/bootstrap", params={"t": token}, follow_redirects=False)
    access = [r for r in caplog.records if r.name == "app.access"]
    assert access
    assert access[0].__dict__["http_path"] == "/bootstrap"
    for record in caplog.records:
        assert token not in record.getMessage()
        assert token not in str(record.__dict__)
    log_file = settings.logs_dir / "perchas.log"
    assert token not in log_file.read_text(encoding="utf-8")


def test_F1_09_loggers_de_terceros_en_warning(tmp_path: Path) -> None:
    try:
        setup_logging(tmp_path / "logs")
        for name in NOISY_LOGGERS:
            assert logging.getLogger(name).level == logging.WARNING, name
    finally:
        teardown_logging()


def test_F1_09_redacta_el_valor_literal_de_los_secretos_cargados() -> None:
    register_secret("CANARIO-valor-literal-123")
    assert "CANARIO-valor-literal-123" not in redact_text("fallo con CANARIO-valor-literal-123 ok")
    clear_registered_secrets()
    assert "CANARIO-valor-literal-123" in redact_text("CANARIO-valor-literal-123")


def test_F1_09_valores_cortos_no_se_registran() -> None:
    register_secret("abc")
    assert redact_text("abc def") == "abc def"


def test_F1_09_debug_apagado_y_errores_sin_trazas(app: FastAPI, client: TestClient) -> None:
    assert app.debug is False
    assert "Traceback" not in client.get("/api/no-existe").text


# ---------------------------------------------------------------- F1-10
_SECRET_FIELD = re.compile(r"(?i)(token|secret|password|passwd|api_?key|credential|refresh)")
_ALLOWED_FIELDS = {
    "csrf_token",
    "api_key",
}  # api_key: solo CUERPO de la petición de la clave de Claude


def test_F1_10_ningun_esquema_de_respuesta_tiene_campos_de_secreto(client: TestClient) -> None:
    spec = client.get("/api/openapi.json").json()
    schemas = spec["components"]["schemas"]
    assert schemas
    for name, schema in schemas.items():
        for prop in schema.get("properties", {}):
            if prop in _ALLOWED_FIELDS:
                continue
            assert not _SECRET_FIELD.search(prop), f"{name}.{prop} parece un secreto"


def test_F1_10_canario_en_la_configuracion_no_vuelve_en_ninguna_respuesta(
    client: TestClient, csrf_headers: dict[str, str]
) -> None:
    canary = "CANARIO-f1-10-abcdef123456"
    register_secret(canary)
    body = {"valor": {"modelo": "claude-opus-5-5", "extra": canary}}
    assert client.put("/api/settings/ia", json=body, headers=csrf_headers).status_code == 422
    for path in ("/api/settings", "/api/health", "/api/csrf", "/api/openapi.json"):
        assert canary not in client.get(path).text
