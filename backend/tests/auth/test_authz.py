"""Reglas de autorización por rol y por cliente activo (``app.core.authz``)."""

from __future__ import annotations

import pytest

from app.core.authz import admin_only, authorize, needs_client
from app.core.session import EMERGENCY_IDENTITY, Identity

CLIENTE = Identity(user_id=7, correo="c@x.co", nombre=None, rol="cliente", cliente_id=1)


@pytest.mark.parametrize(
    ("path", "method", "esperado"),
    [
        ("/api/backups", "GET", True),
        ("/api/backups/3/restore", "POST", True),
        ("/api/backupsx", "GET", False),
        ("/api/admin/clientes", "GET", True),
        ("/api/real-mode", "GET", False),
        ("/api/real-mode/facebook/deactivate", "POST", True),
        ("/api/oauth/google/status", "GET", False),
        ("/api/oauth/google/start", "GET", True),
        ("/api/settings/ai", "PUT", True),
        ("/api/settings/horarios", "PUT", False),
        ("/api/approvals/5/approve", "POST", False),
        ("/api/approvals/desactivar", "POST", True),
        ("/api/approvals/activar", "POST", True),
        ("/api/oauth/google/complete", "GET", True),
        ("/api/fuentes", "GET", False),
        ("/api/fuentes", "POST", True),
        ("/api/fuentes/3/leer-ahora", "POST", True),
    ],
)
def test_admin_only(path: str, method: str, esperado: bool) -> None:
    assert admin_only(path, method) is esperado


def test_rutas_sin_cliente() -> None:
    assert needs_client("/api/settings")
    for path in ("/api/auth/me", "/api/admin/clientes", "/api/health", "/api/csrf", "/", "/login"):
        assert not needs_client(path), path


def test_authorize() -> None:
    assert authorize(EMERGENCY_IDENTITY, 1, "/api/backups", "GET") is None
    denial = authorize(CLIENTE, 1, "/api/backups", "GET")
    assert denial is not None and denial.code == "solo_administrador"
    assert authorize(CLIENTE, 1, "/api/approvals", "GET") is None
    otro = authorize(EMERGENCY_IDENTITY, 2, "/api/approvals", "GET")
    assert otro is not None and otro.code == "cliente_en_preparacion"
    ninguno = authorize(EMERGENCY_IDENTITY, None, "/api/approvals", "GET")
    assert ninguno is not None and ninguno.status == 409
