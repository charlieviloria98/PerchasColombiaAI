"""El backend sirve el panel compilado en ``/`` (fallback SPA, sin traversal, sin listado)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings

INDEX = (
    '<!doctype html><html lang="es"><head><meta charset="UTF-8">'
    '<script type="module" crossorigin src="/assets/index-abc.js"></script>'
    '<link rel="stylesheet" crossorigin href="/assets/index-abc.css"></head>'
    '<body><div id="root"></div></body></html>'
)


@pytest.fixture
def panel(tmp_path: Path) -> Path:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text(INDEX, encoding="utf-8")
    (dist / "assets" / "index-abc.js").write_text("console.log(1)", encoding="utf-8")
    (dist / "assets" / "index-abc.css").write_text("body{}", encoding="utf-8")
    (dist / "favicon.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")
    (tmp_path / "secreto.txt").write_text("NO-SERVIR", encoding="utf-8")
    return dist


@pytest.fixture
def settings(tmp_path: Path, panel: Path) -> Settings:
    return Settings(data_dir=tmp_path / "datos", port=8765, panel_dir=panel)


def test_la_raiz_sirve_el_panel_con_cabeceras_estrictas(client: TestClient) -> None:
    r = client.get("/")
    assert r.status_code == 200 and 'id="root"' in r.text
    assert r.headers["content-type"].startswith("text/html")
    assert r.headers["x-content-type-options"] == "nosniff"
    csp = r.headers["content-security-policy"]
    assert "unsafe-inline" not in csp and "unsafe-eval" not in csp
    assert r.headers["cache-control"] == "no-cache"


def test_el_index_no_lleva_codigo_incrustado() -> None:
    """El build real (si existe) no usa scripts ni estilos en línea: la CSP estricta basta."""
    real = Path(__file__).resolve().parents[3] / "frontend" / "dist" / "index.html"
    html = real.read_text(encoding="utf-8") if real.is_file() else INDEX
    assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html)
    assert "<style" not in html and " style=" not in html and " onload=" not in html


def test_assets_con_cache_larga_y_tipo_correcto(client: TestClient) -> None:
    r = client.get("/assets/index-abc.js")
    assert r.status_code == 200 and "javascript" in r.headers["content-type"]
    assert "immutable" in r.headers["cache-control"]
    assert client.get("/assets/index-abc.css").headers["content-type"].startswith("text/css")
    fav = client.get("/favicon.svg")
    assert fav.status_code == 200 and fav.headers["cache-control"] == "no-cache"


def test_rutas_del_panel_caen_en_index_pero_nunca_api(client: TestClient) -> None:
    for path in ("/campanas", "/analitica/semana", "/conexiones"):
        r = client.get(path)
        assert r.status_code == 200 and 'id="root"' in r.text, path
    for path in ("/api/no-existe", "/api", "/api/", "/api/x/y"):
        r = client.get(path)
        assert r.status_code == 404 and "root" not in r.text, path
        assert r.headers["content-type"].startswith("application/json")
    assert client.get("/assets/falta.js").status_code == 404  # un recurso no devuelve HTML
    assert client.get("/robots.txt").status_code == 404


def test_sin_listado_de_directorios(client: TestClient) -> None:
    for path in ("/assets", "/assets/"):
        r = client.get(path)
        assert r.status_code == 404 and "index-abc" not in r.text


@pytest.mark.parametrize(
    "path",
    [
        "/../secreto.txt",
        "/assets/../../secreto.txt",
        "/%2e%2e/secreto.txt",
        "/assets/%2e%2e/%2e%2e/secreto.txt",
        "/%2e%2e%2fsecreto.txt",
        "/..%5csecreto.txt",
        "/assets/..%5c..%5csecreto.txt",
        "//secreto.txt",
        "/C:/Windows/win.ini",
        "/%2fetc/passwd",
        "/assets/index-abc.js::$DATA",
        "/ASSETS/INDEX-ABC.JS",
        "/assets/INDEX-abc.js",
        "/index.html.",
        "/.git/config",
        "/assets/%00.js",
    ],
)
def test_sin_path_traversal_ni_rutas_absolutas_ni_mayusculas(client: TestClient, path: str) -> None:
    if path.lower().startswith("/assets/index-abc") and path != "/assets/index-abc.js::$DATA":
        import os

        if os.path.exists(__file__.upper()):
            pytest.skip("el sistema de archivos no distingue mayúsculas (macOS/Windows); Linux sí")
    r = client.get(path)
    assert "NO-SERVIR" not in r.text and "win.ini" not in r.text
    assert "console.log" not in r.text, path
    assert r.status_code in (200, 400, 404), path
    if r.status_code == 200:
        assert 'id="root"' in r.text  # solo la ruta SPA, nunca un archivo ajeno


def test_metodos_de_escritura_en_rutas_desconocidas_son_404(
    client: TestClient, csrf_headers: dict[str, str]
) -> None:
    assert client.post("/nada", json={}, headers=csrf_headers).status_code == 404
    assert client.delete("/api/nada", headers=csrf_headers).status_code == 404


def test_sin_sesion_el_panel_exige_sesion(anon_client: TestClient) -> None:
    assert anon_client.get("/").status_code == 401
    assert anon_client.get("/assets/index-abc.js").status_code == 401


def test_el_canje_del_token_de_arranque_sigue_igual(
    anon_client: TestClient, bootstrap_tokens: list[str]
) -> None:
    r = anon_client.get("/bootstrap", params={"t": bootstrap_tokens[0]}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/"
    assert anon_client.get("/bootstrap", params={"t": bootstrap_tokens[0]}).status_code == 401
    assert anon_client.get("/").status_code == 200


def test_enlace_que_sale_de_la_carpeta_no_se_sirve(
    client: TestClient, panel: Path, tmp_path: Path
) -> None:
    link = panel / "fuera.txt"
    try:
        link.symlink_to(tmp_path / "secreto.txt")
    except (OSError, NotImplementedError):
        pytest.skip("sin permiso para crear enlaces simbólicos")
    assert client.get("/fuera.txt").status_code == 404


def test_sin_panel_compilado_hay_una_pagina_clara(
    tmp_path: Path, panel: Path, client: TestClient
) -> None:
    (panel / "index.html").unlink()
    r = client.get("/")
    assert r.status_code == 503 and "ejecute install.ps1" in r.text
    assert client.get("/campanas").status_code == 503
    assert client.get("/api/health").status_code == 200
