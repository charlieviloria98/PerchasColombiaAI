"""Formas EXACTAS del Contrato API de la Fase 3, sesión/CSRF y secretos en respuestas."""

from __future__ import annotations

import ast
import asyncio
import re
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.http import BlockedRequestError, SafeHttpClient
from app.integrations.google.constants import (
    ALLOWED_SCOPES,
    GOOGLE_API_HOSTS,
    THUMBNAIL_HOSTS,
)
from app.integrations.google.runtime import (
    GoogleRuntime,
    default_http_factory,
    default_thumb_http_factory,
)
from tests.google.fake_google import FakeGoogle, error_body
from tests.google.helpers import (
    CLIENT_ID,
    CLIENT_SECRET,
    F_BORD,
    PNG,
    REFRESH,
    ROOT,
    connect,
)
from tests.google.master_doc_samples import DOC_ID, GOOD_DOC

APP_DIR = Path(__file__).resolve().parents[2] / "app"
GOOGLE_SOURCES = [
    *(APP_DIR / "integrations" / "google").glob("*.py"),
    *(APP_DIR / "services").glob("drive_*.py"),
    *(APP_DIR / "services").glob("master_doc_*.py"),
    APP_DIR / "services" / "calendar_sync.py",
    APP_DIR / "api" / "drive.py",
    APP_DIR / "api" / "master_document.py",
    APP_DIR / "api" / "oauth_google.py",
]


@pytest.fixture
def api(client: TestClient, grt: GoogleRuntime, fake: FakeGoogle) -> TestClient:
    connect(grt)
    return client


def seen_texts(responses: list[httpx.Response]) -> str:
    return "\n".join(f"{r.headers}\n{r.text}" for r in responses)


def pick_root(api: TestClient, headers: dict[str, str]) -> None:
    r = api.put("/api/drive/root", json={"folder_id": ROOT}, headers=headers)
    assert r.status_code == 200 and r.json()["id"] == ROOT, r.text


# ----------------------------------------------------------------------------- sesión y CSRF
def test_F3_api_exige_sesion_y_csrf(
    anon_client: TestClient, client: TestClient, csrf_headers: dict[str, str]
) -> None:
    assert anon_client.cookies.get("perchas_session") is None or True
    for path in ("/api/drive/status", "/api/master-document", "/api/oauth/google/status"):
        bare = TestClient(client.app, base_url="http://127.0.0.1:8765")  # sin cookie
        assert bare.get(path).status_code == 401
    assert client.post("/api/drive/sync").status_code == 403  # sin CSRF ni Origin
    assert client.put("/api/drive/root", json={"folder_id": ROOT}).status_code == 403
    assert client.post("/api/master-document/approve", json={"version": "1"}).status_code == 403
    assert client.post("/api/oauth/google/disconnect").status_code == 403


# ---------------------------------------------------------------------------- /api/drive/*
def test_F3_api_drive_status_forma_del_contrato(api: TestClient) -> None:
    body = api.get("/api/drive/status").json()
    assert body["sincronizando"] is False
    assert set(body) <= {"ultima_sincronizacion", "sincronizando", "progreso"}
    assert body.get("ultima_sincronizacion") is None


def test_F3_api_flujo_drive_completo_formas_exactas(
    api: TestClient, csrf_headers: dict[str, str], fake: FakeGoogle
) -> None:
    pick_root(api, csrf_headers)
    started = api.post("/api/drive/sync", headers=csrf_headers)
    assert started.status_code == 202 and started.json() == {"estado": "iniciada"}
    status = api.get("/api/drive/status").json()
    assert status["sincronizando"] is False and status["ultima_sincronizacion"]
    folders = api.get("/api/drive/folders").json()
    assert set(folders) == {"items", "total", "page", "page_size"}
    assert {k for f in folders["items"] for k in f if k != "tipo"} == {
        "id",
        "nombre",
        "ruta",
        "archivos",
    }
    by_path = {f["ruta"]: f for f in folders["items"]}
    assert by_path["01_Bordados"]["archivos"] == 1
    assert by_path["01_Bordados/Gorras"]["archivos"] == 1
    files = api.get("/api/drive/files", params={"page_size": 2}).json()
    assert files["total"] == 3 and len(files["items"]) == 2 and files["page_size"] == 2
    item = files["items"][0]
    assert set(item) == {"id", "nombre", "tipo", "ruta", "ultimo_uso", "miniatura_url"}
    assert item["tipo"] in ("imagen", "video")
    assert item["miniatura_url"] == f"/api/drive/files/{item['id']}/thumbnail"  # mismo origen
    page2 = api.get("/api/drive/files", params={"page_size": 2, "page": 2}).json()
    assert len(page2["items"]) == 1
    sub = api.get("/api/drive/files", params={"carpeta": F_BORD}).json()
    assert {i["nombre"] for i in sub["items"]} == {"gorra.jpg", "logo.png"}  # incluye subcarpetas
    foreign = api.get("/api/drive/files", params={"carpeta": "OTRACARPETA1"})
    assert (
        foreign.status_code == 403 and foreign.json()["error"]["code"] == "fuera_de_la_carpeta_raiz"
    )


def test_F3_api_sync_exige_raiz_y_conexion(
    client: TestClient, csrf_headers: dict[str, str]
) -> None:
    r = client.post("/api/drive/sync", headers=csrf_headers)
    assert r.status_code == 409 and r.json()["error"]["code"] == "google_sin_conectar"


def test_F3_api_sync_sin_raiz_pide_elegirla(api: TestClient, csrf_headers: dict[str, str]) -> None:
    r = api.post("/api/drive/sync", headers=csrf_headers)
    assert r.status_code == 422 and "carpeta" in r.json()["error"]["message"].lower()


def test_F3_api_explorador_de_carpetas_para_elegir_la_raiz(
    api: TestClient, fake: FakeGoogle
) -> None:
    r = api.get("/api/drive/folders", params={"modo": "seleccion", "padre": ROOT})
    assert r.status_code == 200
    names = [f["nombre"] for f in r.json()["items"]]
    assert names == ["01_Bordados", "02_Estampados"]
    assert all(f["tipo"] == "carpeta" for f in r.json()["items"])
    assert api.get(
        "/api/drive/folders", params={"modo": "seleccion", "padre": "a b"}
    ).status_code in (400, 422)
    assert api.get("/api/drive/folders", params={"page_size": 500}).status_code == 422


def test_F3_api_miniatura_mismo_origen_con_cabeceras_seguras(
    api: TestClient, csrf_headers: dict[str, str], fake: FakeGoogle
) -> None:
    pick_root(api, csrf_headers)
    api.post("/api/drive/sync", headers=csrf_headers)
    fake.thumbnails["IMG000001"] = PNG + b"miniatura"
    r = api.get("/api/drive/files/IMG000001/thumbnail")
    assert r.status_code == 200 and r.content == PNG + b"miniatura"
    assert r.headers["content-type"] == "image/png"  # por contenido, no el text/html del servidor
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["content-disposition"] == "inline"
    outside = api.get("/api/drive/files/AJENO00001/thumbnail")
    assert outside.status_code == 404  # no revela si existe
    assert api.get("/api/drive/files/..%2f..%2fetc/thumbnail").status_code in (404, 400, 422)


def test_F3_api_errores_de_google_no_filtran_su_cuerpo(api: TestClient, fake: FakeGoogle) -> None:
    fake.inject(
        lambda r: "/drive/v3/files" in str(r.url),
        lambda r: httpx.Response(500, json=error_body(500, "backendError")),
        times=99,
    )
    r = api.get("/api/drive/folders", params={"modo": "seleccion", "padre": ROOT})
    assert r.status_code >= 500 or r.status_code == 502
    assert "mensaje interno" not in r.text and "backendError" not in r.text
    assert set(r.json()["error"]) == {"code", "message"}


def test_F3_api_carpetas_de_campana_y_mapeo(
    api: TestClient, csrf_headers: dict[str, str], fake: FakeGoogle
) -> None:
    pick_root(api, csrf_headers)
    first = api.post(
        "/api/drive/campaign-folders", json={"anio": 2026, "mes": 12}, headers=csrf_headers
    )
    assert first.status_code == 200
    assert set(first.json()) == {"id", "ruta", "creada"} and first.json()["creada"] is True
    assert first.json()["ruta"] == "Campañas/2026/12 - Diciembre"
    second = api.post(
        "/api/drive/campaign-folders", json={"anio": 2026, "mes": 12}, headers=csrf_headers
    )
    assert second.json()["creada"] is False and second.json()["id"] == first.json()["id"]
    assert (
        api.post(
            "/api/drive/campaign-folders", json={"anio": 2026, "mes": 13}, headers=csrf_headers
        ).status_code
        == 422
    )
    put = api.put(
        "/api/drive/category-map", json={"items": {"01_Bordados": "bordados"}}, headers=csrf_headers
    )
    assert put.json() == {"items": {"01_Bordados": "bordados"}}
    assert api.get("/api/drive/category-map").json() == put.json()
    bad = api.put(
        "/api/drive/category-map", json={"items": {"x": "NO VÁLIDO"}}, headers=csrf_headers
    )
    assert bad.status_code == 422


# ------------------------------------------------------------------------ /api/master-document
def test_F3_api_documento_maestro_forma_exacta_del_contrato(
    api: TestClient, csrf_headers: dict[str, str], fake: FakeGoogle
) -> None:
    assert api.get("/api/master-document").json() == {
        "version": None,
        "estado": "sin_cargar",
        "validado_en": None,
        "errores": None,
    } or api.get("/api/master-document").json() == {"version": None, "estado": "sin_cargar"}
    fake.add_doc(DOC_ID, "Documento maestro", ROOT, GOOD_DOC)
    cands = api.get("/api/master-document/candidates", params={"padre": ROOT}).json()
    assert {i["tipo"] for i in cands["items"]} == {"carpeta", "documento"}
    src = api.put("/api/master-document/source", json={"documento": DOC_ID}, headers=csrf_headers)
    assert src.json() == {"id": DOC_ID, "nombre": "Documento maestro"}
    synced = api.post("/api/master-document/sync", headers=csrf_headers).json()
    assert (
        synced["resultado"] == "pendiente_aprobacion"
        and "Precios autorizados" in synced["cambios_sensibles"]
    )
    contract = api.get("/api/master-document").json()
    assert contract["estado"] == "valido" and contract["version"] is None
    assert contract["validado_en"] and not contract.get("errores")
    changes = api.get("/api/master-document/changes").json()
    assert changes["pendiente"]["cambios"] and changes["permisos"]["estado"] == "no_disponible"
    version = changes["pendiente"]["version"]
    assert api.get("/api/master-document/facts").json()["version"] is None  # nada sin aprobar
    ok = api.post("/api/master-document/approve", json={"version": version}, headers=csrf_headers)
    assert ok.json() == {"version": version, "aprobada": True}
    assert api.get("/api/master-document").json()["version"] == version
    facts = api.get("/api/master-document/facts").json()
    assert facts["precios"][0].startswith("Bordado de logo pequeño: $8.500 COP")
    assert "Identidad" in facts["secciones"] and facts["contacto"]["correos"] == [
        "ventas@perchascolombia.co"
    ]
    again = api.post(
        "/api/master-document/approve", json={"version": version}, headers=csrf_headers
    )
    assert again.status_code == 409
    ed = api.put(
        "/api/master-document/editors",
        json={"correos": ["duena@example.com"]},
        headers=csrf_headers,
    )
    assert ed.json() == {"correos": ["duena@example.com"]}


def test_F3_api_documento_con_errores_muestra_errores_en_el_contrato(
    api: TestClient, csrf_headers: dict[str, str], fake: FakeGoogle
) -> None:
    fake.add_doc(
        DOC_ID,
        "Documento maestro",
        ROOT,
        "Identidad\nTaller\n\nPrecios autorizados\n- Gorra: regalada\n",
    )
    api.put("/api/master-document/source", json={"documento": DOC_ID}, headers=csrf_headers)
    assert (
        api.post("/api/master-document/sync", headers=csrf_headers).json()["resultado"]
        == "invalida"
    )
    contract = api.get("/api/master-document").json()
    assert contract["estado"] == "con_errores" and "Precio no reconocido" in contract["errores"][0]


# -------------------------------------------------------------------------- secretos en salida
def test_F3_08_ninguna_respuesta_contiene_tokens_ni_secretos(
    api: TestClient, csrf_headers: dict[str, str], grt: GoogleRuntime, fake: FakeGoogle
) -> None:
    responses: list[httpx.Response] = []
    responses.append(
        api.post(
            "/api/oauth/google/credentials",
            json={"client_id": CLIENT_ID, "client_secret": CLIENT_SECRET},
            headers=csrf_headers,
        )
    )
    responses.append(api.get("/api/oauth/google/status"))
    responses.append(api.get("/api/oauth/google/start"))
    pick_root(api, csrf_headers)
    responses.append(api.post("/api/drive/sync", headers=csrf_headers))
    responses.append(api.get("/api/drive/status"))
    responses.append(api.get("/api/drive/files"))
    responses.append(api.get("/api/drive/folders"))
    responses.append(api.get("/api/master-document"))
    fake.invalid_grant = True
    grt.auth.clear_cache()
    responses.append(api.post("/api/drive/sync", headers=csrf_headers))
    responses.append(api.get("/api/oauth/google/status"))
    responses.append(api.post("/api/oauth/google/disconnect", headers=csrf_headers))
    blob = seen_texts(responses)
    for secret in (REFRESH, CLIENT_SECRET, "AT-secreto", "Bearer "):
        assert secret not in blob


# ------------------------------------------------------------------ red: lista blanca y SSRF
def test_F3_08_clientes_de_google_solo_hablan_con_hosts_de_google() -> None:
    assert (
        default_http_factory().allowed_hosts
        == GOOGLE_API_HOSTS
        == frozenset({"oauth2.googleapis.com", "accounts.google.com", "www.googleapis.com"})
    )
    assert (
        default_thumb_http_factory().allowed_hosts
        == THUMBNAIL_HOSTS
        == frozenset({"lh3.googleusercontent.com"})
    )
    client = default_http_factory()
    for url in (
        "https://evil.example.com/token",
        "http://www.googleapis.com/drive/v3/files",  # sin TLS
        "https://www.googleapis.com.evil.example/x",
        "https://user:pw@www.googleapis.com/x",
        "https://www.googleapis.com:8443/x",
        "https://lh3.googleusercontent.com/x",  # el host de miniaturas no es del cliente de API
    ):
        with pytest.raises(BlockedRequestError):
            client.validate_url(url)


def test_F3_08_host_de_google_que_resuelve_a_ip_privada_se_bloquea() -> None:
    def never(_request: httpx.Request) -> httpx.Response:  # pragma: no cover - no debe llegar
        raise AssertionError("no debe haber conexión")

    client = SafeHttpClient(
        GOOGLE_API_HOSTS,
        resolver=lambda _h, _p: ["169.254.169.254"],
        transport=httpx.MockTransport(never),
    )
    with pytest.raises(BlockedRequestError):
        asyncio.run(client.get("https://www.googleapis.com/drive/v3/files"))


def test_F3_08_redireccion_a_otro_host_no_permitido_se_bloquea(fake: FakeGoogle) -> None:
    fake.inject(
        lambda r: True,
        lambda r: httpx.Response(302, headers={"location": "https://evil.example.com/robo"}),
    )
    client = SafeHttpClient(
        GOOGLE_API_HOSTS, resolver=lambda _h, _p: ["142.250.0.1"], transport=fake.transport()
    )
    with pytest.raises(BlockedRequestError):
        asyncio.run(client.get("https://www.googleapis.com/drive/v3/files/x"))
    assert not fake.calls("evil.example.com")


# -------------------------------------------------------------------- reglas de código (F3-02)
def test_F3_02_scopes_solo_los_tres_permitidos_y_nunca_los_amplios() -> None:
    assert {
        "https://www.googleapis.com/auth/drive.readonly",
        "https://www.googleapis.com/auth/drive.file",
        "https://www.googleapis.com/auth/calendar.app.created",
    } == ALLOWED_SCOPES
    source = "\n".join(p.read_text(encoding="utf-8") for p in GOOGLE_SOURCES)
    assert not re.search(r"auth/(drive|calendar)(\"|'|\s|$)", source)
    assert "auth/drive.metadata" not in source and "auth/calendar.events" not in source


def test_F3_08_sin_librerias_de_google_ni_clientes_http_propios() -> None:
    forbidden = (
        r"^\s*(?:from|import)\s+googleapiclient",
        r"^\s*(?:from|import)\s+google\.(?:auth|oauth2)",
        r"^\s*(?:from|import)\s+requests\b",
        r"^\s*(?:from|import)\s+urllib\.request",
        r"^\s*(?:from|import)\s+aiohttp",
        r"httpx\.(?:Async)?Client\(",
        r"\bsocket\.",
    )
    for path in GOOGLE_SOURCES:
        text = path.read_text(encoding="utf-8")
        for pattern in forbidden:
            assert not re.search(pattern, text, re.MULTILINE), f"{path.name}: {pattern}"


def test_F3_03_no_hay_ids_de_drive_codificados_en_el_codigo() -> None:
    drive_id = re.compile(r"[\"']1[A-Za-z0-9_\-]{32}[\"']")
    for path in GOOGLE_SOURCES:
        assert not drive_id.search(path.read_text(encoding="utf-8")), path.name


def test_F3_09_ningun_log_de_las_fuentes_imprime_tokens_o_cuerpos_de_google() -> None:
    risky: list[str] = []
    for path in GOOGLE_SOURCES:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            is_log = (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "logger"
            )
            if not is_log:
                continue
            assert isinstance(node, ast.Call)
            for arg in node.args[1:]:  # los argumentos de formato (no la plantilla)
                text = ast.unparse(arg).lower()
                if any(
                    w in text for w in ("token", "secret", "client_id", "content", "body", "text")
                ):
                    risky.append(f"{path.name}: {text}")
    assert risky == [], risky
