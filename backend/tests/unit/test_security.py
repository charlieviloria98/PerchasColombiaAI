from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app

ORIGIN = "http://127.0.0.1:8765"


def test_health_ok(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["version"]
    assert body["timezone"] == "America/Bogota"
    assert body["server_time"].endswith("-05:00")
    assert body["database"]["status"] == "ok"
    assert body["database"]["journal_mode"] == "wal"


@pytest.mark.parametrize(
    "host",
    [
        "evil.com",
        "127.0.0.1.evil.com",
        "0.0.0.0",
        "127.0.0.1",
        "localhost",
        "127.0.0.1:9999",
        "evil.com:8765",
        "127.0.0.1:8765.evil.com",
        "",
    ],
)
def test_host_malicioso_da_421(client: TestClient, host: str) -> None:
    # F1-02: el modelo de amenazas pide 421 (antes 400).
    response = client.get("/api/health", headers={"Host": host})
    assert response.status_code == 421
    assert response.json()["error"]["code"] == "host_invalido"


@pytest.mark.parametrize("host", ["127.0.0.1:8765", "localhost:8765", "LOCALHOST:8765"])
def test_host_local_permitido(client: TestClient, host: str) -> None:
    assert client.get("/api/health", headers={"Host": host}).status_code == 200


def test_post_sin_origin_403(client: TestClient, csrf_token: str) -> None:
    response = client.post("/api/_test/echo", headers={"X-CSRF-Token": csrf_token})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "origen_invalido"


@pytest.mark.parametrize(
    "origin",
    [
        "http://evil.com",
        "null",
        "https://127.0.0.1:8765",
        "http://127.0.0.1:9999",
        "http://127.0.0.1:8765.evil.com",
        "http://evil@127.0.0.1:8765",
    ],
)
def test_post_origin_externo_403(client: TestClient, csrf_token: str, origin: str) -> None:
    response = client.post(
        "/api/_test/echo", headers={"Origin": origin, "X-CSRF-Token": csrf_token}
    )
    assert response.status_code == 403


def test_origin_externo_no_se_salva_con_referer_local(client: TestClient, csrf_token: str) -> None:
    response = client.post(
        "/api/_test/echo",
        headers={
            "Origin": "http://evil.com",
            "Referer": f"{ORIGIN}/x",
            "X-CSRF-Token": csrf_token,
        },
    )
    assert response.status_code == 403


def test_referer_externo_403(client: TestClient, csrf_token: str) -> None:
    response = client.post(
        "/api/_test/echo",
        headers={"Referer": "http://evil.com/127.0.0.1:8765", "X-CSRF-Token": csrf_token},
    )
    assert response.status_code == 403


def test_post_sin_token_403(client: TestClient) -> None:
    response = client.post("/api/_test/echo", headers={"Origin": ORIGIN})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_invalido"


@pytest.mark.parametrize("token", ["incorrecto", "", "x" * 43])
def test_post_token_incorrecto_403(client: TestClient, token: str) -> None:
    response = client.post("/api/_test/echo", headers={"Origin": ORIGIN, "X-CSRF-Token": token})
    assert response.status_code == 403


def test_post_correcto_pasa(client: TestClient, csrf_token: str) -> None:
    response = client.post(
        "/api/_test/echo", headers={"Origin": ORIGIN, "X-CSRF-Token": csrf_token}
    )
    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_post_correcto_con_referer_y_localhost(client: TestClient, csrf_token: str) -> None:
    response = client.post(
        "/api/_test/echo",
        headers={
            "Host": "localhost:8765",
            "Referer": "http://localhost:8765/panel",
            "X-CSRF-Token": csrf_token,
        },
    )
    assert response.status_code == 200


@pytest.mark.parametrize("method", ["PUT", "PATCH", "DELETE"])
def test_otros_metodos_que_cambian_estado(client: TestClient, csrf_token: str, method: str) -> None:
    sin_token = client.request(method, "/api/_test/echo", headers={"Origin": ORIGIN})
    assert sin_token.status_code == 403
    con_token = client.request(
        method, "/api/_test/echo", headers={"Origin": ORIGIN, "X-CSRF-Token": csrf_token}
    )
    assert con_token.status_code == 200


def test_csrf_token_estable_en_sesion_y_distinto_entre_procesos(
    client: TestClient, settings: Settings
) -> None:
    first = client.get("/api/csrf").json()["csrf_token"]
    assert client.get("/api/csrf").json()["csrf_token"] == first
    assert len(first) >= 32
    assert create_app(settings).state.csrf_token != first


def test_cabeceras_de_seguridad(client: TestClient) -> None:
    response = client.get("/api/health")
    csp = response.headers["content-security-policy"]
    assert "default-src 'self'" in csp
    assert "frame-ancestors 'none'" in csp
    assert "object-src 'none'" in csp
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["cache-control"] == "no-store"


def test_cabeceras_tambien_en_errores(client: TestClient) -> None:
    for response in (
        client.get("/api/no-existe"),
        client.get("/api/health", headers={"Host": "evil.com"}),
        client.post("/api/_test/echo"),
    ):
        assert response.headers["x-frame-options"] == "DENY"
        assert response.headers["cache-control"] == "no-store"


def test_sin_cors(client: TestClient, app: FastAPI) -> None:
    response = client.get("/api/health", headers={"Origin": "http://evil.com"})
    assert "access-control-allow-origin" not in response.headers
    preflight = client.options(
        "/api/health",
        headers={"Origin": "http://evil.com", "Access-Control-Request-Method": "GET"},
    )
    assert "access-control-allow-origin" not in preflight.headers
    assert not any("CORS" in repr(m.cls) for m in app.user_middleware)


def test_error_404_en_espanol_sin_trazas(client: TestClient) -> None:
    response = client.get("/api/no-existe")
    assert response.status_code == 404
    assert response.json() == {
        "error": {"code": "no_encontrado", "message": "No se encontró el recurso solicitado."}
    }


def test_error_500_no_expone_trazas(settings: Settings) -> None:
    tokens: list[str] = []
    application = create_app(settings, bootstrap_sink=tokens.append)

    async def boom() -> None:
        raise RuntimeError("detalle interno")

    application.add_api_route("/api/_test/boom", boom, methods=["GET"])
    with TestClient(application, base_url="http://127.0.0.1:8765") as test_client:
        # Toda la API exige sesión: se canjea el token de arranque como el navegador.
        test_client.get("/bootstrap", params={"t": tokens[0]}, follow_redirects=False)
        response = test_client.get("/api/_test/boom")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "error_interno"
    assert "detalle interno" not in response.text
    assert "Traceback" not in response.text
    assert response.headers["x-frame-options"] == "DENY"
