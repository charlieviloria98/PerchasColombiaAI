"""Endpoints de la Fase 2 (formas del Contrato API), CSRF, 401 y M-05 al arrancar."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.automation.engine import AutomationEngine
from app.automation.queue import make_idempotency_key
from app.core.config import Settings
from app.core.secrets import InMemorySecretStore
from app.main import create_app
from app.models.audit import AuditEvent, ErrorLog
from app.models.enums import Platform
from app.models.enums import PublishStatus as S
from app.models.publishing import PostTarget
from app.services.error_log_service import record_error

from .conftest import FB, IG, START, make_target, set_setting

BASE = "http://127.0.0.1:8765"


def engine_of(app: FastAPI) -> AutomationEngine:
    engine: AutomationEngine = app.state.automation
    return engine


def factory_of(app: FastAPI) -> sessionmaker[Session]:
    factory: sessionmaker[Session] = app.state.session_factory
    return factory


def sin_aprobacion(app: FastAPI) -> None:
    """Estas pruebas son de la mecánica de la cola, no de la aprobación (ADR-021)."""
    set_setting(factory_of(app), "aprobacion_por_publicacion", False)


# ------------------------------------------------------------------ 401
@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/automation"),
        ("POST", "/api/automation/pause"),
        ("POST", "/api/automation/resume"),
        ("GET", "/api/system/status"),
        ("GET", "/api/errors"),
        ("POST", "/api/errors/1/retry"),
        ("POST", "/api/errors/1/reviewed"),
        ("GET", "/api/schedule"),
        ("PUT", "/api/schedule"),
        ("GET", "/api/posts"),
    ],
)
def test_sin_sesion_todo_da_401(anon_client: TestClient, method: str, path: str) -> None:
    response = anon_client.request(method, path)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "sesion_requerida"


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("POST", "/api/automation/pause", {"confirmacion": True}),
        ("POST", "/api/automation/resume", {"confirmacion": True}),
        ("PUT", "/api/schedule", {"manana": "08:00", "tarde": "17:00"}),
        ("POST", "/api/errors/1/retry", None),
        ("POST", "/api/errors/1/reviewed", None),
    ],
)
def test_mutaciones_exigen_csrf(
    client: TestClient, method: str, path: str, body: dict[str, object] | None
) -> None:
    sin_token = client.request(
        method, path, json=body, headers={"Origin": BASE, "Content-Type": "application/json"}
    )
    assert sin_token.status_code == 403
    sin_origin = client.request(method, path, json=body)
    assert sin_origin.status_code == 403


# ------------------------------------------------------------------ /api/automation
def test_automation_forma_exacta(client: TestClient) -> None:
    data = client.get("/api/automation").json()
    assert set(data) == {"activa", "motor", "en_cola", "vencidas"}  # proxima_publicacion opcional
    assert data == {"activa": True, "motor": "detenido", "en_cola": 0, "vencidas": 0}


def test_automation_cuenta_cola_vencidas_y_proxima(client: TestClient, app: FastAPI) -> None:
    sin_aprobacion(app)
    engine = engine_of(app)
    factory = factory_of(app)
    now = engine.clock.now()
    for run_at in (now - timedelta(hours=2), now + timedelta(hours=3), now + timedelta(hours=5)):
        target = make_target(factory, FB)
        engine.queue.enqueue(
            idempotency_key=f"k{run_at.isoformat()}", run_at=run_at, post_target_id=target
        )
    data = client.get("/api/automation").json()
    assert data["en_cola"] == 3 and data["vencidas"] == 1
    expected = (now + timedelta(hours=3)).astimezone().isoformat()
    assert datetime.fromisoformat(data["proxima_publicacion"]) == datetime.fromisoformat(expected)
    assert data["proxima_publicacion"].endswith("-05:00")


def test_pausar_y_reanudar_con_confirmacion_y_auditoria(
    client: TestClient, csrf_headers: dict[str, str], app: FastAPI
) -> None:
    paused = client.post("/api/automation/pause", json={"confirmacion": True}, headers=csrf_headers)
    assert paused.status_code == 200
    assert paused.json()["activa"] is False
    assert client.get("/api/automation").json()["activa"] is False
    resumed = client.post(
        "/api/automation/resume", json={"confirmacion": True}, headers=csrf_headers
    )
    assert resumed.json()["activa"] is True
    with factory_of(app)() as s:
        events = s.scalars(
            select(AuditEvent).where(
                AuditEvent.action.in_(["automation.pause", "automation.resume"])
            )
        ).all()
        assert [e.action for e in events] == ["automation.pause", "automation.resume"]
        assert all(e.actor == "panel" and e.payload and e.payload["session"] for e in events)


def test_pausa_sin_confirmacion_da_428(client: TestClient, csrf_headers: dict[str, str]) -> None:
    response = client.post(
        "/api/automation/pause", json={"confirmacion": False}, headers=csrf_headers
    )
    assert response.status_code == 428
    assert response.json()["error"]["code"] == "confirmacion_requerida"
    assert client.get("/api/automation").json()["activa"] is True


@pytest.mark.parametrize("body", [{}, {"confirmacion": "si"}, {"confirmacion": True, "x": 1}])
def test_pausa_con_cuerpo_invalido_da_422(
    client: TestClient, csrf_headers: dict[str, str], body: dict[str, object]
) -> None:
    assert client.post("/api/automation/pause", json=body, headers=csrf_headers).status_code == 422


def test_pausa_por_plataforma(
    client: TestClient, csrf_headers: dict[str, str], app: FastAPI
) -> None:
    body = {"confirmacion": True, "plataforma": "instagram"}
    assert client.post("/api/automation/pause", json=body, headers=csrf_headers).status_code == 200
    assert client.get("/api/automation").json()["activa"] is True  # la global sigue activa
    assert engine_of(app).pause.check(IG).paused
    assert not engine_of(app).pause.check(FB).paused
    client.post("/api/automation/resume", json=body, headers=csrf_headers)
    assert not engine_of(app).pause.check(IG).paused


def test_no_se_puede_reanudar_con_la_cadena_de_auditoria_rota(
    client: TestClient, csrf_headers: dict[str, str], app: FastAPI
) -> None:
    app.state.automation_paused = True
    app.state.audit_chain_ok = False
    data = client.get("/api/automation").json()
    assert data["activa"] is False and data["motor"] == "error"
    response = client.post(
        "/api/automation/resume", json={"confirmacion": True}, headers=csrf_headers
    )
    assert response.status_code == 409
    assert "auditoría" in response.json()["error"]["message"]


def test_no_se_puede_reanudar_con_el_archivo_PAUSA(
    client: TestClient, csrf_headers: dict[str, str], app: FastAPI
) -> None:
    sentinel = app.state.settings.db_dir / "PAUSA"
    sentinel.write_text("", encoding="utf-8")
    response = client.post(
        "/api/automation/resume", json={"confirmacion": True}, headers=csrf_headers
    )
    assert response.status_code == 409
    assert client.get("/api/automation").json()["activa"] is False


# ------------------------------------------------------------------ /api/system/status
def test_system_status_forma_y_valores(client: TestClient) -> None:
    data = client.get("/api/system/status").json()
    services = data["servicios"]
    assert [s["id"] for s in services] == [
        "drive", "claude", "facebook", "instagram", "tiktok", "whatsapp", "motor",
    ]  # fmt: skip
    for service in services[:-1]:
        assert service == {"id": service["id"], "estado": "sin_configurar", "simulado": True}
    motor = services[-1]
    assert motor["estado"] == "sin_conexion" and motor["simulado"] is True
    assert motor["detalle"] == "El motor está detenido."


def test_system_status_con_el_motor_en_marcha(settings: Settings) -> None:
    app = create_app(settings, bootstrap_sink=lambda _t: None, start_automation=True)
    with TestClient(app, base_url=BASE) as c:
        assert engine_of(app).scheduler_running
        engine = engine_of(app)
        engine.tick()
        assert engine.status().last_tick_at is not None
        c.get("/api/health")
    assert not engine_of(app).scheduler_running  # apagado limpio con el servidor


# ------------------------------------------------------------------ /api/errors
def seed_error(app: FastAPI, *, retryable_job: bool = True) -> tuple[int, str | None]:
    sin_aprobacion(app)
    engine = engine_of(app)
    factory = factory_of(app)
    job_id = None
    if retryable_job:
        target = make_target(factory, FB)
        job, _ = engine.queue.enqueue(
            idempotency_key="fail-1", run_at=START, post_target_id=target, max_attempts=1
        )
        engine.queue.claim_specific(job.id, "w")
        engine.queue.transition(
            job.id, S.FALLIDO, worker_id="w", event_type="job.failed", reason="prueba"
        )
        job_id = job.id
    with factory() as s:
        row = record_error(
            s,
            engine.clock,
            source="motor",
            code="error_permanente",
            que_paso="Facebook rechazó la publicación.",
            que_hacer="Revise la cuenta y use Reintentar.",
            gravedad="alta",
            job_id=job_id,
            reintentable=retryable_job,
        )
        s.commit()
        return row.id, job_id


def test_errors_forma_exacta_y_paginacion(client: TestClient, app: FastAPI) -> None:
    error_id, _ = seed_error(app)
    data = client.get("/api/errors", params={"page": 1, "page_size": 5}).json()
    assert set(data) == {"items", "total", "page", "page_size"}
    assert data["total"] == 1 and data["page"] == 1 and data["page_size"] == 5
    (item,) = data["items"]
    assert set(item) == {
        "id", "gravedad", "ocurrio_en", "que_paso", "que_hacer", "revisado", "reintentable",
    }  # fmt: skip
    assert item["id"] == error_id and item["gravedad"] == "alta"
    assert item["revisado"] is False and item["reintentable"] is True
    assert datetime.fromisoformat(item["ocurrio_en"]).utcoffset() is not None
    assert client.get("/api/errors", params={"page_size": 101}).status_code == 422
    assert client.get("/api/errors", params={"page": 0}).status_code == 422


def test_errors_de_otra_fuente_se_muestran_con_valores_seguros(
    client: TestClient, app: FastAPI
) -> None:
    with factory_of(app)() as s:
        s.add(ErrorLog(source="otro", message="Algo pasó", created_at=START))
        s.commit()
    (item,) = client.get("/api/errors").json()["items"]
    assert item["que_paso"] == "Algo pasó" and item["que_hacer"]
    assert item["gravedad"] == "media" and item["reintentable"] is False


def test_reintentar_error_reprograma_el_trabajo_y_lo_marca_revisado(
    client: TestClient, csrf_headers: dict[str, str], app: FastAPI
) -> None:
    error_id, job_id = seed_error(app)
    assert job_id
    response = client.post(f"/api/errors/{error_id}/retry", headers=csrf_headers)
    assert response.status_code == 204
    job = engine_of(app).queue.get(job_id)
    assert job.status is S.REPROGRAMADO and job.attempts == 0
    item = client.get("/api/errors").json()["items"][0]
    assert item["revisado"] is True and item["reintentable"] is False
    again = client.post(f"/api/errors/{error_id}/retry", headers=csrf_headers)
    assert again.status_code == 409


def test_marcar_error_como_revisado(
    client: TestClient, csrf_headers: dict[str, str], app: FastAPI
) -> None:
    error_id, _ = seed_error(app, retryable_job=False)
    assert client.post(f"/api/errors/{error_id}/reviewed", headers=csrf_headers).status_code == 204
    assert client.get("/api/errors").json()["items"][0]["revisado"] is True
    assert client.post(f"/api/errors/{error_id}/retry", headers=csrf_headers).status_code == 409
    assert client.post("/api/errors/9999/reviewed", headers=csrf_headers).status_code == 404
    assert client.post("/api/errors/9999/retry", headers=csrf_headers).status_code == 404


# ------------------------------------------------------------------ /api/schedule
def test_schedule_get_por_defecto(client: TestClient) -> None:
    assert client.get("/api/schedule").json() == {
        "manana": "08:30",
        "tarde": "17:30",
        "zona_horaria": "America/Bogota",
    }


def test_schedule_put_valido_persiste_audita_y_reprograma(
    client: TestClient, csrf_headers: dict[str, str], app: FastAPI
) -> None:
    response = client.put(
        "/api/schedule", json={"manana": "09:00", "tarde": "18:15"}, headers=csrf_headers
    )
    assert response.status_code == 200
    assert response.json() == {
        "manana": "09:00",
        "tarde": "18:15",
        "zona_horaria": "America/Bogota",
    }
    assert client.get("/api/schedule").json()["tarde"] == "18:15"
    with factory_of(app)() as s:
        event = s.scalars(select(AuditEvent).where(AuditEvent.action == "settings.update")).one()
        assert (
            event.actor == "panel"
            and event.payload
            and event.payload["despues"]["horas"]
            == [
                "09:00",
                "18:15",
            ]
        )


@pytest.mark.parametrize(
    "body",
    [
        {"manana": "9:00", "tarde": "18:00"},
        {"manana": "25:00", "tarde": "18:00"},
        {"manana": "08:60", "tarde": "18:00"},
        {"manana": "17:00", "tarde": "08:00"},  # mañana después de tarde
        {"manana": "10:00", "tarde": "10:00"},
        {"manana": "10:00", "tarde": "10:30"},  # menos de 60 min
        {"manana": "08:00"},
        {"manana": "08:00", "tarde": "18:00", "zona_horaria": "UTC"},
        {"manana": 800, "tarde": 1800},
    ],
)
def test_schedule_put_invalido_da_422_y_no_cambia_nada(
    client: TestClient, csrf_headers: dict[str, str], body: dict[str, object]
) -> None:
    response = client.put("/api/schedule", json=body, headers=csrf_headers)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validacion"
    assert client.get("/api/schedule").json()["manana"] == "08:30"


# ------------------------------------------------------------------ /api/posts
def seed_posts(app: FastAPI) -> None:
    factory = factory_of(app)
    engine = engine_of(app)
    specs = [
        (FB, "Perchas de madera", S.PUBLICADO),
        (IG, "Perchas de bambú", S.PROGRAMADO),
        (FB, "Bordados 100% personalizados", S.OMITIDO),
        (Platform.TIKTOK, "Estampados nuevos", S.FALLIDO),
        (IG, "Dotaciones", S.PROGRAMADO),
    ]
    for i, (platform, caption, status) in enumerate(specs):
        target_id = make_target(factory, platform, caption=caption)
        with factory() as s:
            t = s.get(PostTarget, target_id)
            assert t is not None
            t.status = status
            t.scheduled_for = START + timedelta(days=i)
            if status is S.PUBLICADO:
                t.published_at = START
                t.is_simulated = True
                t.external_id = "SIM-FA-000001"
            if status is S.OMITIDO:
                t.error_message = "La promoción ya caducó."
            s.commit()
    assert engine


def test_posts_forma_exacta(client: TestClient, app: FastAPI) -> None:
    seed_posts(app)
    data = client.get("/api/posts", params={"orden": "fecha:asc"}).json()
    assert set(data) == {"items", "total", "page", "page_size"}
    assert data["total"] == 5 and data["page"] == 1 and data["page_size"] == 20
    first = data["items"][0]
    assert set(first) <= {
        "id", "titulo", "texto", "red", "estado", "programada_para", "publicada_en",
        "simulado", "miniatura_url", "campana", "motivo", "external_id",
    }  # fmt: skip
    assert {"id", "red", "estado", "simulado"} <= set(first)
    assert first["red"] == "facebook" and first["estado"] == "publicado"
    assert first["simulado"] is True and first["titulo"] == "Perchas de madera"
    assert first["programada_para"].endswith("-05:00")
    assert "publicada_en" in first
    omitted = next(i for i in data["items"] if i["estado"] == "omitido")
    assert omitted["motivo"] == "La promoción ya caducó."
    pending = next(i for i in data["items"] if i["estado"] == "programado")
    assert pending["simulado"] is True and "publicada_en" not in pending


def test_posts_filtros_busqueda_orden_y_paginas(client: TestClient, app: FastAPI) -> None:
    seed_posts(app)
    by_red = client.get("/api/posts", params={"red": "instagram"}).json()
    assert by_red["total"] == 2 and {i["red"] for i in by_red["items"]} == {"instagram"}
    by_state = client.get("/api/posts", params={"estado": "programado"}).json()
    assert by_state["total"] == 2
    found = client.get("/api/posts", params={"q": "bambú"}).json()
    assert [i["titulo"] for i in found["items"]] == ["Perchas de bambú"]
    wildcard = client.get("/api/posts", params={"q": "%"}).json()  # el % se escapa
    assert wildcard["total"] == 1 and "100%" in wildcard["items"][0]["texto"]
    asc = client.get("/api/posts", params={"orden": "titulo:asc"}).json()["items"]
    titles = [i["titulo"] for i in asc]
    assert titles == sorted(titles)
    desc = client.get("/api/posts", params={"orden": "fecha:desc"}).json()["items"]
    assert desc[0]["titulo"] == "Dotaciones"
    page2 = client.get(
        "/api/posts", params={"page": 2, "page_size": 2, "orden": "fecha:asc"}
    ).json()
    assert page2["total"] == 5 and page2["page"] == 2 and len(page2["items"]) == 2
    assert page2["items"][0]["titulo"] == "Bordados 100% personalizados"


@pytest.mark.parametrize(
    "params",
    [
        {"orden": "id:asc"},
        {"orden": "titulo:sideways"},
        {"orden": "titulo;DROP TABLE posts:asc"},
        {"orden": "fecha:asc,id:desc"},
        {"orden": "(select 1):asc"},
        {"red": "myspace"},
        {"estado": "borrado"},
        {"page_size": 1000},
        {"page": -1},
        {"q": "x" * 101},
    ],
)
def test_posts_rechaza_orden_y_filtros_fuera_de_la_lista_blanca(
    client: TestClient, params: dict[str, object]
) -> None:
    seed = client.get("/api/posts", params={})
    assert seed.status_code == 200
    response = client.get("/api/posts", params=params)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validacion"


def test_posts_inyeccion_en_q_es_texto_literal(client: TestClient, app: FastAPI) -> None:
    seed_posts(app)
    data = client.get("/api/posts", params={"q": "' OR 1=1 --"}).json()
    assert data["total"] == 0
    assert client.get("/api/posts").json()["total"] == 5  # la tabla sigue intacta


def test_posts_miniatura_siempre_del_mismo_origen(client: TestClient, app: FastAPI) -> None:
    from app.models.content import MediaFile
    from app.models.enums import MediaType
    from app.models.publishing import Post

    factory = factory_of(app)
    target_id = make_target(factory, FB)
    with factory() as s:
        media = MediaFile(drive_file_id="abc/../123", name="x.jpg", media_type=MediaType.IMAGEN)
        s.add(media)
        s.flush()
        t = s.get(PostTarget, target_id)
        assert t is not None
        post = s.get(Post, t.post_id)
        assert post is not None
        post.media_id = media.id
        s.commit()
    (item,) = client.get("/api/posts").json()["items"]
    assert item["miniatura_url"] == "/api/drive/files/abc%2F..%2F123/thumbnail"


# ------------------------------------------------------------------ M-05 al arrancar
def test_M05_job_events_se_verifica_al_arrancar_y_si_falla_se_pausa(settings: Settings) -> None:
    store = InMemorySecretStore()
    tokens: list[str] = []
    app = create_app(settings, bootstrap_sink=tokens.append, secret_store=store)
    with TestClient(app, base_url=BASE):
        assert app.state.job_events_chain_ok is True
        engine = engine_of(app)
        factory = factory_of(app)
        target = make_target(factory, FB)
        key = make_idempotency_key(1, FB, "x")
        job, _ = engine.queue.enqueue(
            idempotency_key=key, run_at=datetime(2026, 3, 10, tzinfo=UTC), post_target_id=target
        )
        engine.queue.transition(job.id, S.OMITIDO, event_type="job.test", reason="prueba")
    # un atacante con acceso a la BD (sin k_audit) altera un evento saltándose el trigger
    con = sqlite3.connect(settings.db_path)
    con.execute("DROP TRIGGER trg_job_events_no_update")
    con.execute("UPDATE job_events SET event_type = 'job.falso' WHERE id = 1")
    con.commit()
    con.close()

    tokens2: list[str] = []
    app2 = create_app(settings, bootstrap_sink=tokens2.append, secret_store=store)
    with TestClient(app2, base_url=BASE) as c:
        assert app2.state.audit_chain_ok is True  # la de auditoría está bien
        assert app2.state.job_events_chain_ok is False
        assert app2.state.automation_paused is True
        c.get("/bootstrap", params={"t": tokens2[0]}, follow_redirects=False)
        data = c.get("/api/automation").json()
        assert data["activa"] is False and data["motor"] == "error"
        csrf = c.get("/api/csrf").json()["csrf_token"]
        response = c.post(
            "/api/automation/resume",
            json={"confirmacion": True},
            headers={"Origin": BASE, "X-CSRF-Token": csrf},
        )
        assert response.status_code == 409
