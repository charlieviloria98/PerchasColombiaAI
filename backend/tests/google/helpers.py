"""Utilidades de las pruebas de Google: contenido de ejemplo y conexión simulada."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.integrations.google.constants import (
    KEY_CONNECTION,
    KEY_DRIVE_ROOT,
    SCOPE_CALENDAR_APP,
    SCOPE_DRIVE_FILE,
    SCOPE_DRIVE_READONLY,
    SECRET_CLIENT_ID,
    SECRET_CLIENT_SECRET,
    SECRET_REFRESH_TOKEN,
)
from app.integrations.google.runtime import GoogleRuntime
from app.models.ai_analytics import Notification
from app.models.audit import AuditEvent
from app.repositories.google_state_repository import GoogleStateRepository

NOW = datetime(2026, 11, 26, 15, 0, tzinfo=UTC)
CLIENT_ID = "123456789012-abcdefghij1234567890.apps.googleusercontent.com"
CLIENT_SECRET = "FAKE-secreto-del-cliente-0001"
REFRESH = "RT-secreto-0001"
ROOT = "RAIZ0001"
F_BORD = "FBORD0001"
F_EST = "FEST00001"
F_SUB = "FSUB00001"

# JPEG/PNG/WEBP mínimos por firma (el contenido real no se decodifica en estas pruebas).
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 60
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 60
WEBP = b"RIFF\x00\x00\x00\x00WEBP" + b"\x00" * 40
HTML_AS_IMAGE = b"<html><script>alert(1)</script></html>"


def connect(
    runtime: GoogleRuntime,
    *,
    calendar: bool = False,
    drive_file: bool = True,
    root: bool = False,
) -> None:
    """Deja la integración «conectada» sin pasar por OAuth (credenciales + refresh token)."""
    runtime.secrets.set(SECRET_CLIENT_ID, CLIENT_ID)
    runtime.secrets.set(SECRET_CLIENT_SECRET, CLIENT_SECRET)
    runtime.secrets.set(SECRET_REFRESH_TOKEN, REFRESH)
    scopes = [SCOPE_DRIVE_READONLY]
    if drive_file:
        scopes.append(SCOPE_DRIVE_FILE)
    if calendar:
        scopes.append(SCOPE_CALENDAR_APP)
    with runtime.session_factory() as session:
        repo = GoogleStateRepository(session)
        repo.put(
            KEY_CONNECTION,
            {"estado": "conectada", "scopes": scopes, "requiere_reconexion": False},
        )
        if root:
            repo.put(KEY_DRIVE_ROOT, {"id": ROOT, "nombre": "Perchas", "elegida_en": "x"})
        session.commit()


def notifications(session: Session) -> list[Notification]:
    return list(session.scalars(select(Notification).order_by(Notification.id)))


def audit_actions(session: Session) -> list[str]:
    return [e.action for e in session.scalars(select(AuditEvent).order_by(AuditEvent.id))]


def audit_payloads(session: Session, action: str) -> list[dict[str, Any]]:
    return [
        dict(e.payload or {})
        for e in session.scalars(select(AuditEvent).where(AuditEvent.action == action))
    ]
