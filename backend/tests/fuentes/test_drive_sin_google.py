"""Sin Google conectado, la pieza espera sin gastar intentos y sigue al reconectar."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import select

from app.fuentes import constants as k
from app.fuentes.runner import RunSummary
from app.fuentes.runtime import FuentesRuntime
from app.integrations.composio import constants as c
from app.integrations.google.errors import (
    GoogleNotConnectedError,
    GoogleReauthRequiredError,
    GoogleScopeMissingError,
)
from app.models.fuentes import FuentePublicacion
from tests.fuentes.conftest import START
from tests.fuentes.fakes import FakeCdn, FakeScrape, ig_item, make_jpeg

YESTERDAY = int((START - timedelta(days=1)).timestamp())


def _publish(composio: FakeScrape, cdn: FakeCdn) -> None:
    composio.responses[c.SC_IG_POSTS] = {"items": [ig_item("G1", ts=YESTERDAY)]}
    cdn.files["/v/G1.jpg"] = (200, make_jpeg(40))


def _only_pub(ready: FuentesRuntime) -> FuentePublicacion:
    with ready.app.state.session_factory() as session:
        pub: FuentePublicacion = session.scalars(select(FuentePublicacion)).one()
        session.expunge(pub)
        return pub


@pytest.mark.parametrize(
    "error",
    [
        GoogleReauthRequiredError(),
        GoogleNotConnectedError(),
        GoogleScopeMissingError(),
    ],
)
def test_sin_google_la_pieza_espera_sin_gastar_intentos(
    ready: FuentesRuntime,
    register: Callable[..., Any],
    composio: FakeScrape,
    cdn: FakeCdn,
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
) -> None:
    assert register().status_code == 201
    _publish(composio, cdn)
    drive_store = ready.runner._pipeline._drive
    real_store = drive_store.store

    def disconnected(**_kwargs: Any) -> Any:
        raise error

    monkeypatch.setattr(drive_store, "store", disconnected)
    ready.runner.run_daily()
    pub = _only_pub(ready)
    assert pub.estado == k.PUB_DOWNLOADED
    assert pub.intentos == 0 and pub.codigo_motivo is None

    # Varias reanudaciones sin Google tampoco agotan la pieza.
    for _ in range(k.MAX_PIECE_ATTEMPTS + 1):
        ready.runner._resume([], RunSummary())
    assert _only_pub(ready).intentos == 0

    # El dueño vuelve a conectar: la pieza sigue hasta la cola de aprobación.
    monkeypatch.setattr(drive_store, "store", real_store)
    ready.runner._resume([], RunSummary())
    assert _only_pub(ready).estado == k.PUB_QUEUED


def test_otro_fallo_de_drive_si_gasta_un_intento(
    ready: FuentesRuntime,
    register: Callable[..., Any],
    composio: FakeScrape,
    cdn: FakeCdn,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert register().status_code == 201
    _publish(composio, cdn)
    drive_store = ready.runner._pipeline._drive

    def broken(**_kwargs: Any) -> Any:
        raise RuntimeError("cuota de Drive agotada")

    monkeypatch.setattr(drive_store, "store", broken)
    ready.runner.run_daily()
    pub = _only_pub(ready)
    # La lectura procesa la pieza y luego la reanuda: cada paso fallido gasta un intento.
    assert pub.estado == k.PUB_ERROR and pub.codigo_motivo == "drive" and pub.intentos >= 1
