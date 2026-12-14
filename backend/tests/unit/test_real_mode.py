"""ADR-024: modo real por red. La API nunca lo activa; solo el comando local con frase."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.audit import verify_chain
from app.core.audit_key import get_or_create_audit_key
from app.core.config import Settings
from app.core.real_mode import NETWORKS
from app.core.secrets import InMemorySecretStore
from app.storage.db import create_db_engine, create_session_factory
from app.tools import real_mode as tool


def _cli(
    settings: Settings,
    store: InMemorySecretStore,
    argv: list[str],
    phrase: str = "",
    *,
    interactive: bool = True,
    closed: bool = True,
) -> tuple[int, list[str]]:
    lines: list[str] = []
    code = tool.run(
        argv,
        settings=settings,
        secret_store=store,
        input_fn=lambda _prompt: phrase,
        out=lines.append,
        interactive=interactive,
        app_closed=lambda _s: closed,
    )
    return code, lines


@pytest.fixture
def cli_settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path / "cli", port=8765)


# ------------------------------------------------------------------ API
def test_por_defecto_todas_las_redes_en_simulador(client: TestClient) -> None:
    body = client.get("/api/real-mode").json()
    assert set(body["redes"]) == set(NETWORKS)
    assert all(v["activo"] is False for v in body["redes"].values())
    assert client.get("/api/settings").json()["modo_real"] is False
    status = client.get("/api/system/status").json()
    assert status["redes_en_real"] == []


def test_la_api_no_puede_activar_el_modo_real(
    client: TestClient, csrf_headers: dict[str, str]
) -> None:
    for payload in ({"valor": True}, {"valor": {"facebook": {"activo": True}}}):
        for key in ("modo_real", "modo_real_redes", "modo_real_facebook"):
            r = client.put(f"/api/settings/{key}", json=payload, headers=csrf_headers)
            assert r.status_code in (404, 409, 422, 428), (key, r.status_code)
    for path in ("/api/real-mode/facebook/activate", "/api/real-mode/facebook"):
        for method in ("post", "put", "patch"):
            r = getattr(client, method)(path, json={"activo": True}, headers=csrf_headers)
            assert r.status_code in (404, 405), (path, method, r.status_code)
    r = client.put(
        "/api/real-mode", json={"redes": {"facebook": {"activo": True}}}, headers=csrf_headers
    )
    assert r.status_code in (404, 405)
    assert client.get("/api/real-mode").json()["redes"]["facebook"]["activo"] is False


def test_desactivar_desde_el_panel_audita_y_es_idempotente(
    client: TestClient,
    csrf_headers: dict[str, str],
    settings: Settings,
) -> None:
    # Simula lo que haría el comando local (escribe en la misma BD).
    store = InMemorySecretStore()
    code, _ = _cli(settings, store, ["activate", "--red", "facebook"], "ACTIVAR FACEBOOK EN REAL")
    assert code == 0
    state = client.get("/api/real-mode").json()["redes"]
    assert state["facebook"]["activo"] is True and state["facebook"]["activado_en"]
    assert state["instagram"]["activo"] is False
    assert client.get("/api/settings").json()["modo_real"] is True
    assert client.get("/api/system/status").json()["redes_en_real"] == ["facebook"]

    r = client.post("/api/real-mode/facebook/deactivate", headers=csrf_headers)
    assert r.status_code == 200 and r.json()["redes"]["facebook"]["activo"] is False
    assert (
        client.post("/api/real-mode/facebook/deactivate", headers=csrf_headers).status_code == 200
    )
    assert client.post("/api/real-mode/otra/deactivate", headers=csrf_headers).status_code == 404
    audit = client.get("/api/settings").json()
    assert audit["modo_real"] is False


def test_desactivar_exige_sesion_origen_y_csrf(anon_client: TestClient, client: TestClient) -> None:
    assert anon_client.post("/api/real-mode/facebook/deactivate").status_code in (401, 403)
    r = client.post("/api/real-mode/facebook/deactivate", headers={"Origin": "http://evil.test"})
    assert r.status_code == 403


# ------------------------------------------------------------------ comando local
def test_activar_exige_la_frase_exacta(cli_settings: Settings) -> None:
    store = InMemorySecretStore()
    for phrase in (
        "",
        "activar facebook en real",
        "ACTIVAR INSTAGRAM EN REAL",
        "ACTIVAR FACEBOOK EN REAL ",
    ):
        code, lines = _cli(cli_settings, store, ["activate", "--red", "facebook"], phrase)
        assert code == 5, phrase
    code, lines = _cli(cli_settings, store, ["status"])
    assert code == 0 and "  facebook: simulador" in lines


def test_activar_exige_consola_interactiva_y_app_cerrada(cli_settings: Settings) -> None:
    store = InMemorySecretStore()
    phrase = "ACTIVAR WHATSAPP EN REAL"
    code, _ = _cli(
        cli_settings, store, ["activate", "--red", "whatsapp"], phrase, interactive=False
    )
    assert code == 4
    code, lines = _cli(cli_settings, store, ["activate", "--red", "whatsapp"], phrase, closed=False)
    assert code == 3 and "abierta" in lines[0]


def test_red_invalida_y_sin_red_no_hacen_nada(cli_settings: Settings) -> None:
    store = InMemorySecretStore()
    with pytest.raises(SystemExit):
        _cli(cli_settings, store, ["activate", "--red", "telegram"], "x")
    code, _ = _cli(cli_settings, store, ["activate"], "x")
    assert code == 2


def test_activar_audita_con_hmac_y_desactivar_vuelve_a_simulador(cli_settings: Settings) -> None:
    store = InMemorySecretStore()
    code, _ = _cli(cli_settings, store, ["activate", "--red", "tiktok"], "ACTIVAR TIKTOK EN REAL")
    assert code == 0
    code, _ = _cli(cli_settings, store, ["deactivate", "--red", "tiktok"])
    assert code == 0
    engine = create_db_engine(cli_settings.db_path)
    try:
        with create_session_factory(engine)() as db:
            from sqlalchemy import select

            from app.models.audit import AuditEvent

            actions = list(db.scalars(select(AuditEvent.action).order_by(AuditEvent.id)))
            assert actions == ["real_mode.activate", "real_mode.deactivate"]
            key = get_or_create_audit_key(store)
            assert verify_chain(db, key).ok
            assert not verify_chain(db, b"otra-clave-distinta-de-32-bytes!!").ok
    finally:
        engine.dispose()


def test_valores_corruptos_en_la_bd_cuentan_como_simulador() -> None:
    from app.core.real_mode import parse_state

    for raw in (None, "true", 1, [True], {"facebook": True}, {"facebook": {"activo": "true"}}):
        assert not any(v["activo"] for v in parse_state(raw).values()), raw


# ------------------------------------------------------------------ Etapa 2: por cliente
def test_modo_real_por_cliente_usa_su_propia_base(cli_settings: Settings) -> None:
    from app.storage.migrate import upgrade_to_head
    from app.tenancy.context import client_data_dir

    # Plataforma con un cliente 2 registrado.
    cli_settings.ensure_dirs()
    engine = create_db_engine(cli_settings.db_path)
    upgrade_to_head(engine)
    with engine.begin() as con:
        con.exec_driver_sql(
            "INSERT INTO clientes (id, nombre, estado, created_at, updated_at) "
            "VALUES (2, 'Tienda', 'activo', '2026-12-14 00:00:00', '2026-12-14 00:00:00')"
        )
    engine.dispose()

    store = InMemorySecretStore()
    code, _ = _cli(
        cli_settings,
        store,
        ["activate", "--red", "facebook", "--cliente", "2"],
        tool.expected_phrase("facebook"),
    )
    assert code == 0
    tienda = cli_settings.model_copy(update={"data_dir": client_data_dir(cli_settings.data_dir, 2)})
    assert tienda.db_path.exists()
    code, lineas = _cli(cli_settings, store, ["status", "--cliente", "2"])
    assert code == 0 and any("facebook" in x.lower() and "real" in x.lower() for x in lineas)
    code, lineas = _cli(cli_settings, store, ["status"])
    assert code == 0 and not any("facebook" in x.lower() and "real" in x.lower() for x in lineas)


def test_modo_real_cliente_inexistente_no_hace_nada(cli_settings: Settings) -> None:
    store = InMemorySecretStore()
    code, lineas = _cli(cli_settings, store, ["status", "--cliente", "9"])
    assert code == 2 and "No existe el cliente 9" in lineas[0]
    code, _ = _cli(cli_settings, store, ["status", "--cliente", "0"])
    assert code == 2
