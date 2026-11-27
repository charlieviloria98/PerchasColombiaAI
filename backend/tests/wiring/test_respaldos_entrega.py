"""Respaldos: sin rutas de red (P-01), destino externo con código, importar y ajustes seguros."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import select

from app.api.backups import EXTERNAL_ACTION
from app.backups import transfer
from app.core.clock import FixedClock
from app.core.config import Settings
from app.models.ai_analytics import Backup
from app.models.audit import AuditEvent
from app.models.config_models import Setting

PASS = "frase de paso de las pruebas 2026"
Sink = list[tuple[str, str]]


def _code(
    client: TestClient, headers: dict[str, str], codes: Sink, clock: FixedClock, action: str
) -> str:
    clock.advance(timedelta(seconds=30))
    r = client.post("/api/confirmation/request", json={"accion": action}, headers=headers)
    assert r.status_code == 200, r.text
    return codes[-1][1]


def _create(client: TestClient, headers: dict[str, str], **extra: Any) -> Response:
    return client.post("/api/backups", json={"frase_de_paso": PASS, **extra}, headers=headers)


def _upload_headers(headers: dict[str, str]) -> dict[str, str]:
    return {k: v for k, v in headers.items() if k.lower() != "content-type"}


def test_la_frase_debil_dice_el_minimo_de_12(
    client: TestClient, csrf_headers: dict[str, str]
) -> None:
    r = client.post("/api/backups", json={"frase_de_paso": "corta1234"}, headers=csrf_headers)
    assert r.status_code == 422 and "12" in r.json()["error"]["message"]


@pytest.mark.parametrize(
    "destino", ["\\\\servidor\\carpeta", "//servidor/carpeta", "\\\\127.0.0.1\\c$\\x"]
)
def test_unc_se_rechaza_con_mensaje_claro(
    client: TestClient, csrf_headers: dict[str, str], destino: str
) -> None:
    r = _create(client, csrf_headers, destino=destino)
    assert r.status_code == 422
    assert "carpetas de red" in r.json()["error"]["message"]


def test_confirmar_red_ya_no_existe(client: TestClient, csrf_headers: dict[str, str]) -> None:
    r = _create(client, csrf_headers, destino="\\\\servidor\\x", confirmar_red=True)
    assert r.status_code == 422


def test_otra_carpeta_exige_codigo(
    client: TestClient,
    csrf_headers: dict[str, str],
    codes: Sink,
    clock: FixedClock,
    tmp_path: Path,
) -> None:
    other = tmp_path / "usb"
    other.mkdir()
    r = _create(client, csrf_headers, destino=str(other))
    assert r.status_code == 428 and not list(other.iterdir())
    code = _code(client, csrf_headers, codes, clock, EXTERNAL_ACTION)
    r = _create(client, csrf_headers, destino=str(other), codigo=code)
    assert r.status_code == 201
    assert len(list(other.glob("perchas-respaldo-*.pcbk"))) == 1
    # El código es de un solo uso.
    assert _create(client, csrf_headers, destino=str(other), codigo=code).status_code == 428


def test_la_carpeta_por_defecto_no_pide_codigo(
    client: TestClient, csrf_headers: dict[str, str], settings: Settings
) -> None:
    assert _create(client, csrf_headers).status_code == 201
    settings.backups_dir.mkdir(parents=True, exist_ok=True)
    r = _create(client, csrf_headers, destino=str(settings.backups_dir))
    assert r.status_code == 201


def test_destinos_sugeridos(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    (home / "Documents").mkdir(parents=True)
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("HOME", str(home))
    r = client.get("/api/backups/destinations")
    assert r.status_code == 200
    rutas = [s["ruta"] for s in r.json()["sugeridos"]]
    assert str(home / "Documents" / "Respaldos Perchas") in rutas
    assert all(set(s) == {"ruta", "etiqueta"} for s in r.json()["sugeridos"])
    assert not any(x.startswith("\\\\") for x in rutas)


# ------------------------------------------------------------------ importar
def _first_backup_file(app: FastAPI) -> Path:
    with app.state.session_factory() as s:
        row = s.scalars(select(Backup).order_by(Backup.id)).first()
        assert row is not None
        return Path(row.path)


def test_importar_un_respaldo_lo_deja_listo_para_validar(
    app: FastAPI, client: TestClient, csrf_headers: dict[str, str], settings: Settings
) -> None:
    assert _create(client, csrf_headers).status_code == 201
    blob = _first_backup_file(app).read_bytes()
    r = client.post(
        "/api/backups/import",
        files={"archivo": ("../../evil name.pcbk", blob, "application/octet-stream")},
        headers=_upload_headers(csrf_headers),
    )
    assert r.status_code == 201, r.text
    item = r.json()
    assert set(item) == {"id", "creado_en", "tamano_bytes", "valido"}
    assert item["tamano_bytes"] == len(blob)
    files = sorted(p.name for p in settings.backups_dir.iterdir())
    assert len(files) == 2 and all(f.startswith("perchas-respaldo-") for f in files)
    assert "evil" not in "".join(files)
    v = client.post(
        f"/api/backups/{item['id']}/validate", json={"frase_de_paso": PASS}, headers=csrf_headers
    )
    assert v.status_code == 200 and v.json()["valido"] is True
    with app.state.session_factory() as s:
        actions = list(s.scalars(select(AuditEvent.action)))
    assert "backup.import" in actions


@pytest.mark.parametrize(
    ("name", "content", "ctype"),
    [
        ("respaldo.zip", b"PCBKUP01" + b"\x00" * 200, "application/octet-stream"),
        ("respaldo.pcbk", b"PK\x03\x04" + b"\x00" * 200, "application/octet-stream"),
        ("respaldo.pcbk", b"PCBKUP01\x00\x05hola!" + b"\x00" * 100, "application/octet-stream"),
        ("respaldo.pcbk", b"", "application/octet-stream"),
        ("respaldo.pcbk", b"PCBKUP01" + b"\x00" * 200, "text/html"),
        ("..\\..\\x.exe", b"MZ" + b"\x00" * 200, "application/octet-stream"),
    ],
)
def test_importar_rechaza_tipo_firma_y_vacios(
    client: TestClient,
    csrf_headers: dict[str, str],
    settings: Settings,
    name: str,
    content: bytes,
    ctype: str,
) -> None:
    r = client.post(
        "/api/backups/import",
        files={"archivo": (name, content, ctype)},
        headers=_upload_headers(csrf_headers),
    )
    assert r.status_code == 422, r.text
    assert not list(settings.backups_dir.glob("*")) and not list(settings.tmp_dir.rglob("*.part"))


def test_importar_respeta_el_limite_de_tamano(
    app: FastAPI,
    client: TestClient,
    csrf_headers: dict[str, str],
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert _create(client, csrf_headers).status_code == 201
    blob = _first_backup_file(app).read_bytes()
    monkeypatch.setattr(transfer, "MAX_IMPORT_BYTES", len(blob) - 1)
    r = client.post(
        "/api/backups/import",
        files={"archivo": ("x.pcbk", blob, "application/octet-stream")},
        headers=_upload_headers(csrf_headers),
    )
    assert r.status_code == 422 and "tamaño" in r.json()["error"]["message"]
    assert not list(settings.tmp_dir.rglob("*.part"))


def test_importar_exige_csrf(client: TestClient) -> None:
    files = {"archivo": ("x.pcbk", b"PCBKUP01" + b"\x00" * 100, "application/octet-stream")}
    assert client.post("/api/backups/import", files=files).status_code == 403


def test_ids_de_ruta_menores_a_1_dan_422(client: TestClient, csrf_headers: dict[str, str]) -> None:
    assert client.post("/api/backups/0/validate", headers=csrf_headers).status_code == 422


# ------------------------------------------------------------------ F-07
def test_restaurar_fuerza_los_ajustes_seguros(
    app: FastAPI,
    client: TestClient,
    csrf_headers: dict[str, str],
    codes: Sink,
    clock: FixedClock,
) -> None:
    real = {n: {"activo": True, "activado_en": "x"} for n in ("facebook", "instagram")}
    with app.state.session_factory() as s:
        s.add(Setting(key="modo_real_redes", value=real))
        s.add(Setting(key="aprobacion_por_publicacion", value=False))
        s.commit()
    assert _create(client, csrf_headers).status_code == 201
    code = _code(client, csrf_headers, codes, clock, "restaurar_respaldo")
    r = client.post(
        "/api/backups/1/restore",
        json={"frase_de_paso": PASS, "confirmacion": "RESTAURAR", "codigo": code},
        headers=csrf_headers,
    )
    assert r.status_code == 200, r.text
    assert r.json()["automatizacion"] == "pausada"
    after = client.get("/api/real-mode").json()["redes"]
    assert all(v["activo"] is False for v in after.values())
    with app.state.session_factory() as s:
        approval = s.get(Setting, "aprobacion_por_publicacion")
        assert approval is not None and approval.value is True
        assert "backup.restore.safe_settings" in list(s.scalars(select(AuditEvent.action)))


# ------------------------------------------------------------------ F-08
def test_restaurar_rechaza_un_codigo_pedido_en_otra_sesion(
    app: FastAPI,
    client: TestClient,
    csrf_headers: dict[str, str],
    codes: Sink,
    clock: FixedClock,
) -> None:
    from app.core.session import SESSION_COOKIE_NAME

    assert _create(client, csrf_headers).status_code == 201
    code = _code(client, csrf_headers, codes, clock, "restaurar_respaldo")  # sesión A
    other = TestClient(app, base_url="http://127.0.0.1:8765")
    other.cookies.set(SESSION_COOKIE_NAME, app.state.sessions.create())
    token = other.get("/api/csrf").json()["csrf_token"]
    headers_b = {
        "Origin": "http://127.0.0.1:8765",
        "X-CSRF-Token": token,
        "Content-Type": "application/json",
    }
    body = {"frase_de_paso": PASS, "confirmacion": "RESTAURAR", "codigo": code}
    assert other.post("/api/backups/1/restore", json=body, headers=headers_b).status_code == 428
