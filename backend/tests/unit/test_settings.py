from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.errors import ConfirmationRequiredError, NotFoundError, ValidationAppError
from app.schemas.settings import SETTINGS_REGISTRY
from app.services.settings_service import SettingsService

DEFAULTS: dict[str, Any] = {
    "modo_real": False,
    "limites": {"max_contenidos_dia": 4, "max_por_red_dia": 3, "max_atrasados_al_arrancar": 1},
    "horarios": {"horas": ["08:30", "17:30"], "zona_horaria": "America/Bogota"},
    "ia": {
        "proveedor": "claude",
        "modelo": "claude-opus-5-5",
        "effort_copy": "low",
        "effort_analisis": "medium",
        "tope_mensual_usd": 10.0,
    },
    "aprobacion_por_publicacion": True,
    "presupuesto_publicidad_semanal_cop": 0,
}


# ------------------------------------------------------------ servicio
def test_valores_por_defecto_seguros(session: Session) -> None:
    assert SettingsService(session).get_all() == DEFAULTS


def test_el_registro_cubre_todas_las_claves_pedidas() -> None:
    assert set(SETTINGS_REGISTRY) == set(DEFAULTS)


def test_guardar_y_leer(session: Session) -> None:
    service = SettingsService(session)
    service.set("presupuesto_publicidad_semanal_cop", 150000)
    assert service.get("presupuesto_publicidad_semanal_cop") == 150000
    assert SettingsService(session).get_all()["presupuesto_publicidad_semanal_cop"] == 150000
    assert session.execute(text("SELECT count(*) FROM settings")).scalar() == 1


def test_horarios_se_ordenan_y_validan(session: Session) -> None:
    service = SettingsService(session)
    out = service.set("horarios", {"horas": ["18:00", "09:15"], "zona_horaria": "America/Bogota"})
    assert out["horas"] == ["09:15", "18:00"]


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("limites", {"max_contenidos_dia": 5}),  # supera el límite duro de 4
        ("limites", {"max_por_red_dia": 4}),
        ("limites", {"max_atrasados_al_arrancar": 2}),
        ("limites", {"max_contenidos_dia": -1}),
        ("limites", {"max_contenidos_dia": "3"}),  # tipo estricto
        ("limites", {"desconocido": 1}),
        ("horarios", {"horas": ["25:00"]}),
        ("horarios", {"horas": ["8:30"]}),
        ("horarios", {"horas": []}),
        ("horarios", {"horas": ["08:30", "08:30"]}),
        ("horarios", {"horas": ["08:30"], "zona_horaria": "Marte/Olimpo"}),
        ("ia", {"proveedor": "otro"}),
        ("ia", {"effort_copy": "extremo"}),
        ("ia", {"tope_mensual_usd": -5}),
        ("ia", {"tope_mensual_usd": 10_000_000}),
        ("ia", {"modelo": "../../etc/passwd"}),
        ("presupuesto_publicidad_semanal_cop", -1),
        ("presupuesto_publicidad_semanal_cop", "mucho"),
        ("presupuesto_publicidad_semanal_cop", 1.5),
        ("modo_real", "si"),
        ("modo_real", 1),
    ],
)
def test_valores_invalidos_se_rechazan(session: Session, key: str, value: Any) -> None:
    with pytest.raises(ValidationAppError):
        SettingsService(session).set(key, value)
    assert session.execute(text("SELECT count(*) FROM settings")).scalar() == 0


def test_clave_desconocida(session: Session) -> None:
    with pytest.raises(NotFoundError):
        SettingsService(session).set("host", "0.0.0.0")
    with pytest.raises(NotFoundError):
        SettingsService(session).get("no_existe")


def test_modo_real_no_se_puede_activar_todavia(session: Session) -> None:
    service = SettingsService(session)
    with pytest.raises(ConfirmationRequiredError):
        service.set("modo_real", True)
    assert service.get("modo_real") is False
    assert service.set("modo_real", False) is False


def test_un_valor_corrupto_en_la_bd_vuelve_al_defecto(session: Session) -> None:
    service = SettingsService(session)
    service.set("presupuesto_publicidad_semanal_cop", 5)
    session.execute(text("UPDATE settings SET value = '\"basura\"' WHERE key LIKE 'presupuesto%'"))
    session.execute(
        text(
            "INSERT INTO settings(key, value, created_at, updated_at) "
            "VALUES ('limites', '{\"max_contenidos_dia\": 99}', datetime('now'), datetime('now'))"
        )
    )
    session.commit()
    all_values = service.get_all()
    assert all_values["presupuesto_publicidad_semanal_cop"] == 0
    assert all_values["limites"] == DEFAULTS["limites"]  # nunca relaja el límite duro


def test_cambiar_un_valor_deja_evento_de_auditoria_con_diff(session: Session) -> None:
    service = SettingsService(session)
    service.set("presupuesto_publicidad_semanal_cop", 7, actor="panel", session_ref="abc123")
    row = session.execute(text("SELECT actor, action, entity_id, payload FROM audit_events")).one()
    assert row.actor == "panel"
    assert row.action == "settings.update"
    assert row.entity_id == "presupuesto_publicidad_semanal_cop"
    assert '"antes": 0' in row.payload
    assert '"despues": 7' in row.payload
    assert "abc123" in row.payload


# ------------------------------------------------------------ API
def test_get_settings_devuelve_los_defaults_sin_secretos(client: TestClient) -> None:
    response = client.get("/api/settings")
    assert response.status_code == 200
    body = response.json()
    assert body["settings"] == DEFAULTS
    # Formas planas del Contrato API (P-26): ultimo_respaldo es null sin respaldos.
    assert body["modo_real"] is False and body["ultimo_respaldo"] is None
    assert set(body) == {"settings", "modo_real", "zona_horaria", "version", "ultimo_respaldo"}
    lowered = response.text.lower()
    for forbidden in ("secret", "password", "api_key", "refresh"):
        assert forbidden not in lowered


def test_put_settings_actualiza_y_persiste(
    client: TestClient, csrf_headers: dict[str, str]
) -> None:
    response = client.put(
        "/api/settings/limites", json={"valor": {"max_contenidos_dia": 2}}, headers=csrf_headers
    )
    assert response.status_code == 200
    assert response.json()["valor"] == {
        "max_contenidos_dia": 2,
        "max_por_red_dia": 3,
        "max_atrasados_al_arrancar": 1,
    }
    assert client.get("/api/settings").json()["settings"]["limites"]["max_contenidos_dia"] == 2


def test_put_settings_valida(client: TestClient, csrf_headers: dict[str, str]) -> None:
    response = client.put(
        "/api/settings/limites", json={"valor": {"max_contenidos_dia": 50}}, headers=csrf_headers
    )
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validacion"
    assert "max_contenidos_dia" in error["message"]
    assert client.get("/api/settings").json()["settings"]["limites"]["max_contenidos_dia"] == 4


def test_put_clave_desconocida_da_404(client: TestClient, csrf_headers: dict[str, str]) -> None:
    response = client.put("/api/settings/otra", json={"valor": 1}, headers=csrf_headers)
    assert response.status_code == 404


def test_put_modo_real_true_da_428(client: TestClient, csrf_headers: dict[str, str]) -> None:
    response = client.put("/api/settings/modo_real", json={"valor": True}, headers=csrf_headers)
    assert response.status_code == 428
    assert response.json()["error"]["code"] == "confirmacion_requerida"
    assert client.get("/api/settings").json()["settings"]["modo_real"] is False


def test_put_sin_csrf_o_sin_sesion_se_rechaza(client: TestClient, anon_client: TestClient) -> None:
    sin_csrf = client.put(
        "/api/settings/modo_real",
        json={"valor": False},
        headers={"Origin": "http://127.0.0.1:8765"},
    )
    assert sin_csrf.status_code == 403
    sin_sesion = TestClient(anon_client.app, base_url="http://127.0.0.1:8765").put(
        "/api/settings/modo_real", json={"valor": False}
    )
    assert sin_sesion.status_code == 401


def test_put_con_campos_extra_en_el_cuerpo_da_422(
    client: TestClient, csrf_headers: dict[str, str]
) -> None:
    response = client.put(
        "/api/settings/modo_real", json={"valor": False, "otro": 1}, headers=csrf_headers
    )
    assert response.status_code == 422
