"""Regresiones de la auditoria de seguridad de la Fase 1 (hallazgos H-01, M-01..M-04, B-01..B-09).

Cada prueba fallaba antes de la correccion correspondiente. Los valores "secretos" se arman por
partes para que este archivo no contenga secretos literales (B-08).
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import re
import subprocess
import sys
import threading
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.acl import AclReport, read_sddl, restrict_to_current_user, warn_unknown_trustees
from app.core.audit import AuditService, verify_chain
from app.core.bootstrap_delivery import FileBootstrapSink
from app.core.clock import FixedClock
from app.core.http import BlockedRequestError, SafeHttpClient, is_public_ip
from app.core.logging import (
    clear_registered_secrets,
    redact_text,
    redact_value,
    setup_logging,
    teardown_logging,
)
from app.core.netbind import bind_exclusive_socket
from app.core.security import (
    CONTENT_SECURITY_POLICY,
    BodyTimeoutError,
    SecurityMiddleware,
)
from app.core.session import SESSION_COOKIE_NAME

ROOT = Path(__file__).resolve().parents[3]
BASE = "http://127.0.0.1:8765"
WINDOWS_ONLY = pytest.mark.skipif(sys.platform != "win32", reason="Solo Windows")

# Canarios (por partes: ningun secreto literal en el archivo).
OAUTH_CODE = "4/0" + "AbCdEfGhIj" + "KlMnOpQrSt"
ACT = "act" + ".Ab12Cd34" + "Ef56Gh78Ij90"
RFT = "rft" + ".Zy98Xw76" + "Vu54Ts32Rq10"
BASIC = "dXNlcjpw" + "YXNzd29yZA" + "=="
OAUTH_CRED = "tok" + "En.OpAqUe" + "123456"
CRED_BEARER = "bEaReR" + "Cred.789" + "xyz"
STATE = "st4te" + "Canary" + "99"
CLIENT_SECRET = "cl13nt" + "Sec" + "ret77"
REFRESH = "r3fresh" + "Canary" + "55"


# ---------------------------------------------------------------- M-01
@pytest.mark.parametrize(
    ("texto", "canario"),
    [
        (f"GET /oauth/callback?code={OAUTH_CODE}&scope=x", OAUTH_CODE),
        (f"GET /oauth/callback?scope=x&code={OAUTH_CODE}", OAUTH_CODE),
        (f"redirect ?state={STATE}&x=1", STATE),
        (f"body client_secret={CLIENT_SECRET}&grant=1", CLIENT_SECRET),
        (f'{{"client_secret": "{CLIENT_SECRET}"}}', CLIENT_SECRET),
        (f"refresh_token={REFRESH}&a=b", REFRESH),
        (f'{{"refresh_token":"{REFRESH}"}}', REFRESH),
        (f"token de TikTok {ACT} listo", ACT),
        (f"refresco de TikTok {RFT} listo", RFT),
        (f"Authorization: Basic {BASIC}", BASIC),
        (f"Authorization: OAuth {OAUTH_CRED}", OAUTH_CRED),
        (f"Authorization: Bearer {CRED_BEARER}", CRED_BEARER),
        (f"authorization=Basic {BASIC}", BASIC),
        (f'headers={{"Authorization": "OAuth {OAUTH_CRED}"}}', OAUTH_CRED),
    ],
)
def test_M01_redactor_tapa_los_patrones_de_T11(texto: str, canario: str) -> None:
    salida = redact_text(texto)
    assert canario not in salida, salida
    assert "[REDACTED]" in salida


def test_M01_no_se_redacta_texto_normal() -> None:
    normal = "status_code=500 error_code=3 el codigo de pais es CO y el estado es activo"
    assert redact_text(normal) == normal


def test_M01_excepcion_http_con_el_token_en_la_url(tmp_path: Path) -> None:
    """Un HTTPStatusError cuyo texto lleva la URL con ?code= no filtra nada al log."""
    setup_logging(tmp_path / "logs")
    try:
        request = httpx.Request("GET", f"https://x.example/cb?code={OAUTH_CODE}&state={STATE}")
        response = httpx.Response(400, request=request)
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError:
            logging.getLogger("prueba").exception("fallo del callback")
        logging.getLogger("prueba").warning(
            "cabeceras", extra={"cabecera": f"Authorization: Basic {BASIC}", "act": ACT}
        )
    finally:
        teardown_logging()
    contenido = (tmp_path / "logs" / "perchas.log").read_text(encoding="utf-8")
    for canario in (OAUTH_CODE, STATE, BASIC, ACT):
        assert canario not in contenido


def test_M01_canario_en_logs_y_archivos_temporales(tmp_path: Path) -> None:
    clear_registered_secrets()
    setup_logging(tmp_path / "logs")
    try:
        logging.getLogger("prueba").error(
            "callback ?code=%s", OAUTH_CODE, extra={"payload": {"refresh_token": REFRESH}}
        )
    finally:
        teardown_logging()
    archivos = [f for f in tmp_path.rglob("*") if f.is_file()]
    assert archivos
    for archivo in archivos:
        data = archivo.read_bytes()
        assert OAUTH_CODE.encode() not in data
        assert REFRESH.encode() not in data
    assert redact_value({"payload": f"code={OAUTH_CODE}"})["payload"] == "code=[REDACTED]"


# ---------------------------------------------------------------- M-02
def test_M02_escrituras_concurrentes_no_bifurcan_la_cadena(
    session_factory: sessionmaker[Session],
) -> None:
    hilos, por_hilo = 8, 6
    errores: list[BaseException] = []
    barrera = threading.Barrier(hilos)
    reloj = FixedClock(datetime(2027, 3, 1, 15, tzinfo=UTC))

    def trabajo(n: int) -> None:
        try:
            barrera.wait()
            for i in range(por_hilo):
                with session_factory() as s:
                    AuditService(s, reloj).record(
                        actor=f"hilo{n}", action="PRUEBA", entity_id=str(i), payload={"n": n}
                    )
                    time.sleep(0.002)  # ensancha la ventana entre insertar y confirmar
                    s.commit()
        except BaseException as exc:
            errores.append(exc)

    threads = [threading.Thread(target=trabajo, args=(n,)) for n in range(hilos)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=120)
    assert not errores, errores
    with session_factory() as s:
        resultado = verify_chain(s)
    assert resultado.ok, resultado
    assert resultado.checked == hilos * por_hilo


def test_M02_el_candado_se_libera_tras_rollback_y_close(
    session_factory: sessionmaker[Session],
) -> None:
    with session_factory() as s1:
        AuditService(s1).record(actor="a", action="X")
        s1.rollback()
    with session_factory() as s2:
        AuditService(s2).record(actor="b", action="X")
        s2.commit()
    with session_factory() as s3:
        AuditService(s3).record(actor="c", action="X")  # sin commit: close() libera
    with session_factory() as s4:
        AuditService(s4).record(actor="d", action="X")
        s4.commit()
        assert verify_chain(s4).ok


# ---------------------------------------------------------------- M-03
LIB = ROOT / "scripts" / "Perchas-Lib.ps1"
VENV_PY = r"C:\proyecto\backend\.venv\Scripts\python.exe"


def _identidad(exe: str, cmd: str, parent: str) -> bool:
    script = (
        f". '{LIB}'; "
        f"Test-BackendProcessIdentity -ExecutablePath '{exe}' -CommandLine '{cmd}' "
        f"-ParentExecutablePath '{parent}' -VenvPython '{VENV_PY}'"
    )
    out = subprocess.run(  # noqa: S603
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],  # noqa: S607
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    ).stdout.strip()
    return out == "True"


@WINDOWS_ONLY
@pytest.mark.parametrize(
    ("exe", "cmd", "parent", "esperado"),
    [
        # el venv lanza el python real como hijo: el padre es el python.exe del venv
        (r"C:\Python312\python.exe", r"python.exe -m app.main", VENV_PY, True),
        (VENV_PY, f"{VENV_PY} -m app.main", "", True),
        (VENV_PY.upper(), f"{VENV_PY} -m app.main", "", True),
        # un servidor ajeno en el puerto
        (r"C:\Python312\python.exe", r"python.exe -m http.server 8765", VENV_PY, False),
        (r"C:\Python312\python.exe", r"python.exe -m app.main", "", False),
        (r"C:\otro\venv\Scripts\python.exe", r"python.exe -m app.main", r"C:\otro\p.exe", False),
        (VENV_PY, f"{VENV_PY} -m http.server 8765", "", False),
        ("", "", "", False),
    ],
)
def test_M03_identidad_del_proceso_dueno_del_puerto(
    exe: str, cmd: str, parent: str, esperado: bool
) -> None:
    assert _identidad(exe, cmd, parent) is esperado


def test_M03_el_lanzador_comprueba_el_dueno_antes_de_abrir_el_panel() -> None:
    texto = (ROOT / "scripts" / "Iniciar-Perchas.ps1").read_text(encoding="utf-8-sig")
    rama = texto.split("if (Test-Health) {", 1)[1].split("Open-Panel", 1)[0]
    assert "Test-PortOwnerIsOurBackend" in rama
    assert "Otro programa esta usando el puerto" in rama
    assert "exit 1" in rama


# ---------------------------------------------------------------- M-04 / B-01
def _headers(site: str | None) -> dict[str, str]:
    return {} if site is None else {"Sec-Fetch-Site": site}


@pytest.mark.parametrize("site", ["cross-site", "same-site", "cross-origin"])
def test_B01_peticiones_cross_site_no_queman_el_token(
    anon_client: TestClient, bootstrap_tokens: list[str], site: str
) -> None:
    for _ in range(10):
        respuesta = anon_client.get(
            "/bootstrap", params={"t": "x"}, headers=_headers(site), follow_redirects=False
        )
        assert respuesta.status_code == 401
    legitimo = anon_client.get(
        "/bootstrap",
        params={"t": bootstrap_tokens[0]},
        headers=_headers("none"),
        follow_redirects=False,
    )
    assert legitimo.status_code == 303


def test_B01_un_cross_site_con_el_token_correcto_tampoco_lo_canjea(
    anon_client: TestClient, bootstrap_tokens: list[str]
) -> None:
    r = anon_client.get(
        "/bootstrap",
        params={"t": bootstrap_tokens[0]},
        headers=_headers("cross-site"),
        follow_redirects=False,
    )
    assert r.status_code == 401
    assert "set-cookie" not in r.headers
    ok = anon_client.get("/bootstrap", params={"t": bootstrap_tokens[0]}, follow_redirects=False)
    assert ok.status_code == 303


def test_B01_los_fallos_legitimos_siguen_contando(
    anon_client: TestClient, bootstrap_tokens: list[str]
) -> None:
    for _ in range(5):
        anon_client.get(
            "/bootstrap", params={"t": "mal"}, headers=_headers("none"), follow_redirects=False
        )
    r = anon_client.get("/bootstrap", params={"t": bootstrap_tokens[0]}, follow_redirects=False)
    assert r.status_code == 401


@pytest.mark.parametrize("site", [None, "none", "same-origin"])
def test_M04_la_pagina_de_canje_no_se_guarda(
    anon_client: TestClient, bootstrap_tokens: list[str], site: str | None
) -> None:
    ok = anon_client.get(
        "/bootstrap",
        params={"t": bootstrap_tokens[0]},
        headers=_headers(site),
        follow_redirects=False,
    )
    assert ok.status_code == 303
    assert ok.headers["cache-control"] == "no-store"
    assert ok.headers["referrer-policy"] == "no-referrer"
    assert ok.headers["location"] == "/"  # la URL final no conserva el token
    malo = anon_client.get("/bootstrap", params={"t": "x"}, follow_redirects=False)
    assert malo.headers["cache-control"] == "no-store"


# ---------------------------------------------------------------- ADR-020 (F1-04)
@WINDOWS_ONLY
def test_F1_04_acl_real_del_archivo_del_token_solo_usuario_actual(tmp_path: Path) -> None:
    from app.core.acl import current_user_sid

    ruta = tmp_path / "run" / "bootstrap.token"
    FileBootstrapSink(ruta)("FAKE-token-de-arranque")
    sddl = read_sddl(ruta)
    assert sddl.startswith("D:P"), sddl  # DACL protegida: sin herencia
    trustees = re.findall(r"\((?:A|OA);[^;]*;[^;]*;[^;]*;[^;]*;([^)]+)\)", sddl)
    assert trustees, sddl
    assert {t.upper() for t in trustees} <= {current_user_sid().upper()}, sddl
    assert not any(t in {"WD", "BU", "AU", "IU"} for t in trustees)


def test_F1_04_cookie_de_sesion_http_only_strict(
    anon_client: TestClient, bootstrap_tokens: list[str]
) -> None:
    r = anon_client.get("/bootstrap", params={"t": bootstrap_tokens[0]}, follow_redirects=False)
    cookie = r.headers["set-cookie"].lower()
    assert cookie.startswith(SESSION_COOKIE_NAME)
    assert "httponly" in cookie
    assert "samesite=strict" in cookie


# ---------------------------------------------------------------- B-02
def test_B02_cuerpo_a_goteo_da_timeout_por_plazo_total() -> None:
    async def escenario() -> None:
        async def inner(scope: Any, receive: Any, send: Any) -> None:
            return None

        middleware = SecurityMiddleware(
            inner,
            allowed_hosts=["127.0.0.1:8765"],
            allowed_origins=[BASE],
            csrf_token="t",
            body_timeout=0.2,
        )

        async def gotea() -> dict[str, Any]:
            await asyncio.sleep(0.05)  # cada trozo llega antes del plazo individual
            return {"type": "http.request", "body": b"x", "more_body": True}

        limited = middleware._limited_receive(gotea)
        with pytest.raises(BodyTimeoutError):
            for _ in range(100):
                await limited()

    asyncio.run(escenario())


# ---------------------------------------------------------------- B-03
def test_B03_csp_exacta_de_T06(client: TestClient, anon_client: TestClient) -> None:
    esperada = (
        "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; "
        "media-src 'self'; connect-src 'self'; font-src 'self'; frame-ancestors 'none'; "
        "base-uri 'none'; "
        "form-action 'self'; object-src 'none'"
    )
    assert esperada == CONTENT_SECURITY_POLICY
    for ruta in ("/", "/api/health", "/api/no-existe", "/assets/app.js"):
        assert client.get(ruta).headers["content-security-policy"] == esperada, ruta
    assert anon_client.get("/bootstrap").headers["content-security-policy"] == esperada


# ---------------------------------------------------------------- B-04
@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_B04_sin_origin_con_referer_local_da_403(
    client: TestClient, csrf_token: str, method: str
) -> None:
    r = client.request(
        method,
        "/api/_test/echo",
        headers={"Referer": f"{BASE}/panel", "X-CSRF-Token": csrf_token},
    )
    assert r.status_code == 403


def test_B04_referer_local_no_compensa_un_cross_site(client: TestClient, csrf_token: str) -> None:
    r = client.post(
        "/api/_test/echo",
        headers={
            "Referer": f"{BASE}/x",
            "Sec-Fetch-Site": "cross-site",
            "X-CSRF-Token": csrf_token,
        },
    )
    assert r.status_code == 403


@pytest.mark.parametrize("method", ["OPTIONS", "TRACE"])
def test_B04_options_y_trace_no_llegan_a_la_aplicacion(
    client: TestClient, app: FastAPI, method: str
) -> None:
    llamadas: list[str] = []

    async def peligrosa() -> dict[str, bool]:
        llamadas.append(method)
        return {"ok": True}

    app.add_api_route("/api/_test/opt", peligrosa, methods=["OPTIONS"])
    r = client.request(method, "/api/_test/opt", headers={"Origin": "http://evil.com"})
    assert r.status_code == 405
    assert llamadas == []
    assert "access-control-allow-origin" not in r.headers


# ---------------------------------------------------------------- B-05
@pytest.mark.parametrize(
    "ip",
    [
        "64:ff9b::7f00:1",  # NAT64 hacia 127.0.0.1
        "64:ff9b::a00:1",  # NAT64 hacia 10.0.0.1
        "::127.0.0.1",  # IPv4-compatible
        "::7f00:1",
        "fec0::1",  # site-local
        "2002:7f00:1::",  # 6to4 hacia 127.0.0.1
        "2002:a9fe:a9fe::1",  # 6to4 hacia 169.254.169.254
        "64:ff9b:1::1",
        "2001:0:4136:e378:8000:63bf:3fff:fdd2",  # Teredo
    ],
)
def test_B05_direcciones_de_transicion_no_son_publicas(ip: str) -> None:
    assert not is_public_ip(ip)


def test_B05_nat64_hacia_ip_publica_si_pasa() -> None:
    packed = ipaddress.IPv4Address("93.184.216.34").packed
    nat64 = ipaddress.IPv6Address(bytes.fromhex("0064ff9b" + "00" * 8) + packed)
    assert is_public_ip(str(nat64))


def _cliente_http(handler: Any, **kwargs: Any) -> SafeHttpClient:
    return SafeHttpClient(
        {"api.anthropic.com"},
        resolver=lambda _h, _p: ["93.184.216.34"],
        transport=httpx.MockTransport(handler),
        **kwargs,
    )


def test_B05_respuesta_demasiado_grande_se_rechaza() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"x" * 5000)

    cliente = _cliente_http(handler, max_response_bytes=1000)
    with pytest.raises(BlockedRequestError, match="tamaño máximo"):
        asyncio.run(cliente.get("https://api.anthropic.com/v1"))


def test_B05_respuesta_dentro_del_limite_y_override_por_peticion() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"x" * 5000)

    cliente = _cliente_http(handler, max_response_bytes=1000)
    respuesta = asyncio.run(cliente.get("https://api.anthropic.com/v1", max_bytes=10_000))
    assert respuesta.status_code == 200
    assert len(respuesta.content) == 5000


def test_B05_respuesta_en_trozos_sin_content_length_tambien_se_limita() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        async def trozos() -> AsyncIterator[bytes]:
            for _ in range(20):
                yield b"y" * 100

        return httpx.Response(200, content=trozos())

    cliente = _cliente_http(handler, max_response_bytes=1000)
    with pytest.raises(BlockedRequestError):
        asyncio.run(cliente.get("https://api.anthropic.com/v1"))


# ---------------------------------------------------------------- B-07
def test_B07_el_socket_de_escucha_no_es_heredable() -> None:
    sock = bind_exclusive_socket("127.0.0.1", 0)
    try:
        assert sock.get_inheritable() is False
    finally:
        sock.close()


# ---------------------------------------------------------------- B-08
def _scan() -> Any:
    import importlib.util

    ruta = ROOT / "scripts" / "hooks" / "secret_scan.py"
    spec = importlib.util.spec_from_file_location("secret_scan_b08", ruta)
    assert spec
    assert spec.loader
    modulo = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = modulo
    spec.loader.exec_module(modulo)
    return modulo


def test_B08_requirements_con_index_url_con_credenciales_es_hallazgo() -> None:
    scan = _scan()
    gh = "gh" + "p_" + "A1b2C3d4E5f6G7h8" + "I9j0K1l2M3n4O5p6Q7r8"
    contenido = f"--index-url https://usuario:{gh}@pypi.ejemplo.net/simple\npkg==1.0 \\\n"
    assert scan.scan_blob("backend/requirements.txt", contenido.encode())
    sin_token = "--index-url https://usuario:" + "contrasena-larga-1234" + "@pypi.ejemplo.net/x\n"
    assert scan.scan_blob("backend/requirements-dev.txt", sin_token.encode())


def test_B08_las_lineas_de_hashes_siguen_omitidas() -> None:
    scan = _scan()
    texto = f"pkg==1.0 \\\n    --hash=sha256:{'ab' * 32} \\\n    --hash=sha256:{'cd' * 32}\n"
    assert scan.scan_blob("backend/requirements.txt", texto.encode()) == []


def test_B08_solo_el_prefijo_FAKE_exime_un_token() -> None:
    scan = _scan()
    base = "sk-" + "ant-" + "A1b2C3d4E5f6G7h8"
    con_subcadena = base + "-FAKEZ"  # contiene FAKE pero no el prefijo FAKE-
    assert scan.scan_text("x.py", f'v = "{con_subcadena}"')
    con_prefijo = "sk-" + "FAKE-ant-A1b2C3d4E5f6G7h8"
    assert not scan.scan_text("x.py", f'v = "{con_prefijo}"')


# ---------------------------------------------------------------- B-09
def test_B09_cuentas_ajenas_generan_aviso(caplog: pytest.LogCaptureFixture, tmp_path: Path) -> None:
    informe = AclReport(unknown=("S-1-5-21-111-222-333-1005",))
    with caplog.at_level(logging.WARNING, logger="app.core.acl"):
        assert warn_unknown_trustees(informe, tmp_path) is True
    assert any("S-1-5-21-111-222-333-1005" in r.getMessage() for r in caplog.records)
    assert warn_unknown_trustees(AclReport(), tmp_path) is False


def test_B09_run_invoca_el_aviso() -> None:
    texto = (ROOT / "backend" / "app" / "main.py").read_text(encoding="utf-8")
    assert "warn_unknown_trustees(report" in texto


@WINDOWS_ONLY
def test_B09_acl_real_de_otra_cuenta_se_detecta_como_desconocida(tmp_path: Path) -> None:
    from app.core.acl import check_directory_acl

    carpeta = tmp_path / "datos"
    carpeta.mkdir()
    restrict_to_current_user(carpeta)
    icacls = Path(sys.executable).anchor + "Windows\\System32\\icacls.exe"
    subprocess.run(  # noqa: S603
        [icacls, str(carpeta), "/grant", "*S-1-5-19:(OI)(CI)R"], check=True, capture_output=True
    )
    informe = check_directory_acl(carpeta)
    assert informe.unknown  # S-1-5-19 (servicio local) aparece como alias "LS"
    assert not informe.broad


# ---------------------------------------------------------------- H-01
def test_H01_requirements_dev_incluye_bandit_y_pip_audit_con_hashes() -> None:
    dev = (ROOT / "backend" / "requirements-dev.txt").read_text(encoding="utf-8")
    for paquete in ("bandit", "pip-audit"):
        patron = rf"^{paquete}==[\d.]+ \\\r?\n\s+--hash=sha256:[0-9a-f]{{64}}"
        assert re.search(patron, dev, re.MULTILINE), paquete


def test_H01_verificar_ejecuta_todos_los_pasos_en_orden() -> None:
    completo = (ROOT / "scripts" / "verificar.ps1").read_text(encoding="utf-8")
    texto = completo[completo.index("Invoke-Step '1.") :]
    pasos = [
        "secret_scan.py",
        "git --redact --no-banner",
        "dir --redact --no-banner",
        "ruff check",
        "ruff format --check",
        "mypy app",
        "bandit",
        "pip_audit --strict --disable-pip -r requirements.txt",
        "pip_audit --strict --disable-pip -r requirements-dev.txt",
        "pytest",
    ]
    posiciones = [texto.index(p) for p in pasos]
    assert posiciones == sorted(posiciones)
    assert "exit 1" in completo
    assert "-gt 0" in completo


def test_H01_el_hook_pre_commit_llama_a_gitleaks_y_falla_si_no_esta() -> None:
    hook = (ROOT / "scripts" / "hooks" / "pre-commit").read_text(encoding="utf-8")
    assert "git --staged --redact --no-banner" in hook
    sin_binario = hook.split('if [ -z "$GITLEAKS" ]; then', 1)[1].split("fi", 1)[0]
    assert "exit 1" in sin_binario


def test_H01_bandit_esta_configurado_con_exclusiones_justificadas() -> None:
    texto = (ROOT / "backend" / "pyproject.toml").read_text(encoding="utf-8")
    seccion = texto.split("[tool.bandit]", 1)[1]
    assert 'skips = ["B101", "B404", "B603"]' in seccion
    assert "B404/B603" in seccion
    assert (ROOT / ".gitleaks.toml").is_file()


# ---------------------------------------------------------------- M-05 (parte de T-10)
def test_M05_el_evento_settings_update_guarda_ip_y_user_agent(
    client: TestClient, csrf_headers: dict[str, str], session_factory: sessionmaker[Session]
) -> None:
    from sqlalchemy import select

    from app.models import AuditEvent

    r = client.put(
        "/api/settings/modo_real",
        json={"valor": False},
        headers={**csrf_headers, "User-Agent": "PruebaUA/1.0"},
    )
    assert r.status_code == 200
    app_session = client.app.state.session_factory()  # type: ignore[attr-defined]
    with app_session as s:
        evento = s.scalars(select(AuditEvent).where(AuditEvent.action == "settings.update")).one()
    assert evento.payload is not None
    assert evento.payload["user_agent"] == "PruebaUA/1.0"
    assert evento.payload["ip"]
