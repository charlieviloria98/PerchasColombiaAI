"""Mantenimiento con el token de Google caducado: sin ERROR con traza y con aviso en el panel."""

from __future__ import annotations

import logging

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.integrations.google.constants import KEY_CONNECTION, SECRET_REFRESH_TOKEN
from app.models.ai_analytics import Notification
from app.models.config_models import Setting
from app.repositories.google_state_repository import GoogleStateRepository
from app.services.assisted_package_service import KEY_PKG_PREFIX
from app.services.google_reauth_notice import (
    GOOGLE_REAUTH_NOTICE_ENTITY,
    GOOGLE_REAUTH_NOTICE_MESSAGE,
)

BASE = "http://127.0.0.1:8765"


def _caducar_google(app: FastAPI) -> None:
    app.state.wiring.google.secrets.set(SECRET_REFRESH_TOKEN, "r")
    with app.state.session_factory() as s:
        GoogleStateRepository(s).put(
            KEY_CONNECTION,
            {"estado": "requiere_reconexion", "scopes": [], "requiere_reconexion": True},
        )
        s.add(Setting(key=f"{KEY_PKG_PREFIX}x", value={"job_id": "job-1"}))
        s.commit()


def _avisos(app: FastAPI) -> list[Notification]:
    with app.state.session_factory() as s:
        stmt = select(Notification).where(Notification.entity_type == GOOGLE_REAUTH_NOTICE_ENTITY)
        return list(s.scalars(stmt))


def test_reauth_el_mantenimiento_omite_el_paso_y_avisa_una_vez(
    app: FastAPI, caplog: pytest.LogCaptureFixture
) -> None:
    with TestClient(app, base_url=BASE):
        _caducar_google(app)
        with caplog.at_level(logging.WARNING):
            app.state.wiring.run_maintenance()
            app.state.wiring.run_maintenance()  # el scheduler lo repite cada 30 min
        assert not [r for r in caplog.records if r.levelno >= logging.ERROR], caplog.text
        assert "se omiten los paquetes asistidos obsoletos" in caplog.text
        (aviso,) = _avisos(app)
        assert aviso.message == GOOGLE_REAUTH_NOTICE_MESSAGE


def test_conectado_no_crea_aviso_de_reconexion(app: FastAPI) -> None:
    with TestClient(app, base_url=BASE):
        app.state.wiring.run_maintenance()
        assert _avisos(app) == []
