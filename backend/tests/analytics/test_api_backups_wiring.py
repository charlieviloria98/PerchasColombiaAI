"""Endpoints de respaldos (forma, sesión, CSRF) y enchufes (``install_analytics``, jobs)."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest
from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session, sessionmaker

from app.analytics.jobs import (
    METRICS_JOB_ID,
    NOTIFICATIONS_JOB_ID,
    REPORTS_JOB_ID,
    register_analytics_jobs,
    run_metrics_job,
    run_notifications_job,
    run_reports_job,
)
from app.analytics.runtime import AnalyticsRuntime
from app.core.clock import FixedClock
from app.models.ai_analytics import Notification
from app.models.config_models import Setting
from app.models.content import ContentCategory
from app.models.enums import Platform, PublishStatus
from app.reports.service import ReportService
from tests.analytics.helpers import NOW, WEEK48_MORNING, make_published

PASS = "frase de paso de las pruebas 2026"


def _backup(client: TestClient, headers: dict[str, str], **extra: object) -> dict[str, object]:
    response = client.post("/api/backups", json={"frase_de_paso": PASS, **extra}, headers=headers)
    assert response.status_code == 201, response.text
    body: dict[str, object] = response.json()
    return body


def test_respaldos_forma_del_contrato_y_ciclo_completo(
    client: TestClient, factory: sessionmaker[Session], csrf_headers: dict[str, str], app: FastAPI
) -> None:
    with factory() as session:
        session.add(ContentCategory(name="ORIGINAL", slug="original", priority=10))
        session.commit()
    created = _backup(client, csrf_headers)
    assert set(created) == {"id", "creado_en", "tamano_bytes", "valido"}
    assert created["valido"] is None and int(created["tamano_bytes"]) > 0  # type: ignore[arg-type]
    assert PASS not in str(created)  # la frase no vuelve en ninguna respuesta
    page = client.get("/api/backups").json()
    assert page["total"] == 1 and page["items"][0]["id"] == created["id"]

    quick = client.post(f"/api/backups/{created['id']}/validate", headers=csrf_headers).json()
    assert quick["valido"] is True and quick["verificacion"] == "huella"
    deep = client.post(
        f"/api/backups/{created['id']}/validate", json={"frase_de_paso": PASS}, headers=csrf_headers
    ).json()
    assert deep == {
        "id": created["id"],
        "valido": True,
        "verificacion": "completa",
        "problemas": [],
        "avisos": deep["avisos"],
    }
    assert client.get("/api/backups").json()["items"][0]["valido"] is True

    with factory() as session:
        session.execute(text("DELETE FROM content_categories"))
        session.commit()
    restored = client.post(
        f"/api/backups/{created['id']}/restore",
        json={"confirmacion": "RESTAURAR", "frase_de_paso": PASS},
        headers=csrf_headers,
    )
    assert restored.status_code == 200, restored.text
    body = restored.json()
    assert body["restaurado"] is True and body["automatizacion"] == "pausada"
    assert app.state.automation.pause.check().paused is True
    with factory() as session:
        assert session.scalar(select(ContentCategory.name)) == "ORIGINAL"
    assert client.get("/api/backups").json()["total"] >= 2  # el usado y el previo automático
    assert client.get("/api/health").status_code == 200  # la app sigue viva tras restaurar


def test_restaurar_sin_la_palabra_exacta_responde_428(
    client: TestClient, csrf_headers: dict[str, str]
) -> None:
    created = _backup(client, csrf_headers)
    for confirmation in ("", "restaurar", "SI", "RESTAURAR "):
        response = client.post(
            f"/api/backups/{created['id']}/restore",
            json={"confirmacion": confirmation, "frase_de_paso": PASS},
            headers=csrf_headers,
        )
        assert response.status_code == 428
        assert response.json()["error"]["code"] == "confirmacion_requerida"
    assert (
        client.post(
            f"/api/backups/{created['id']}/restore",
            json={"frase_de_paso": PASS},
            headers=csrf_headers,
        ).status_code
        == 422
    )


def test_restaurar_con_frase_incorrecta_o_respaldo_inexistente(
    client: TestClient, csrf_headers: dict[str, str]
) -> None:
    created = _backup(client, csrf_headers)
    wrong = client.post(
        f"/api/backups/{created['id']}/restore",
        json={"confirmacion": "RESTAURAR", "frase_de_paso": "frase incorrecta pero larga"},
        headers=csrf_headers,
    )
    assert wrong.status_code == 422 and wrong.json()["error"]["code"] == "respaldo_invalido"
    assert "frase de paso" in wrong.json()["error"]["message"]
    missing = client.post(
        "/api/backups/999/restore",
        json={"confirmacion": "RESTAURAR", "frase_de_paso": PASS},
        headers=csrf_headers,
    )
    assert missing.status_code == 404
    assert client.post("/api/backups/999/validate", headers=csrf_headers).status_code == 404


@pytest.mark.parametrize(
    "destino",
    ["C:\\Windows\\System32", "..\\..", "relativa", "\\\\servidor\\recurso", "C:\\"],
)
def test_destinos_peligrosos_por_api(
    client: TestClient, csrf_headers: dict[str, str], destino: str
) -> None:
    response = client.post(
        "/api/backups",
        json={"frase_de_paso": PASS, "destino": destino},
        headers=csrf_headers,
    )
    assert response.status_code == 422
    assert client.get("/api/backups").json()["total"] == 0


def test_frase_debil_y_campos_invalidos(client: TestClient, csrf_headers: dict[str, str]) -> None:
    for body in (
        {"frase_de_paso": "corta"},
        {"frase_de_paso": ""},
        {"frase_de_paso": PASS, "confirmar_red": "si"},
        {"frase_de_paso": PASS, "otro": 1},
    ):
        assert client.post("/api/backups", json=body, headers=csrf_headers).status_code == 422


def test_destino_elegido_por_api(
    client: TestClient, csrf_headers: dict[str, str], tmp_path: Path
) -> None:
    usb = tmp_path / "mi-usb"
    usb.mkdir()
    _backup(client, csrf_headers, destino=str(usb))
    files = list(usb.glob("perchas-respaldo-*.pcbk"))
    assert len(files) == 1 and files[0].stat().st_size > 0


# ------------------------------------------------------------------------ enchufes
def test_install_analytics_deja_el_runtime_y_los_routers(
    app: FastAPI, runtime: AnalyticsRuntime
) -> None:
    assert app.state.analytics is runtime
    paths = {getattr(r, "path", "") for r in app.router.routes}
    prefixes = {
        str(getattr(getattr(r, "original_router", None), "prefix", "")) for r in app.router.routes
    }
    assert {
        "/api/notifications",
        "/api/reports",
        "/api/competitors",
        "/api/backups",
        "/api/settings/notifications",
    } <= prefixes | paths
    assert runtime.confirmation_verifier is None  # F7-04 pendiente: se enchufa luego


def test_los_jobs_se_registran_en_un_scheduler(app: FastAPI) -> None:
    scheduler = BackgroundScheduler(timezone="America/Bogota")
    scheduler.start(paused=True)  # sin disparar nada: solo para inspeccionar el registro
    try:
        ids = register_analytics_jobs(scheduler, app)
        assert ids == [METRICS_JOB_ID, REPORTS_JOB_ID, NOTIFICATIONS_JOB_ID]
        assert {job.id for job in scheduler.get_jobs()} == set(ids)
        register_analytics_jobs(scheduler, app)  # idempotente (replace_existing)
        assert len(scheduler.get_jobs()) == 3
    finally:
        scheduler.shutdown(wait=False)


def test_las_funciones_de_job_ejecutan_y_nunca_lanzan(
    client: TestClient, app: FastAPI, factory: sessionmaker[Session], clock: FixedClock
) -> None:
    make_published(factory, published_at=NOW - timedelta(days=1))
    summary = run_metrics_job(app)
    assert summary is not None and summary.stored == 1
    make_published(factory, published_at=WEEK48_MORNING, metrics={"reach": 10, "interactions": 1})
    make_published(factory, status=PublishStatus.FALLIDO, published_at=NOW)
    assert run_reports_job(app) == 2  # semanal y mensual del último periodo terminado
    assert run_reports_job(app) == 0  # idempotente
    with factory() as session:
        assert ReportService(session, clock).list_reports().total == 2
        titles = [n.title for n in session.scalars(select(Notification))]
    assert any("informe semanal" in t.lower() for t in titles)
    assert isinstance(run_notifications_job(app), int)

    class Broken:
        is_simulated = True

        def fetch(self, post_ref: object) -> object:
            raise RuntimeError("falló")

    app.state.analytics.metrics_source = Broken()
    make_published(factory, platform=Platform.FACEBOOK, published_at=NOW - timedelta(hours=1))
    clock.advance(timedelta(days=1))
    result = run_metrics_job(app)
    assert result is not None and result.failed >= 1  # un fallo se cuenta, no se propaga

    # una excepción inesperada en el job se traga (se registra y el siguiente disparo reintenta)
    app.state.analytics = None
    assert run_metrics_job(app) is None


def test_el_runtime_arranca_y_detiene_sus_jobs(app: FastAPI, runtime: AnalyticsRuntime) -> None:
    runtime.start_jobs(app)
    try:
        assert runtime.scheduler is not None and runtime.scheduler.running
        ids = {job.id for job in runtime.scheduler.get_jobs()}
        assert {METRICS_JOB_ID, REPORTS_JOB_ID, NOTIFICATIONS_JOB_ID} <= ids
    finally:
        runtime.stop_jobs()
    assert runtime.scheduler is None


def test_los_ajustes_secretos_no_quedan_en_la_tabla_de_informes(
    client: TestClient, factory: sessionmaker[Session], csrf_headers: dict[str, str]
) -> None:
    client.post("/api/reports/generate", json={"tipo": "semanal"}, headers=csrf_headers)
    with factory() as session:
        keys = {s.key for s in session.scalars(select(Setting))}
    assert "report.semanal.2026-W48" in keys  # claves propias, fuera del registro del panel
    assert (
        client.put(
            "/api/settings/report.semanal.2026-W48", json={"valor": {}}, headers=csrf_headers
        ).status_code
        == 404
    )  # el panel no puede escribirlas por la ruta genérica
