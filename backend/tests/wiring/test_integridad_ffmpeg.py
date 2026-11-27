"""P-02: un fallo de integridad de FFmpeg genera una notificación CRÍTICA en el panel."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.media.toolpin import report_integrity_failure
from app.models.ai_analytics import Notification
from app.models.enums import NotificationLevel
from app.wiring.install import FFMPEG_CHANGED_TITLE


def test_un_fallo_de_integridad_crea_una_notificacion_critica(
    app: FastAPI, client: TestClient
) -> None:
    report_integrity_failure("ffmpeg", Path("C:/x/ffmpeg.exe"), "la huella SHA-256 no coincide")
    report_integrity_failure("ffmpeg", Path("C:/x/ffmpeg.exe"), "la huella SHA-256 no coincide")
    with app.state.session_factory() as s:
        rows = list(s.scalars(select(Notification).where(Notification.entity_type == "ffmpeg")))
    assert len(rows) == 1  # no se repite mientras siga sin leer
    assert rows[0].level is NotificationLevel.CRITICA
    assert rows[0].title == FFMPEG_CHANGED_TITLE
    assert "install.ps1" in rows[0].title
    listed = client.get("/api/notifications").json()
    assert any(FFMPEG_CHANGED_TITLE in str(item) for item in listed["items"])
