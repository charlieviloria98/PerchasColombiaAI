"""F7-04 / P-05 / P-27 / P-31: código de confirmación de 6 dígitos, de un solo uso."""

from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.confirmation.service import (
    CODE_TTL,
    ConfirmationHardLockedError,
    ConfirmationLockedError,
    ConfirmationService,
    ConfirmationThrottledError,
)
from app.core.clock import FixedClock
from app.core.errors import ConfirmationRequiredError
from app.models.audit import AuditEvent
from tests.wiring.conftest import START

Sink = list[tuple[str, str]]


def _service(clock: FixedClock, sink: Sink) -> ConfirmationService:
    return ConfirmationService(clock, lambda action, code, ttl: sink.append((action, code)))


# ------------------------------------------------------------------------------ servicio
def test_F7_04_el_codigo_tiene_6_digitos_y_es_de_un_solo_uso() -> None:
    sink: Sink = []
    svc = _service(FixedClock(START), sink)
    svc.request("restaurar_respaldo")
    (_, code) = sink[0]
    assert len(code) == 6 and code.isdigit()
    assert svc.verify(code, "restaurar_respaldo") is True
    assert svc.verify(code, "restaurar_respaldo") is False  # ya se usó


def test_F7_04_el_codigo_es_de_una_accion_y_no_sirve_para_otra() -> None:
    sink: Sink = []
    svc = _service(FixedClock(START), sink)
    svc.request("restaurar_respaldo")
    assert svc.verify(sink[0][1], "desactivar_aprobacion") is False


def test_F7_04_caduca() -> None:
    clock, sink = FixedClock(START), []
    svc = _service(clock, sink)
    svc.request("cambiar_limites")
    clock.advance(CODE_TTL + timedelta(seconds=1))
    assert svc.verify(sink[0][1], "cambiar_limites") is False


def test_F7_04_tres_intentos_fallidos_queman_el_codigo() -> None:
    sink: Sink = []
    svc = _service(FixedClock(START), sink)
    svc.request("cambiar_limites")
    good = sink[0][1]
    wrong = "000000" if good != "000000" else "111111"
    assert [svc.verify(wrong, "cambiar_limites") for _ in range(3)] == [False] * 3
    assert svc.verify(good, "cambiar_limites") is False  # ya quemado


def test_F7_04_bloqueo_global_tras_cinco_fallos() -> None:
    clock, sink = FixedClock(START), []
    svc = _service(clock, sink)
    for _ in range(5):
        svc.verify("9999", "cambiar_limites")
    with pytest.raises(ConfirmationLockedError):
        svc.request("cambiar_limites")
    clock.advance(timedelta(minutes=16))
    svc.request("cambiar_limites")  # el bloqueo terminó
    assert svc.verify(sink[-1][1], "cambiar_limites") is True


def test_F7_04_separacion_minima_entre_peticiones() -> None:
    clock, sink = FixedClock(START), []
    svc = _service(clock, sink)
    svc.request("cambiar_limites")
    with pytest.raises(ConfirmationThrottledError):
        svc.request("cambiar_limites")
    clock.advance(timedelta(seconds=6))
    svc.request("cambiar_limites")


def test_F7_04_sin_codigo_o_incorrecto_da_428() -> None:
    svc = _service(FixedClock(START), [])
    with pytest.raises(ConfirmationRequiredError):
        svc.require(None, "cambiar_limites")
    with pytest.raises(ConfirmationRequiredError):
        svc.require("1234", "cambiar_limites")


# ------------------------------------------------------------------------------------ API
def _code(client: TestClient, csrf: dict[str, str], codes: Sink, action: str) -> str:
    before = len(codes)
    r = client.post("/api/confirmation/request", json={"accion": action}, headers=csrf)
    assert r.status_code == 200, r.text
    assert r.json()["expira_en_segundos"] == 120
    assert len(codes) == before + 1 and codes[-1][0] == action
    # El código NUNCA viaja en la respuesta HTTP (T-05: el agente del navegador no lo ve).
    assert codes[-1][1] not in r.text
    return codes[-1][1]


def test_F7_04_la_respuesta_de_la_peticion_no_contiene_el_codigo(
    client: TestClient, csrf_headers: dict[str, str], codes: Sink
) -> None:
    _code(client, csrf_headers, codes, "desactivar_aprobacion")
    r = client.post("/api/confirmation/request", json={"accion": "inventada"}, headers=csrf_headers)
    assert r.status_code == 422


def test_F7_04_desactivar_la_aprobacion_exige_el_codigo(
    client: TestClient, csrf_headers: dict[str, str], codes: Sink
) -> None:
    assert (
        client.post("/api/approvals/desactivar", json={}, headers=csrf_headers).status_code == 428
    )
    bad = client.post("/api/approvals/desactivar", json={"codigo": "0000"}, headers=csrf_headers)
    assert bad.status_code == 428
    assert client.get("/api/approvals/config").json()["activa"] is True
    code = _code(client, csrf_headers, codes, "desactivar_aprobacion")
    ok = client.post("/api/approvals/desactivar", json={"codigo": code}, headers=csrf_headers)
    assert ok.status_code == 200 and ok.json()["activa"] is False
    # Un solo uso: el mismo código no vuelve a servir.
    client.post("/api/approvals/activar", json={}, headers=csrf_headers)
    again = client.post("/api/approvals/desactivar", json={"codigo": code}, headers=csrf_headers)
    assert again.status_code == 428


def test_F7_04_reanudar_cambiar_limites_y_horarios_exigen_codigo(
    client: TestClient, csrf_headers: dict[str, str], codes: Sink
) -> None:
    pause = client.post("/api/automation/pause", json={"confirmacion": True}, headers=csrf_headers)
    assert pause.status_code == 200  # pausar es la dirección segura: no pide código
    resume = {"confirmacion": True}
    assert (
        client.post("/api/automation/resume", json=resume, headers=csrf_headers).status_code == 428
    )
    code = _code(client, csrf_headers, codes, "reanudar_automatizacion")
    ok = client.post(
        "/api/automation/resume", json={**resume, "codigo": code}, headers=csrf_headers
    )
    assert ok.status_code == 200, ok.text

    limits = {"valor": {"max_contenidos_dia": 1}}
    assert client.put("/api/settings/limites", json=limits, headers=csrf_headers).status_code == 428
    code = _code(client, csrf_headers, codes, "cambiar_limites")
    done = client.put(
        "/api/settings/limites", json={**limits, "codigo": code}, headers=csrf_headers
    )
    assert done.status_code == 200
    sched = {"manana": "09:00", "tarde": "18:00"}
    assert client.put("/api/schedule", json=sched, headers=csrf_headers).status_code == 428
    code = _code(client, csrf_headers, codes, "cambiar_horarios")
    done = client.put("/api/schedule", json={**sched, "codigo": code}, headers=csrf_headers)
    assert done.status_code == 200


def test_F7_04_el_codigo_tambien_se_acepta_en_la_cabecera(
    client: TestClient, csrf_headers: dict[str, str], codes: Sink
) -> None:
    code = _code(client, csrf_headers, codes, "cambiar_limites")
    r = client.put(
        "/api/settings/limites",
        json={"valor": {"max_contenidos_dia": 2}},
        headers={**csrf_headers, "X-Confirm-Code": code},
    )
    assert r.status_code == 200


def test_F7_04_desconectar_cuentas_exige_codigo(
    client: TestClient, csrf_headers: dict[str, str], codes: Sink
) -> None:
    for path in ("/api/oauth/google/disconnect", "/api/composio/disconnect"):
        assert client.post(path, headers=csrf_headers).status_code == 428
    code = _code(client, csrf_headers, codes, "desconectar_cuenta")
    ok = client.post("/api/composio/disconnect", json={"codigo": code}, headers=csrf_headers)
    assert ok.status_code == 200


def test_F7_04_restaurar_exige_el_codigo_ademas_de_la_palabra(
    app: FastAPI, client: TestClient, csrf_headers: dict[str, str], codes: Sink
) -> None:
    verifier = app.state.analytics.confirmation_verifier
    assert verifier is not None and verifier("0000") is False
    code = _code(client, csrf_headers, codes, "restaurar_respaldo")
    assert verifier(code) is True


def test_F7_04_modo_real_sigue_cerrado_desde_la_api(
    client: TestClient, csrf_headers: dict[str, str], codes: Sink
) -> None:
    code = _code(client, csrf_headers, codes, "activar_modo_real")
    r = client.put(
        "/api/settings/modo_real", json={"valor": True, "codigo": code}, headers=csrf_headers
    )
    assert r.status_code == 428  # F8-10: no se abre desde la API


def test_F7_04_todo_queda_auditado_sin_el_codigo(
    app: FastAPI, client: TestClient, csrf_headers: dict[str, str], codes: Sink
) -> None:
    code = _code(client, csrf_headers, codes, "cambiar_limites")
    client.put("/api/settings/limites", json={"valor": {}, "codigo": "0000"}, headers=csrf_headers)
    client.put("/api/settings/limites", json={"valor": {}, "codigo": code}, headers=csrf_headers)
    with app.state.session_factory() as s:
        events = list(s.scalars(select(AuditEvent).where(AuditEvent.actor == "confirmacion")))
    actions = [e.action for e in events]
    assert "confirmation.requested" in actions and "confirmation.verified" in actions
    assert "confirmation.failed" in actions
    assert all(code not in str(e.payload) for e in events)


# ------------------------------------------------------------- F-03 / F-08 / F-10 (auditoría final)
def test_F03_fallos_espaciados_bloquean_por_dia() -> None:
    """Un fallo cada 3 min eludía la ventana de 10 min; el cupo de 24 h lo corta."""
    clock, sink = FixedClock(START), []
    alerts: list[str] = []
    svc = ConfirmationService(clock, lambda a, c, t: sink.append((a, c)), alert=alerts.append)
    for _ in range(10):
        svc.verify("999999", "cambiar_limites")
        clock.advance(timedelta(minutes=3))
    assert svc.hard_locked is True
    clock.advance(timedelta(hours=30))  # ni el tiempo lo levanta: solo reiniciar la app
    with pytest.raises(ConfirmationHardLockedError):
        svc.request("cambiar_limites")
    assert svc.verify("123456", "cambiar_limites") is False
    assert alerts and "BLOQUEADOS" in alerts[-1]  # aviso en la consola
    assert all("999999" not in a for a in alerts)  # el aviso no lleva códigos


def test_F03_aviso_desde_el_tercer_fallo_y_un_reinicio_desbloquea() -> None:
    clock, sink = FixedClock(START), []
    alerts: list[str] = []
    svc = ConfirmationService(clock, lambda a, c, t: sink.append((a, c)), alert=alerts.append)
    svc.verify("1", "cambiar_limites")
    svc.verify("2", "cambiar_limites")
    assert alerts == []
    svc.verify("3", "cambiar_limites")
    assert len(alerts) == 1
    fresh = ConfirmationService(clock, lambda a, c, t: sink.append((a, c)))  # reinicio del lanzador
    fresh.request("cambiar_limites")
    assert fresh.verify(sink[-1][1], "cambiar_limites") is True


def test_F08_codigo_de_otra_sesion_rechazado() -> None:
    sink: Sink = []
    svc = _service(FixedClock(START), sink)
    svc.request("cambiar_limites", session_ref="sesion-A")
    code = sink[0][1]
    assert svc.verify(code, "cambiar_limites", session_ref="sesion-B") is False
    assert svc.verify(code, "cambiar_limites", session_ref="sesion-A") is True


def test_F10_credenciales_y_cuentas_exigen_codigo(
    clock: FixedClock, client: TestClient, csrf_headers: dict[str, str], codes: Sink
) -> None:
    key = {"api_key": "prueba-" + "x" * 12}
    google = {"client_id": "i" * 12 + ".apps.googleusercontent.com", "client_secret": "s" * 20}
    accounts = {"facebook": {"connected_account_id": "ca_abc", "target_id": "12345"}}
    calls = (
        ("POST", "/api/composio/credentials", key, "guardar_credenciales"),
        ("POST", "/api/oauth/google/credentials", google, "guardar_credenciales"),
        ("PUT", "/api/composio/accounts", accounts, "cambiar_cuenta_publicacion"),
    )
    for method, path, body, action in calls:
        assert client.request(method, path, json=body, headers=csrf_headers).status_code == 428
        wrong = {**body, "codigo": "000000"}
        assert client.request(method, path, json=wrong, headers=csrf_headers).status_code == 428
        clock.advance(timedelta(minutes=11))  # fuera de la ventana de bloqueo corto
        code = _code(client, csrf_headers, codes, action)
        ok = client.request(method, path, json={**body, "codigo": code}, headers=csrf_headers)
        assert ok.status_code != 428, (path, ok.text)
        replay = client.request(method, path, json={**body, "codigo": code}, headers=csrf_headers)
        assert replay.status_code == 428  # un solo uso


def test_acciones_propias_de_ia_y_respaldo_externo(
    clock: FixedClock, client: TestClient, csrf_headers: dict[str, str], codes: Sink
) -> None:
    from app.api.ai_credentials import CODE_ACTION
    from app.api.backups import EXTERNAL_ACTION

    assert CODE_ACTION == "guardar_credenciales"
    assert EXTERNAL_ACTION == "respaldo_destino_externo"
    clock.advance(timedelta(minutes=11))
    code = _code(client, csrf_headers, codes, "respaldo_destino_externo")
    clock.advance(timedelta(minutes=11))
    other = client.request(
        "DELETE", "/api/ai/credentials", json={"codigo": code}, headers=csrf_headers
    )
    assert other.status_code == 428  # el código de otra acción no sirve
    clock.advance(timedelta(minutes=11))
    mine = _code(client, csrf_headers, codes, "guardar_credenciales")
    ok = client.request(
        "DELETE", "/api/ai/credentials", json={"codigo": mine}, headers=csrf_headers
    )
    assert ok.status_code != 428
