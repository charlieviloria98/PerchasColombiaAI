"""Cableado: el módulo se instala y el job diario se registra (con start_jobs=False, ninguno)."""

from __future__ import annotations

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.fuentes import constants as k
from app.fuentes.runtime import FuentesRuntime, register_fuentes_jobs
from app.wiring.install import Wiring


def test_el_modulo_queda_instalado_y_la_ruta_responde(
    app: FastAPI, client: TestClient, fuentes: FuentesRuntime
) -> None:
    assert app.state.fuentes_runtime is fuentes
    assert client.get("/api/fuentes").status_code == 200


def test_sin_sesion_la_api_exige_autenticacion(anon_client: TestClient) -> None:
    assert anon_client.get("/api/fuentes").status_code in (401, 403)


def test_con_start_jobs_false_no_se_programa_ningun_job(app: FastAPI, client: TestClient) -> None:
    wiring: Wiring = app.state.wiring
    wiring.start_jobs()
    assert wiring.scheduler is None


def test_el_job_diario_se_registra_con_su_configuracion(
    app: FastAPI, client: TestClient, fuentes: FuentesRuntime
) -> None:
    scheduler = BackgroundScheduler(timezone="America/Bogota")
    register_fuentes_jobs(scheduler, fuentes)
    job = scheduler.get_job(k.JOB_DAILY_ID)
    assert job is not None and job.max_instances == 1 and job.coalesce is True
    assert "hour='6'" in str(job.trigger) and "minute='30'" in str(job.trigger)
    # Sin fuentes activas no hay lectura de arranque.
    assert scheduler.get_job(f"{k.JOB_DAILY_ID}-arranque") is None
