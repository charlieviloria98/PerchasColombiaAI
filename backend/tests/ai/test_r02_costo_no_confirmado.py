"""R-02 (reauditoría 2026-11-26): una petición que pudo cobrarse sin respuesta NO se liquida en 0.

Transporte httpx2 SIMULADO (sin red) con SQLite de archivo y el ``CostGuard`` real.
"""

from __future__ import annotations

import contextlib
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx2
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import claude_provider as provider_module
from app.ai.claude_provider import COPY_MAX_TOKENS, ClaudeProvider
from app.ai.costs import _LEDGER, UNCONFIRMED_MODEL, CostGuard
from app.ai.prompts import build_copy_prompt
from app.ai.service import CopyService
from app.ai.validators import CopyValidator
from app.core.clock import FixedClock
from app.models.ai_analytics import AIGeneration, AIUsageDaily
from app.models.enums import Platform
from app.schemas.settings import IaConfig
from app.storage.db import create_db_engine, create_session_factory
from app.storage.migrate import upgrade_to_head
from tests.ai.helpers import NOW, Recorder, api_message, context, copy_json, error, ok
from tests.ai.test_claude_provider import make_provider

IG = Platform.INSTAGRAM
CTX = context(platforms=(IG,))


class Cancelled(BaseException):
    """Simula una cancelación (no es ``Exception``: el SDK no la envuelve)."""


@pytest.fixture(autouse=True)
def _sin_espera(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(provider_module, "_RETRY_BACKOFF_SECONDS", 0.0)


@pytest.fixture
def session(tmp_path: Path) -> Iterator[Session]:
    engine = create_db_engine(tmp_path / "r02.db")
    upgrade_to_head(engine)
    with create_session_factory(engine)() as s:
        yield s
    engine.dispose()


def _guard(session: Session) -> CostGuard:
    return CostGuard(
        session, FixedClock(NOW), lambda: IaConfig(tope_mensual_usd=50.0), daily_fraction=1.0
    )


def _estimate(provider: ClaudeProvider) -> int:
    return provider._estimate_micro(build_copy_prompt(CTX), IaConfig().modelo, COPY_MAX_TOKENS)


def _run_service(session: Session, steps: list[Any]) -> tuple[ClaudeProvider, Recorder, CostGuard]:
    rec = Recorder(steps)
    provider = make_provider(rec)
    guard = _guard(session)
    clock = FixedClock(NOW)
    service = CopyService(
        provider, CopyValidator(clock), guard, session, clock, max_regenerations=0
    )
    # Los errores no regenerables se propagan; aquí solo importa lo registrado.
    with contextlib.suppress(Exception):
        service.generate(CTX)
    return provider, rec, guard


def _raise(exc_factory: Callable[[httpx2.Request], BaseException]) -> Any:
    def step(request: httpx2.Request) -> httpx2.Response:
        raise exc_factory(request)

    return step


def _ledger_empty(session: Session) -> bool:
    return _LEDGER.get(id(session.get_bind()), 0) == 0


def test_F5_07_timeout_tras_envio_cuenta_el_estimado(session: Session) -> None:
    provider, rec, guard = _run_service(
        session, [_raise(lambda r: httpx2.ReadTimeout("corte tras enviar", request=r))]
    )
    assert len(rec.requests) == 1  # tras un timeout de lectura no se reintenta en la ronda
    assert guard.day_spent_micro() == _estimate(provider) > 0
    assert _ledger_empty(session)
    row = session.scalars(select(AIGeneration).where(AIGeneration.purpose == "copy")).one()
    assert row.commercial_data is not None
    trace = row.commercial_data["trazabilidad"]
    assert trace["costo_no_confirmado_micro_usd"] == _estimate(provider)


def test_F5_07_5xx_cuenta_el_maximo_de_cada_peticion(session: Session) -> None:
    provider, rec, guard = _run_service(session, [error(500, "api_error", "boom")])
    assert len(rec.requests) == 3
    assert guard.day_spent_micro() == 3 * _estimate(provider)
    assert _ledger_empty(session)


def test_F5_07_5xx_y_luego_exito_suma_el_maximo_y_el_real(session: Session) -> None:
    provider, rec, guard = _run_service(
        session, [error(529, "overloaded_error", "x"), ok(api_message(copy_json()))]
    )
    real = 1000 * 4 + 500 * 20  # usage por defecto de ``api_message`` con Opus 5.5
    assert len(rec.requests) == 2
    assert guard.day_spent_micro() == _estimate(provider) + real
    assert _ledger_empty(session)


@pytest.mark.parametrize(
    "step",
    [
        _raise(lambda r: httpx2.ConnectError("sin red", request=r)),
        _raise(lambda r: httpx2.ConnectTimeout("sin red", request=r)),
        error(400, "invalid_request_error", "mal"),
        error(401, "authentication_error", "clave"),
        error(429, "rate_limit_error", "lento"),
    ],
    ids=["connect_error", "connect_timeout", "400", "401", "429"],
)
def test_F5_07_errores_antes_de_procesar_se_liquidan_en_cero(session: Session, step: Any) -> None:
    _, rec, guard = _run_service(session, [step])
    assert rec.requests
    assert guard.day_spent_micro() == 0
    assert _ledger_empty(session)


def test_F5_07_cancelacion_en_vuelo_se_anota_como_no_confirmado(session: Session) -> None:
    rec = Recorder([_raise(lambda r: Cancelled())])
    provider = make_provider(rec)
    guard = _guard(session)
    with pytest.raises(Cancelled), guard.budget_scope():
        provider.generate_copy(CTX)
    rows = list(session.scalars(select(AIUsageDaily)))
    assert [(r.model, r.cost_micro_usd) for r in rows] == [(UNCONFIRMED_MODEL, _estimate(provider))]
    assert guard.month_spent_micro() == _estimate(provider)
    assert _ledger_empty(session)


def test_F5_07_si_no_se_puede_anotar_la_reserva_queda_retenida(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    rec = Recorder([_raise(lambda r: Cancelled())])
    provider = make_provider(rec)
    guard = _guard(session)

    def fail(*_a: object, **_k: object) -> None:
        raise RuntimeError("database is locked")

    monkeypatch.setattr(CostGuard, "_accumulate", fail)
    with pytest.raises(Cancelled), guard.budget_scope():
        provider.generate_copy(CTX)
    assert guard._reserved_micro() == _estimate(provider)  # fallo seguro: sigue en el tope
    guard.release_held()
    assert _ledger_empty(session)
