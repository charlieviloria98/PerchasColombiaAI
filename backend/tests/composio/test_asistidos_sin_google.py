"""Mantenimiento de paquetes asistidos sin Google utilizable: se omite con un WARNING, sin traza."""

from __future__ import annotations

import logging

import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.integrations.google.constants import KEY_CONNECTION, SCOPE_DRIVE_FILE, SECRET_REFRESH_TOKEN
from app.integrations.google.errors import GoogleReauthRequiredError
from app.integrations.google.runtime import GoogleRuntime
from app.models.config_models import Setting
from app.repositories.google_state_repository import GoogleStateRepository
from app.services.assisted_package_service import KEY_PKG_PREFIX, AssistedPackageService
from tests.composio.test_asistidos import drive, grt  # noqa: F401  (fixtures)

LOGGER = "app.services.assisted_package_service"


def _with_package(factory: sessionmaker[Session]) -> None:
    """Un paquete «listo» registrado: obliga a pasar por Google al revisar obsoletos."""
    with factory() as s:
        s.add(
            Setting(
                key=f"{KEY_PKG_PREFIX}prueba",
                value={"job_id": "job-1", "status": "LISTO_PARA_PUBLICAR_A_MANO", "huella": "h"},
            )
        )
        s.commit()


def _mark_reauth(runtime: GoogleRuntime) -> None:
    with runtime.session_factory() as s:
        GoogleStateRepository(s).update(KEY_CONNECTION, requiere_reconexion=True)
        s.commit()


def _service(runtime: GoogleRuntime) -> AssistedPackageService:
    return AssistedPackageService(runtime, is_approved=lambda _k: True)


def test_reauth_retire_all_stale_original_sigue_lanzando(
    grt: GoogleRuntime,  # noqa: F811
    session_factory: sessionmaker[Session],
) -> None:
    _with_package(session_factory)
    _mark_reauth(grt)
    with pytest.raises(GoogleReauthRequiredError):
        _service(grt).retire_all_stale()  # el comportamiento existente no cambia


def test_reauth_se_omite_con_warning_de_una_linea_sin_traza(
    grt: GoogleRuntime,  # noqa: F811
    session_factory: sessionmaker[Session],
    caplog: pytest.LogCaptureFixture,
) -> None:
    _with_package(session_factory)
    _mark_reauth(grt)
    with caplog.at_level(logging.DEBUG, logger=LOGGER):
        assert _service(grt).retire_all_stale_if_connected() == 0
    records = [r for r in caplog.records if r.name == LOGGER]
    assert len(records) == 1
    assert records[0].levelno == logging.WARNING
    assert records[0].exc_info is None
    assert "google_reconexion_requerida" in records[0].getMessage()


def test_sin_conectar_o_sin_permiso_tambien_se_omite(
    grt: GoogleRuntime,  # noqa: F811
    session_factory: sessionmaker[Session],
    caplog: pytest.LogCaptureFixture,
) -> None:
    _with_package(session_factory)
    grt.secrets.delete(SECRET_REFRESH_TOKEN)
    with caplog.at_level(logging.WARNING, logger=LOGGER):
        assert _service(grt).retire_all_stale_if_connected() == 0
    assert "google_sin_conectar" in caplog.text
    grt.secrets.set(SECRET_REFRESH_TOKEN, "r")
    with session_factory() as s:
        GoogleStateRepository(s).update(KEY_CONNECTION, scopes=[])
        s.commit()
    assert SCOPE_DRIVE_FILE not in grt.auth.granted_scopes()
    assert _service(grt).retire_all_stale_if_connected() == 0


def test_conectado_se_comporta_igual_que_retire_all_stale(
    grt: GoogleRuntime,  # noqa: F811
    session_factory: sessionmaker[Session],
) -> None:
    _with_package(session_factory)  # el trabajo no existe: el registro no es «listo» vigente
    assert _service(grt).retire_all_stale_if_connected() == _service(grt).retire_all_stale()
