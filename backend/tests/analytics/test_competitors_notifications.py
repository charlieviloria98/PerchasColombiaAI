"""Competidores (F9-05) y notificaciones internas (F9-06)."""

from __future__ import annotations

import ast
import socket
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

import app.competitors.service as competitors_module
from app.core.clock import FixedClock
from app.models.ai_analytics import AIGeneration, Competitor, Notification
from app.models.audit import AuditEvent
from app.models.config_models import PlatformAccount
from app.models.enums import AccountStatus, Platform, PublishStatus
from app.models.publishing import PostTarget
from app.services.notification_events import EVENTS, emit, get_prefs, scan_events, set_prefs
from app.services.notification_query import mark_all_read, unread_count
from tests.analytics.helpers import NOW, make_published

# ------------------------------------------------------------------ competidores


def test_f9_05_crud_manual_con_la_forma_del_contrato(
    client: TestClient, csrf_headers: dict[str, str]
) -> None:
    created = client.post(
        "/api/competitors",
        json={
            "nombre": "Uniformes Rivales",
            "enlace": "https://www.instagram.com/rivales",
            "nota": "Publican reels de dotaciones los martes.",
            "red": "instagram",
        },
        headers=csrf_headers,
    )
    assert created.status_code == 201
    item = created.json()
    assert item == {
        "id": item["id"],
        "nombre": "Uniformes Rivales",
        "enlace": "https://www.instagram.com/rivales",
        "nota": "Publican reels de dotaciones los martes.",
        "red": "instagram",
        "origen": "manual",
    }
    sin_enlace = client.post(
        "/api/competitors", json={"nombre": "Solo nombre"}, headers=csrf_headers
    )
    assert set(sin_enlace.json()) == {"id", "nombre", "origen"}  # lo desconocido no se inventa
    page = client.get("/api/competitors").json()
    assert page["total"] == 2 and {"items", "total", "page", "page_size"} <= set(page)
    updated = client.put(
        f"/api/competitors/{item['id']}",
        json={"nombre": "Rivales SAS", "nota": "Cambió la nota"},
        headers=csrf_headers,
    )
    assert updated.json()["nombre"] == "Rivales SAS" and "enlace" not in updated.json()
    assert client.delete(f"/api/competitors/{item['id']}", headers=csrf_headers).status_code == 204
    assert client.get("/api/competitors").json()["total"] == 1
    assert (
        client.put(
            f"/api/competitors/{item['id']}", json={"nombre": "x"}, headers=csrf_headers
        ).status_code
        == 404
    )


@pytest.mark.parametrize(
    "link",
    [
        "javascript:alert(1)",
        "file:///C:/Windows/win.ini",
        "ftp://sitio.com/x",
        "http://usuario:clave@sitio.com",
        "https://sitio.com/con espacio",
        "sitio-sin-esquema.com",
        "https://",
        "https://sitio.com/\x00x",
        "data:text/html,<script>1</script>",
    ],
)
def test_enlaces_no_validos_se_rechazan(
    client: TestClient, csrf_headers: dict[str, str], link: str
) -> None:
    response = client.post(
        "/api/competitors", json={"nombre": "X", "enlace": link}, headers=csrf_headers
    )
    assert response.status_code == 422
    assert client.get("/api/competitors").json()["total"] == 0


def test_entradas_invalidas_de_competidores(
    client: TestClient, csrf_headers: dict[str, str]
) -> None:
    for body in (
        {"nombre": ""},
        {"nombre": "   \u200b "},
        {"nombre": "x" * 201},
        {"nombre": "x", "red": "myspace"},
        {"nombre": "x", "origen": "scraping"},
        {"nombre": "x", "campo_extra": 1},
    ):
        assert (
            client.post("/api/competitors", json=body, headers=csrf_headers).status_code == 422
        ), body


def test_f9_05_el_modulo_de_competencia_no_puede_salir_a_la_red() -> None:
    """Ni importa clientes HTTP ni sockets: no hay forma de descargar una URL de un tercero."""
    source = Path(competitors_module.__file__).read_text(encoding="utf-8")
    imported: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            imported |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert not imported & {"httpx", "requests", "urllib3", "socket", "http", "aiohttp", "ftplib"}
    assert "urlopen" not in source and "urllib.request" not in source


def test_f9_05_sugerencias_de_la_ia_solo_como_texto_sin_red_ni_persistencia(
    client: TestClient,
    factory: sessionmaker[Session],
    csrf_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client.post(
        "/api/competitors",
        json={
            "nombre": "Rival Secreto",
            "enlace": "https://rival.example/perfil",
            "nota": "nota privada",
        },
        headers=csrf_headers,
    )

    def no_network(*_a: object, **_k: object) -> None:
        raise AssertionError("las sugerencias no pueden abrir conexiones")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    monkeypatch.setattr(socket, "getaddrinfo", no_network)
    response = client.post("/api/competitors/suggestions", headers=csrf_headers)
    assert response.status_code == 200
    body = response.json()
    assert body["estado"] == "ok" and body["simulado"] is True
    assert "no causalidad" in body["aviso"].lower()
    assert body["sugerencias"] and all(
        {"titulo", "propuesta", "datos_de_soporte", "confianza", "limitaciones"} <= set(s)
        for s in body["sugerencias"]
    )
    with factory() as session:
        assert len(session.scalars(select(Competitor)).all()) == 1  # nada se guarda solo
        sent = " ".join(
            str(g.prompt) + str(g.commercial_data) for g in session.scalars(select(AIGeneration))
        )
        assert (
            "Rival Secreto" not in sent
            and "rival.example" not in sent
            and "nota privada" not in sent
        )
        assert session.scalars(select(AIGeneration)).one().purpose == "competencia"


def test_competidores_se_auditan(
    client: TestClient, factory: sessionmaker[Session], csrf_headers: dict[str, str]
) -> None:
    item = client.post("/api/competitors", json={"nombre": "A"}, headers=csrf_headers).json()
    client.delete(f"/api/competitors/{item['id']}", headers=csrf_headers)
    with factory() as session:
        actions = [e.action for e in session.scalars(select(AuditEvent))]
    assert "competitors.create" in actions and "competitors.delete" in actions


# ------------------------------------------------------------------ notificaciones
def _notify(
    factory: sessionmaker[Session], clock: FixedClock, kind: str, entity: str = "1"
) -> None:
    with factory() as session:
        emit(session, clock, kind, entity_type="x", entity_id=entity)
        session.commit()


def test_listar_contar_y_marcar_leidas_segun_el_contrato(
    client: TestClient,
    factory: sessionmaker[Session],
    clock: FixedClock,
    csrf_headers: dict[str, str],
) -> None:
    assert client.get("/api/notifications/unread").json() == {"count": 0}
    for i, kind in enumerate(("publicacion_fallida", "tope_ia", "respaldo_completado")):
        _notify(factory, clock, kind, str(i))
    assert client.get("/api/notifications/unread").json() == {"count": 3}
    page = client.get("/api/notifications").json()
    assert page["total"] == 3 and page["items"][0]["titulo"] == EVENTS["respaldo_completado"].title
    first = page["items"][-1]
    assert set(first) >= {"id", "nivel", "titulo", "mensaje", "creada_en", "leida"}
    assert first["nivel"] == "error" and first["leida"] is False
    read = client.post(f"/api/notifications/{first['id']}/read", headers=csrf_headers).json()
    assert read["leida"] is True
    assert client.get("/api/notifications/unread").json() == {"count": 2}
    assert client.get("/api/notifications", params={"solo_no_leidas": "true"}).json()["total"] == 2
    assert client.post("/api/notifications/read-all", headers=csrf_headers).json() == {
        "marcadas": 2
    }
    assert client.get("/api/notifications/unread").json() == {"count": 0}
    assert client.post("/api/notifications/9999/read", headers=csrf_headers).status_code == 404
    assert client.get("/api/notifications", params={"page_size": 500}).status_code == 422


def test_preferencias_de_notificaciones(client: TestClient, csrf_headers: dict[str, str]) -> None:
    default = {"errores": True, "presupuesto": True, "resumen_semanal": True}
    assert client.get("/api/settings/notifications").json() == default
    new = {"errores": False, "presupuesto": True, "resumen_semanal": False}
    assert client.put("/api/settings/notifications", json=new, headers=csrf_headers).json() == new
    assert client.get("/api/settings/notifications").json() == new
    for bad in (
        {"errores": "false", "presupuesto": True, "resumen_semanal": True},
        {"errores": 0, "presupuesto": True, "resumen_semanal": True},
        {"errores": True},
        {**new, "otra": True},
    ):
        assert (
            client.put("/api/settings/notifications", json=bad, headers=csrf_headers).status_code
            == 422
        )


def test_las_preferencias_apagan_solo_lo_que_corresponde(
    factory: sessionmaker[Session], clock: FixedClock
) -> None:
    with factory() as session:
        set_prefs(session, {"errores": False, "presupuesto": False, "resumen_semanal": False})
        session.commit()
        assert emit(session, clock, "publicacion_fallida", entity_type="t", entity_id="1") is None
        assert emit(session, clock, "tope_ia", entity_type="t", entity_id="1") is None
        assert emit(session, clock, "resumen_semanal", entity_type="t", entity_id="1") is None
        # lo que exige una decisión del dueño o es de seguridad NO se puede apagar
        for kind in (
            "aprobacion_pendiente",
            "aprobacion_caducada",
            "documento_maestro_pendiente",
            "respaldo_fallido",
        ):
            assert emit(session, clock, kind, entity_type="t", entity_id="1") is not None
        assert get_prefs(session) == {
            "errores": False,
            "presupuesto": False,
            "resumen_semanal": False,
        }


@pytest.mark.parametrize(
    "kind",
    [
        "cadena_auditoria_rota",
        "disyuntor_activado",
        "pausa_automatica",
        "token_caducado",
        "validador_rechazos",
    ],
)
def test_f9_06_los_avisos_de_seguridad_siempre_se_envian(
    factory: sessionmaker[Session], clock: FixedClock, kind: str
) -> None:
    with factory() as session:
        set_prefs(session, {"errores": False, "presupuesto": False, "resumen_semanal": False})
        note = emit(session, clock, kind, entity_type="seguridad", entity_id="1")
        session.commit()
        assert note is not None and note.level.value in ("ERROR", "CRITICA")
        assert note.title == EVENTS[kind].title


def test_f9_06_el_texto_pasa_por_el_filtro_de_redaccion(
    factory: sessionmaker[Session], clock: FixedClock
) -> None:
    fake = "".join(["gh", "p_", "FAKE" * 9])  # armado en la prueba
    with factory() as session:
        note = emit(
            session,
            clock,
            "publicacion_fallida",
            entity_type="t",
            entity_id="9",
            detail=f"Respuesta: token={fake} rechazado.",
        )
        session.commit()
        assert note is not None and fake not in note.message


def test_los_eventos_no_se_duplican_por_entidad(
    factory: sessionmaker[Session], clock: FixedClock
) -> None:
    _notify(factory, clock, "publicacion_fallida", "7")
    _notify(factory, clock, "publicacion_fallida", "7")
    _notify(factory, clock, "publicacion_omitida", "7")  # otro tipo de evento, misma entidad
    with factory() as session:
        assert len(session.scalars(select(Notification)).all()) == 2


def test_el_escaneo_avisa_de_fallos_omisiones_y_cuentas_caidas_una_sola_vez(
    factory: sessionmaker[Session], clock: FixedClock
) -> None:
    failed = make_published(factory, status=PublishStatus.FALLIDO, published_at=NOW)
    skipped = make_published(factory, status=PublishStatus.OMITIDO, published_at=NOW)
    make_published(factory, status=PublishStatus.PUBLICADO, published_at=NOW)
    with factory() as session:  # el reloj de las pruebas es fijo: se alinean las marcas de tiempo
        for target_id in (failed, skipped):
            target = session.get(PostTarget, target_id)
            assert target is not None
            target.updated_at = NOW
        session.commit()
    now = clock.now()
    with factory() as session:
        session.add_all(
            [
                PlatformAccount(
                    platform=Platform.FACEBOOK,
                    display_name="Página",
                    status=AccountStatus.EXPIRADA,
                    created_at=now,
                    updated_at=now,
                ),
                PlatformAccount(
                    platform=Platform.INSTAGRAM,
                    display_name="Sim",
                    status=AccountStatus.ERROR,
                    is_simulator=True,
                    created_at=now,
                    updated_at=now,
                ),
                PlatformAccount(
                    platform=Platform.TIKTOK,
                    display_name="Ok",
                    status=AccountStatus.CONECTADA,
                    created_at=now,
                    updated_at=now,
                ),
            ]
        )
        session.commit()
        assert scan_events(session, clock) == 3  # fallida, omitida y la cuenta expirada real
        session.commit()
        titles = sorted(n.title for n in session.scalars(select(Notification)))
        assert titles == sorted(
            [
                EVENTS["publicacion_fallida"].title,
                EVENTS["publicacion_omitida"].title,
                EVENTS["cuenta_desconectada"].title,
            ]
        )
        assert scan_events(session, clock) == 0  # idempotente
        clock.advance(timedelta(days=5))
        assert scan_events(session, clock) == 0  # lo viejo ya no se reanuncia


def test_marcar_todas_leidas_y_contar(factory: sessionmaker[Session], clock: FixedClock) -> None:
    for i in range(3):
        _notify(factory, clock, "tope_ia", str(i))
    with factory() as session:
        assert unread_count(session) == 3
        assert mark_all_read(session, clock) == 3
        assert unread_count(session) == 0


def test_la_ruta_de_preferencias_va_antes_de_la_generica(app: FastAPI) -> None:
    prefixes = [
        str(getattr(getattr(r, "original_router", None), "prefix", getattr(r, "path", "")))
        for r in app.router.routes
    ]
    assert prefixes.index("/api/settings/notifications") < prefixes.index("/api/settings")
