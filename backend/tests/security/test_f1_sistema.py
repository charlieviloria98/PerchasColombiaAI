"""Controles F1-06/07/08/11/12/14: socket, keyring, .env, auditoría, ACL y cliente HTTP."""

from __future__ import annotations

import socket
import sqlite3
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch

import httpcore
import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.acl import (
    AclReport,
    analyze_sddl,
    check_directory_acl,
    current_user_sid,
    restrict_to_current_user,
)
from app.core.audit import AuditService, verify_chain
from app.core.audit_key import AUDIT_KEY_NAME, get_or_create_audit_key
from app.core.bootstrap_delivery import FileBootstrapSink
from app.core.clock import FixedClock
from app.core.config import Settings, ensure_no_secrets_in_config
from app.core.http import (
    BlockedRequestError,
    PinnedBackend,
    PinnedTransport,
    SafeHttpClient,
    is_public_ip,
)
from app.core.keyring_guard import ensure_secure_keyring_backend
from app.core.netbind import bind_exclusive_socket
from app.core.secrets import InMemorySecretStore, KeyringSecretStore
from app.main import create_app

WINDOWS_ONLY = pytest.mark.skipif(sys.platform != "win32", reason="Solo Windows")
BASE = "http://127.0.0.1:8765"


# ---------------------------------------------------------------- F1-06
def test_F1_06_solo_se_enlaza_a_loopback() -> None:
    with pytest.raises(ValueError, match=r"127.0.0.1"):
        bind_exclusive_socket("0.0.0.0", 0)


def test_F1_06_puerto_ocupado_aborta_con_mensaje() -> None:
    first = bind_exclusive_socket("127.0.0.1", 0)
    try:
        port = first.getsockname()[1]
        with pytest.raises(SystemExit, match="ya está en uso"):
            bind_exclusive_socket("127.0.0.1", port)
    finally:
        first.close()


@WINDOWS_ONLY
def test_F1_06_un_programa_local_no_puede_robar_el_puerto() -> None:
    """Con SO_EXCLUSIVEADDRUSE, ni siquiera SO_REUSEADDR permite enlazar el mismo puerto."""
    ours = bind_exclusive_socket("127.0.0.1", 0)
    squatter = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        squatter.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        with pytest.raises(OSError):
            squatter.bind(("127.0.0.1", ours.getsockname()[1]))
    finally:
        squatter.close()
        ours.close()


# ---------------------------------------------------------------- F1-07
class _FakeBackend:
    """Simula un backend de keyring inseguro (por ejemplo keyrings.alt en texto plano)."""


class _TestBackend:
    """Backend de prueba EXPLÍCITO."""


def test_F1_07_backend_inseguro_termina_el_proceso_en_espanol() -> None:
    with pytest.raises(SystemExit) as info:
        ensure_secure_keyring_backend(_FakeBackend())
    assert "Administrador de credenciales de Windows" in str(info.value)


def test_F1_07_backend_de_prueba_solo_si_se_permite_explicitamente() -> None:
    ensure_secure_keyring_backend(_TestBackend(), allowed_test_backends=(_TestBackend,))
    with pytest.raises(SystemExit):
        ensure_secure_keyring_backend(_TestBackend())


@WINDOWS_ONLY
def test_F1_07_el_backend_real_de_windows_es_aceptado() -> None:
    import keyring

    ensure_secure_keyring_backend(keyring.get_keyring())


def test_F1_07_win_vault_fuera_de_windows_no_es_valido() -> None:
    fake_vault = type("WinVaultKeyring", (), {"__module__": "keyring.backends.Windows"})()
    with pytest.raises(SystemExit):
        ensure_secure_keyring_backend(fake_vault, platform="linux")
    ensure_secure_keyring_backend(fake_vault, platform="win32")


def test_F1_07_el_secret_store_no_funciona_con_otro_backend() -> None:
    def check() -> None:
        ensure_secure_keyring_backend(_FakeBackend())

    with pytest.raises(SystemExit):
        KeyringSecretStore(backend_check=check)


def test_F1_07_servicio_del_keyring() -> None:
    from app.core.secrets import SERVICE_NAME

    assert SERVICE_NAME == "PerchasColombiaAI"


# ---------------------------------------------------------------- F1-08
def _fake_token() -> str:
    return "EAA" + "Zq9" * 9  # con formato de token de Meta; construido para no estar literal


def test_F1_08_variable_con_nombre_de_secreto_es_rechazada() -> None:
    with pytest.raises(SystemExit) as info:
        ensure_no_secrets_in_config({"PERCHAS_META_TOKEN": "algo"}, env_files=[])
    assert "PERCHAS_META_TOKEN" in str(info.value)
    assert "algo" not in str(info.value)


@pytest.mark.parametrize("name", ["PERCHAS_API_KEY", "PERCHAS_DB_PASSWORD", "PERCHAS_X_SECRET"])
def test_F1_08_nombres_prohibidos(name: str) -> None:
    with pytest.raises(SystemExit):
        ensure_no_secrets_in_config({name: "valor"}, env_files=[])


def test_F1_08_valor_con_patron_de_token_es_rechazado() -> None:
    with pytest.raises(SystemExit):
        ensure_no_secrets_in_config({"PERCHAS_NOTA": _fake_token()}, env_files=[])


def test_F1_08_env_con_secreto_impide_arrancar(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(f"META_TOKEN={_fake_token()}\nPERCHAS_PORT=8765\n", encoding="utf-8")
    with pytest.raises(SystemExit) as info:
        ensure_no_secrets_in_config({}, env_files=[env_file])
    message = str(info.value)
    assert ".env:META_TOKEN" in message
    assert _fake_token() not in message  # solo nombres, nunca valores


def test_F1_08_configuracion_limpia_pasa(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("PERCHAS_PORT=8765\n# comentario\n", encoding="utf-8")
    ensure_no_secrets_in_config(
        {"PERCHAS_PORT": "9000", "PERCHAS_DATA_DIR": "C:/x", "PATH": "C:/bin"},
        env_files=[env_file],
    )


# ---------------------------------------------------------------- F1-11
KEY = bytes.fromhex("11" * 32)


def test_F1_11_hmac_con_clave_detecta_manipulacion(session: Session) -> None:
    service = AuditService(session, FixedClock(datetime(2027, 3, 1, tzinfo=UTC)), KEY)
    for i in range(3):
        service.record(actor="panel", action="X", entity_id=str(i), payload={"i": i})
    session.commit()
    assert verify_chain(session, KEY).ok
    assert not verify_chain(session, bytes.fromhex("22" * 32)).ok  # clave incorrecta
    assert not verify_chain(session).ok  # sin clave no se puede recalcular el HMAC


def test_F1_11_k_audit_se_crea_una_vez_en_el_keyring() -> None:
    store = InMemorySecretStore()
    first = get_or_create_audit_key(store)
    assert len(first) == 32
    assert store.exists(AUDIT_KEY_NAME)
    assert get_or_create_audit_key(store) == first


def _tamper(db_path: Path) -> None:
    con = sqlite3.connect(db_path)
    con.execute("DROP TRIGGER trg_audit_events_no_update")
    con.execute("UPDATE audit_events SET actor='intruso' WHERE id=1")
    con.commit()
    con.close()


def test_F1_11_cadena_rota_al_arrancar_avisa_y_pausa(
    settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    store = InMemorySecretStore()
    tokens: list[str] = []
    app = create_app(settings, bootstrap_sink=tokens.append, secret_store=store)
    with TestClient(app, base_url=BASE) as c:
        assert app.state.audit_chain_ok is True
        assert app.state.automation_paused is False
        c.get("/bootstrap", params={"t": tokens[0]}, follow_redirects=False)
        csrf = c.get("/api/csrf").json()["csrf_token"]
        headers = {"Origin": BASE, "X-CSRF-Token": csrf}
        assert (
            c.put(
                "/api/settings/presupuesto_publicidad_semanal_cop",
                json={"valor": 5},
                headers=headers,
            ).status_code
            == 200
        )
    _tamper(settings.db_path)

    app2 = create_app(settings, bootstrap_sink=tokens.append, secret_store=store)
    with caplog.at_level("CRITICAL"), TestClient(app2, base_url=BASE):
        assert app2.state.audit_chain_ok is False
        assert app2.state.automation_paused is True
    assert any("Cadena de auditoría rota" in r.getMessage() for r in caplog.records)


def test_F1_11_cada_cambio_del_panel_registra_actor_sesion_y_diff(
    settings: Settings,
) -> None:
    store = InMemorySecretStore()
    tokens: list[str] = []
    app = create_app(settings, bootstrap_sink=tokens.append, secret_store=store)
    with TestClient(app, base_url=BASE) as c:
        c.get("/bootstrap", params={"t": tokens[0]}, follow_redirects=False)
        csrf = c.get("/api/csrf").json()["csrf_token"]
        response = c.put(
            "/api/settings/horarios",
            json={"valor": {"horas": ["09:00", "18:00"], "zona_horaria": "America/Bogota"}},
            headers={"Origin": BASE, "X-CSRF-Token": csrf},
        )
        assert response.status_code == 200
    con = sqlite3.connect(settings.db_path)
    # Desde el login, el canje del token de arranque (acceso de emergencia) también se audita.
    row = con.execute(
        "SELECT actor, action, entity_id, payload FROM audit_events "
        "WHERE action = 'settings.update'"
    ).fetchone()
    emergencia = con.execute(
        "SELECT actor FROM audit_events WHERE action = 'auth.acceso_emergencia'"
    ).fetchone()
    con.close()
    assert emergencia is not None and emergencia[0] == "acceso-local"
    assert row[0] == "panel"
    assert row[1] == "settings.update"
    assert row[2] == "horarios"
    assert '"antes"' in row[3]
    assert '"despues"' in row[3]
    assert "09:00" in row[3]
    assert '"session"' in row[3]
    assert tokens[0] not in row[3]


# ---------------------------------------------------------------- F1-12
USER = "S-1-5-21-1-2-3-1001"


def test_F1_12_sddl_solo_dueno_y_system_es_correcto() -> None:
    sddl = f"D:PAI(A;OICI;FA;;;SY)(A;OICI;FA;;;{USER})"
    assert analyze_sddl(sddl, USER).ok


def test_F1_12_sddl_con_administradores_es_aceptable() -> None:
    assert analyze_sddl(f"D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;FA;;;{USER})", USER).ok


@pytest.mark.parametrize("trustee", ["WD", "BU", "AU", "IU", "S-1-5-32-545", "S-1-1-0"])
def test_F1_12_sddl_con_acceso_amplio_se_detecta(trustee: str) -> None:
    report = analyze_sddl(f"D:P(A;OICI;FA;;;SY)(A;OICI;FR;;;{trustee})", USER)
    assert not report.ok
    assert trustee in report.broad


def test_F1_12_sddl_con_otro_usuario_se_marca_como_desconocido() -> None:
    report = analyze_sddl("D:P(A;OICI;FA;;;S-1-5-21-9-9-9-1002)", USER)
    assert report.unknown == ("S-1-5-21-9-9-9-1002",)
    assert report.broad == ()


def test_F1_12_ace_denegar_no_cuenta_como_acceso() -> None:
    assert analyze_sddl(f"D:P(D;OICI;FA;;;WD)(A;OICI;FA;;;{USER})", USER).ok


@WINDOWS_ONLY
def test_F1_12_acl_real_de_una_carpeta_restringida_y_abierta(tmp_path: Path) -> None:
    folder = tmp_path / "datos"
    folder.mkdir()
    restrict_to_current_user(folder)
    assert check_directory_acl(folder).ok
    subprocess.run(  # noqa: S603
        [
            str(Path(sys.executable).anchor) + "Windows\\System32\\icacls.exe",
            str(folder),
            "/grant",
            "*S-1-5-32-545:(OI)(CI)R",
        ],
        check=True,
        capture_output=True,
    )
    report = check_directory_acl(folder)
    assert not report.ok
    assert "BU" in report.broad


@WINDOWS_ONLY
def test_F1_12_el_arranque_se_niega_si_la_carpeta_de_datos_esta_abierta(
    settings: Settings,
) -> None:
    from app import main

    with (
        patch.object(main, "get_settings", return_value=settings),
        patch.object(main, "ensure_secure_keyring_backend"),
        patch.object(main, "check_directory_acl", return_value=AclReport(broad=("WD",))),
        pytest.raises(SystemExit, match="permisos demasiado abiertos"),
    ):
        main.run()


@WINDOWS_ONLY
def test_F1_12_el_token_de_arranque_se_entrega_en_un_archivo_solo_del_usuario(
    tmp_path: Path,
) -> None:
    path = tmp_path / "run" / "bootstrap.token"
    sink = FileBootstrapSink(path)
    sink("FAKE-token-de-arranque")
    assert path.read_text(encoding="ascii") == "FAKE-token-de-arranque"
    assert check_directory_acl(path).ok
    assert current_user_sid().startswith("S-1-5-")
    sink.remove()
    assert not path.exists()


def test_F1_12_si_falla_la_acl_no_queda_el_token_en_disco(tmp_path: Path) -> None:
    path = tmp_path / "bootstrap.token"
    sink = FileBootstrapSink(path, harden=True)
    with (
        patch("app.core.bootstrap_delivery.restrict_to_current_user", side_effect=RuntimeError),
        pytest.raises(RuntimeError),
    ):
        sink("FAKE-token")
    assert not path.exists()


# ---------------------------------------------------------------- F1-14
PUBLIC = "93.184.216.34"


def _client(handler: Any, resolver: Any = lambda _h, _p: [PUBLIC], **kwargs: Any) -> SafeHttpClient:
    return SafeHttpClient(
        {"api.anthropic.com", "graph.facebook.com"},
        resolver=resolver,
        transport=httpx.MockTransport(handler),
        **kwargs,
    )


@pytest.mark.parametrize(
    "ip",
    [
        "127.0.0.1",
        "10.0.0.5",
        "172.16.3.4",
        "192.168.1.10",
        "169.254.169.254",
        "0.0.0.0",
        "100.64.0.1",
        "::1",
        "fe80::1",
        "fc00::1",
        "::ffff:127.0.0.1",
        "224.0.0.1",
        "no-es-ip",
    ],
)
def test_F1_14_ip_no_publica(ip: str) -> None:
    assert not is_public_ip(ip)


def test_F1_14_ip_publica() -> None:
    assert is_public_ip(PUBLIC)
    assert is_public_ip("2606:4700:4700::1111")


def _go(coro: Any) -> Any:
    import asyncio

    return asyncio.run(coro)


def _ok(_: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"ok": True})


@pytest.mark.parametrize(
    "url",
    [
        "http://api.anthropic.com/v1",  # no HTTPS
        "https://evil.com/",  # fuera de la lista blanca
        "https://api.anthropic.com.evil.com/",
        "https://sub.api.anthropic.com/",
        "https://user:pass@api.anthropic.com/",
        "https://api.anthropic.com:8443/",
        "ftp://api.anthropic.com/",
        "https://127.0.0.1/",
        "https://[::1]/",
    ],
)
def test_F1_14_urls_bloqueadas(url: str) -> None:
    client = _client(_ok)
    with pytest.raises(BlockedRequestError):
        _go(client.get(url))


def test_F1_14_host_permitido_pasa() -> None:
    client = _client(_ok)
    response = _go(client.get("https://api.anthropic.com/v1/messages"))
    assert response.status_code == 200


def test_F1_14_dns_que_resuelve_a_ip_privada_se_bloquea() -> None:
    for ip in ("127.0.0.1", "10.1.2.3", "169.254.169.254", "::1"):
        client = _client(_ok, resolver=lambda _h, _p, ip=ip: [ip])
        with pytest.raises(BlockedRequestError, match="no pública"):
            _go(client.get("https://api.anthropic.com/"))


def test_F1_14_si_alguna_ip_es_privada_se_bloquea() -> None:
    client = _client(_ok, resolver=lambda _h, _p: [PUBLIC, "10.0.0.1"])
    with pytest.raises(BlockedRequestError):
        _go(client.get("https://api.anthropic.com/"))


def test_F1_14_redireccion_a_host_no_permitido_se_bloquea() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "https://evil.com/robar"})

    with pytest.raises(BlockedRequestError):
        _go(_client(handler).get("https://api.anthropic.com/"))


def test_F1_14_redireccion_a_http_o_loopback_se_bloquea() -> None:
    for target in ("http://api.anthropic.com/x", "https://127.0.0.1/x", "https://[::1]/x"):

        def handler(_: httpx.Request, target: str = target) -> httpx.Response:
            return httpx.Response(307, headers={"location": target})

        with pytest.raises(BlockedRequestError):
            _go(_client(handler).get("https://api.anthropic.com/"))


def test_F1_14_redireccion_valida_se_sigue_y_quita_la_autorizacion() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.host == "api.anthropic.com":
            return httpx.Response(302, headers={"location": "https://graph.facebook.com/ok"})
        return httpx.Response(200, json={})

    response = _go(
        _client(handler).get(
            "https://api.anthropic.com/", headers={"Authorization": "Bearer FAKE-x"}
        )
    )
    assert response.status_code == 200
    assert [r.url.host for r in seen] == ["api.anthropic.com", "graph.facebook.com"]
    assert "authorization" in seen[0].headers
    assert "authorization" not in seen[1].headers


def test_F1_14_demasiadas_redirecciones() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "https://api.anthropic.com/otra"})

    with pytest.raises(BlockedRequestError, match="redirecciones"):
        _go(_client(handler).get("https://api.anthropic.com/"))


def test_F1_14_el_pool_usa_el_backend_que_valida_la_ip() -> None:
    """Detecta si una actualización de httpx/httpcore deja de usar nuestro backend de red."""
    transport = PinnedTransport(lambda _h, _p: [PUBLIC])
    assert isinstance(transport._pool._network_backend, PinnedBackend)  # type: ignore[attr-defined]


def test_F1_14_el_backend_bloquea_la_conexion_a_ip_privada() -> None:
    backend = PinnedBackend(lambda _h, _p: ["127.0.0.1"])
    with pytest.raises(BlockedRequestError):
        _go(backend.connect_tcp("rebinding.example", 443))


def test_F1_14_el_backend_conecta_contra_la_ip_validada() -> None:
    backend = PinnedBackend(lambda _h, _p: [PUBLIC])
    calls: list[str] = []

    async def fake_connect(self: Any, host: str, port: int, **_: Any) -> str:
        calls.append(host)
        return "stream"

    with patch.object(httpcore.AnyIOBackend, "connect_tcp", fake_connect):
        assert _go(backend.connect_tcp("api.anthropic.com", 443)) == "stream"
    assert calls == [PUBLIC]


def test_F1_14_ningun_otro_modulo_crea_clientes_http() -> None:
    import re

    app_dir = Path(__file__).resolve().parents[2] / "app"
    pattern = re.compile(
        r"httpx\.(AsyncClient|Client)\(|import requests|import aiohttp|urllib\.request|urlopen\("
    )
    offenders = [
        str(p.relative_to(app_dir))
        for p in app_dir.rglob("*.py")
        if p.name != "http.py" and pattern.search(p.read_text(encoding="utf-8"))
    ]
    assert offenders == []
