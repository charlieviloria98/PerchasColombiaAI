"""REDXORIA: login con marca, fuentes propias, caché de Vercel y motivo de suspensión."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth.accounts import clean_motivo
from app.auth.login_page import FONTS_DIR, LOGIN_FONT_FILES, render_login_page
from app.core.config import Settings
from app.core.errors import ValidationAppError
from app.core.secrets import InMemorySecretStore
from app.core.session import SESSION_COOKIE_NAME, Identity
from app.integrations.google.constants import SECRET_CLIENT_ID, SECRET_CLIENT_SECRET
from app.main import create_app
from app.storage.db import create_db_engine
from app.storage.migrate import downgrade_to_base, upgrade_to_head
from tests.auth.test_login_google import (
    ADMIN,
    BASE,
    CLIENT_ID,
    PERCHAS_USER,
    FakeGoogle,
    csrf,
    login,
    seed,
)

VERCEL = "x-vercel-enable-rewrite-caching"
GEIST = "geist-latin-wght-normal.woff2"


@pytest.fixture
def google() -> FakeGoogle:
    return FakeGoogle()


@pytest.fixture
def login_app(settings: Settings, google: FakeGoogle) -> FastAPI:
    store = InMemorySecretStore()
    store.set(SECRET_CLIENT_ID, CLIENT_ID)
    store.set(SECRET_CLIENT_SECRET, "secreto-de-prueba")
    app = create_app(settings, bootstrap_sink=lambda _t: None, secret_store=store)
    app.state.login_http_factory = google.http
    return app


@pytest.fixture
def web(login_app: FastAPI) -> Iterator[TestClient]:
    with TestClient(login_app, base_url=BASE) as client:
        yield client


# ---------------------------------------------------------------------------- pantalla
def test_login_lleva_la_marca_redxoria_y_conserva_los_contratos(web: TestClient) -> None:
    page = web.get("/login")
    assert page.status_code == 200
    text = page.text
    assert "<title>Iniciar sesión · REDXORIA</title>" in text
    assert '<span class="brand-word">REDXORIA</span>' in text
    assert '<h1 id="titulo">Inicie sesión</h1>' in text
    assert '<a class="google" href="/api/auth/google/start">' in text
    assert 'class="halo" aria-hidden="true"' in text and 'class="grid-dots"' in text
    assert "Términos" in text and "Política de privacidad" in text
    assert "Perchas" not in text  # la marca visible ya no es Perchas
    # CSP estricta: sin scripts ni estilos en línea; fuentes solo del mismo origen.
    assert "<script" not in text and "style=" not in text and "<style" not in text
    assert "fonts.googleapis" not in text
    assert "font-src 'self'" in page.headers["content-security-policy"]


def test_avisos_del_login_son_regiones_vivas_con_texto_fijo(web: TestClient) -> None:
    error = web.get("/login", params={"error": "no_configurado"}).text
    assert 'role="alert" aria-live="assertive"' in error
    assert "todavía no está configurado" in error
    info = web.get("/login", params={"error": "sesion_cerrada"}).text
    assert 'role="status" aria-live="polite"' in info
    assert "no tiene acceso a REDXORIA" in web.get("/login", params={"error": "no_autorizado"}).text
    assert "notice" not in render_login_page("<script>")  # códigos desconocidos: sin aviso


def test_hoja_de_estilos_declara_fuentes_locales_y_temas() -> None:
    css = (FONTS_DIR.parent / "login.css").read_text(encoding="utf-8")
    for name in LOGIN_FONT_FILES:
        assert f"url('/auth/fonts/{name}')" in css
    assert "prefers-color-scheme: light" in css
    assert "prefers-reduced-motion: no-preference" in css
    assert "@import" not in css and "http" not in css  # nada externo


# ---------------------------------------------------------------------------- fuentes
@pytest.mark.parametrize("name", sorted(LOGIN_FONT_FILES))
def test_fuentes_de_la_lista_blanca_sin_sesion(web: TestClient, name: str) -> None:
    r = web.get(f"/auth/fonts/{name}")
    assert r.status_code == 200
    assert r.headers["content-type"] == "font/woff2"
    assert r.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.content[:4] == b"wOF2"
    assert r.content == (FONTS_DIR / name).read_bytes()


def test_avisos_de_licencia_ofl_junto_a_las_fuentes() -> None:
    avisos = (FONTS_DIR / "AVISOS-FUENTES.txt").read_text(encoding="utf-8")
    assert avisos.count("SIL OPEN FONT LICENSE Version 1.1") == 2
    for name in LOGIN_FONT_FILES:
        assert name in avisos
        assert (FONTS_DIR / name).is_file()


@pytest.mark.parametrize(
    "path",
    [
        "/auth/fonts/AVISOS-FUENTES.txt",  # existe en la carpeta, pero no está en la lista
        "/auth/fonts/otra.woff2",
        "/auth/fonts/GEIST-LATIN-WGHT-NORMAL.WOFF2",
        "/auth/fonts/geist-latin-wght-normal.woff2%00.txt",
    ],
)
def test_fuentes_fuera_de_la_lista_blanca_dan_404(web: TestClient, path: str) -> None:
    r = web.get(path)
    assert r.status_code == 404
    assert b"wOF2" not in r.content[:4]
    assert b"font-face" not in r.content and b"import" not in r.content


@pytest.mark.parametrize(
    "path",
    [
        "/auth/fonts/..%2Flogin.css",
        "/auth/fonts/..%2F..%2Flogin_page.py",
        "/auth/fonts/%2e%2e",
        "/auth/fonts/x/geist-latin-wght-normal.woff2",
        "/auth/fonts/..\\login.css",
    ],
)
def test_traversal_ni_siquiera_queda_exento_de_sesion(web: TestClient, path: str) -> None:
    """Con ``..``, barras o subcarpetas el middleware no exime la ruta: 401 sin leer nada."""
    r = web.get(path)
    assert r.status_code == 401
    assert r.headers.get("content-type", "") != "font/woff2"
    assert b"font-face" not in r.content and b"import" not in r.content


def test_fuentes_solo_get(web: TestClient) -> None:
    r = web.post(f"/auth/fonts/{GEIST}")
    assert r.status_code in (401, 403, 405)


# ---------------------------------------------------------------------------- Vercel
def test_respuestas_del_motor_desactivan_la_cache_de_rewrites(web: TestClient) -> None:
    for path in ("/login", "/auth/login.css", f"/auth/fonts/{GEIST}", "/api/health"):
        assert web.get(path).headers.get(VERCEL) == "0", path
    # También en los rechazos (401 sin sesión) y en los 404 de /auth/*.
    assert web.get("/api/auth/me").headers.get(VERCEL) == "0"
    assert web.get("/auth/fonts/nada.woff2").headers.get(VERCEL) == "0"
    assert web.get("/bootstrap", follow_redirects=False).headers.get(VERCEL) == "0"


def test_rutas_del_panel_no_llevan_la_cabecera_de_vercel(web: TestClient) -> None:
    r = web.get("/", headers={"Accept": "text/html"}, follow_redirects=False)
    assert VERCEL not in r.headers
    assert VERCEL not in web.get("/loginx", follow_redirects=False).headers
    assert VERCEL not in web.get("/authx", follow_redirects=False).headers


# ---------------------------------------------------------------------------- motivo
def test_limpieza_del_motivo() -> None:
    assert clean_motivo(None) is None
    assert clean_motivo("   ") is None
    assert clean_motivo("  Falta\n el   pago \t de diciembre ") == "Falta el pago de diciembre"
    assert clean_motivo("x" * 280) == "x" * 280
    for malo in ("x" * 281, "<b>hola</b>", "tab\x00nulo", "c1\x9bcontrol"):
        with pytest.raises(ValidationAppError):
            clean_motivo(malo)


def _actions(app: FastAPI) -> list[tuple[str, str | None]]:
    con = sqlite3.connect(app.state.settings.db_path)
    try:
        rows = con.execute("SELECT action, payload FROM audit_events ORDER BY id").fetchall()
    finally:
        con.close()
    return [(r[0], r[1]) for r in rows]


def test_suspender_con_motivo_se_guarda_se_lista_y_se_borra_al_reactivar(
    web: TestClient, login_app: FastAPI, google: FakeGoogle
) -> None:
    seed(login_app)
    assert login(web, google, ADMIN).status_code == 200
    headers = csrf(web)
    cid = web.post("/api/admin/clientes", headers=headers, json={"nombre": "Tienda M"}).json()["id"]
    motivo = "Pago de diciembre pendiente. Escríbanos para reactivar."

    r = web.patch(
        f"/api/admin/clientes/{cid}",
        headers=headers,
        json={"estado": "suspendido", "motivo": f"  {motivo}  "},
    )
    assert r.status_code == 200
    assert r.json()["estado"] == "suspendido" and r.json()["motivo"] == motivo
    lista = {c["id"]: c for c in web.get("/api/admin/clientes").json()["clientes"]}
    assert lista[cid]["motivo"] == motivo
    assert lista[1]["motivo"] is None  # los demás negocios no cambian

    # Cambiar solo el motivo estando ya suspendido.
    r = web.patch(
        f"/api/admin/clientes/{cid}",
        headers=headers,
        json={"estado": "suspendido", "motivo": "Otro motivo"},
    )
    assert r.json()["motivo"] == "Otro motivo"

    # Reactivar borra el motivo aunque se envíe uno.
    r = web.patch(
        f"/api/admin/clientes/{cid}", headers=headers, json={"estado": "activo", "motivo": "x"}
    )
    assert r.json()["estado"] == "activo" and r.json()["motivo"] is None
    cliente = login_app.state.accounts.client(cid)
    assert cliente is not None and cliente.motivo_suspension is None

    # Auditoría: se registra que hubo motivo, nunca su texto.
    acciones = _actions(login_app)
    nombres = [a for a, _ in acciones]
    assert "clientes.suspendido" in nombres and "clientes.motivo_suspension" in nombres
    assert "clientes.activo" in nombres
    payloads = " ".join(p or "" for _, p in acciones)
    assert "con_motivo" in payloads
    assert "diciembre" not in payloads and "Otro motivo" not in payloads


def test_suspender_sin_motivo_sigue_igual_que_antes(
    web: TestClient, login_app: FastAPI, google: FakeGoogle
) -> None:
    seed(login_app)
    assert login(web, google, ADMIN).status_code == 200
    headers = csrf(web)
    cid = web.post("/api/admin/clientes", headers=headers, json={"nombre": "Tienda S"}).json()["id"]
    r = web.patch(f"/api/admin/clientes/{cid}", headers=headers, json={"estado": "suspendido"})
    assert r.status_code == 200 and r.json()["motivo"] is None
    vacio = web.patch(
        f"/api/admin/clientes/{cid}", headers=headers, json={"estado": "suspendido", "motivo": " "}
    )
    assert vacio.json()["motivo"] is None


@pytest.mark.parametrize(
    ("motivo", "status"),
    [("x" * 281, 422), ("<script>alert(1)</script>", 422), ("linea\x07rara", 422)],
)
def test_motivo_invalido_se_rechaza_sin_cambiar_el_estado(
    web: TestClient, login_app: FastAPI, google: FakeGoogle, motivo: str, status: int
) -> None:
    seed(login_app)
    assert login(web, google, ADMIN).status_code == 200
    headers = csrf(web)
    cid = web.post("/api/admin/clientes", headers=headers, json={"nombre": "Tienda V"}).json()["id"]
    r = web.patch(
        f"/api/admin/clientes/{cid}",
        headers=headers,
        json={"estado": "suspendido", "motivo": motivo},
    )
    assert r.status_code == status
    cliente = login_app.state.accounts.client(cid)
    assert cliente is not None and cliente.estado == "activo"
    assert cliente.motivo_suspension is None


def test_solo_el_administrador_puede_suspender_con_motivo(
    web: TestClient, login_app: FastAPI, google: FakeGoogle
) -> None:
    seed(login_app)
    assert login(web, google, PERCHAS_USER).status_code == 200
    r = web.patch(
        "/api/admin/clientes/1", headers=csrf(web), json={"estado": "suspendido", "motivo": "x"}
    )
    assert r.status_code == 403
    cliente = login_app.state.accounts.client(1)
    assert cliente is not None and cliente.estado == "activo"


def test_me_da_estado_y_motivo_del_propio_negocio_sin_datos_de_otros(
    login_app: FastAPI, google: FakeGoogle
) -> None:
    """Una sesión de un negocio suspendido ve SU estado y SU motivo, y nada más."""
    accounts = login_app.state.accounts
    with TestClient(login_app, base_url=BASE) as admin:
        seed(login_app)
        assert login(admin, google, ADMIN).status_code == 200
        headers = csrf(admin)
        uno = admin.post("/api/admin/clientes", headers=headers, json={"nombre": "Tienda Uno"})
        dos = admin.post("/api/admin/clientes", headers=headers, json={"nombre": "Tienda Dos"})
        id_uno, id_dos = uno.json()["id"], dos.json()["id"]
        user = accounts.add_user(
            "ana@gmail.com", rol="cliente", cliente_id=id_uno, nombre="Ana", actor="prueba"
        )
        admin.patch(
            f"/api/admin/clientes/{id_dos}",
            headers=headers,
            json={"estado": "suspendido", "motivo": "Motivo SECRETO de Tienda Dos"},
        )
        admin.patch(
            f"/api/admin/clientes/{id_uno}",
            headers=headers,
            json={"estado": "suspendido", "motivo": "Pago pendiente"},
        )

    # Sesión ya abierta de la persona (p. ej. creada justo antes de suspender).
    session_id = login_app.state.sessions.create(
        Identity(
            user_id=user.id, correo=user.correo, nombre="Ana", rol="cliente", cliente_id=id_uno
        )
    )
    with TestClient(login_app, base_url=BASE) as ana:
        ana.cookies.set(SESSION_COOKIE_NAME, session_id)
        r = ana.get("/api/auth/me")
        assert r.status_code == 200
        body = r.json()
        assert body["cliente_activo"] == {
            "id": id_uno,
            "nombre": "Tienda Uno",
            "estado": "suspendido",
            "operativo": False,
            "motivo": "Pago pendiente",
        }
        assert body["usuario"]["rol"] == "cliente"
        assert "SECRETO" not in r.text and "Tienda Dos" not in r.text
        # No puede cambiarse a otro negocio ni ver la administración.
        assert ana.get("/api/admin/clientes").status_code == 403
        cambio = ana.post(
            "/api/auth/cliente-activo", headers=csrf(ana), json={"cliente_id": id_dos}
        )
        assert cambio.status_code == 403


def test_me_de_un_negocio_activo_trae_motivo_nulo(
    web: TestClient, login_app: FastAPI, google: FakeGoogle
) -> None:
    seed(login_app)
    assert login(web, google, PERCHAS_USER).status_code == 200
    activo = web.get("/api/auth/me").json()["cliente_activo"]
    assert activo["estado"] == "activo" and activo["motivo"] is None


# ---------------------------------------------------------------------------- migración
def test_migracion_0011_agrega_y_quita_la_columna_con_datos(tmp_path: Path) -> None:
    engine = create_db_engine(tmp_path / "m.db")
    upgrade_to_head(engine)
    with engine.begin() as conn:
        cols = {r[1] for r in conn.exec_driver_sql("PRAGMA table_info(clientes)")}
        assert "motivo_suspension" in cols
        conn.exec_driver_sql(
            "INSERT INTO usuarios (correo, rol, cliente_id, activo, created_at, updated_at) "
            "VALUES ('a@b.co', 'cliente', 1, 1, '2026-12-21 00:00:00', '2026-12-21 00:00:00')"
        )
        conn.exec_driver_sql("UPDATE clientes SET motivo_suspension = 'm' WHERE id = 1")

    from alembic import command

    from app.storage.migrate import make_alembic_config

    # Bajar a 0010 con un usuario que apunta al cliente (llave foránea RESTRICT) no falla.
    command.downgrade(make_alembic_config(engine), "0010")
    with engine.begin() as conn:
        cols = {r[1] for r in conn.exec_driver_sql("PRAGMA table_info(clientes)")}
        assert "motivo_suspension" not in cols
        assert conn.exec_driver_sql("SELECT count(*) FROM usuarios").scalar() == 1
    upgrade_to_head(engine)
    downgrade_to_base(engine)
    engine.dispose()
