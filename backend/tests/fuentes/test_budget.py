"""Presupuesto: reserva previa, mes en hora de Bogotá, aviso único al 80 %, pausa y manuales."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.core.clock import FixedClock
from app.fuentes import constants as k
from app.fuentes.budget import ReadBudget
from app.fuentes.repository import FuentesConfig, FuentesRepository, load_config, save_config
from app.models.fuentes import FuenteAutorizada

NOW = datetime(2027, 2, 15, 15, 0, tzinfo=UTC)
TOOL = "SCRAPECREATORS_LIST_INSTAGRAM_USER_POSTS"


def _config(factory: sessionmaker[Session], **values: object) -> None:
    with factory() as session:
        save_config(session, FuentesConfig(**values), NOW)  # type: ignore[arg-type]
        session.commit()


def _source(factory: sessionmaker[Session]) -> int:
    with factory() as session:
        row = FuenteAutorizada(
            red="INSTAGRAM",
            identificador="ana",
            permiso_otorgado_por="Ana",
            permiso_confirmado_en=NOW,
            declaracion_version="v1",
            categoria="bordados",
            redes_destino=["INSTAGRAM"],
            importar_desde=NOW,
            estado="ACTIVA",
            errores_seguidos=0,
        )
        session.add(row)
        session.commit()
        return row.id


def test_reserva_antes_de_llamar_y_cierre(session_factory: sessionmaker[Session]) -> None:
    budget = ReadBudget(session_factory, FixedClock(NOW))
    fuente = _source(session_factory)
    reservation = budget.reserve(fuente, TOOL, k.READ_PROGRAMMED)
    assert reservation.ok and reservation.reading_id is not None
    assert budget.status().gastado_usd == pytest.approx(0.002)  # ya cuenta antes de cerrar
    budget.close(reservation.reading_id, "OK", items=3, log_id="log_1")
    assert budget.status().gastado_usd == pytest.approx(0.002)
    reservation = budget.reserve(fuente, TOOL, k.READ_PROGRAMMED)
    assert reservation.reading_id is not None
    budget.close(reservation.reading_id, "SIN_CONEXION", refund=True)
    assert budget.status().gastado_usd == pytest.approx(0.002)


def test_exceder_el_limite_pausa_el_mes(session_factory: sessionmaker[Session]) -> None:
    _config(session_factory, presupuesto_mensual_usd=0.004, costo_por_lectura_usd=0.002)
    budget = ReadBudget(session_factory, FixedClock(NOW))
    assert budget.reserve(None, TOOL, k.READ_MANUAL).ok
    assert budget.reserve(None, TOOL, k.READ_MANUAL).ok
    third = budget.reserve(None, TOOL, k.READ_MANUAL)
    assert not third.ok and third.newly_paused
    assert budget.status().pausado
    assert not budget.reserve(None, TOOL, k.READ_MANUAL).ok
    with session_factory() as session:
        assert FuentesRepository(session).spent_micro("2027-02") == 4000


def test_cambio_de_mes_en_hora_de_bogota(session_factory: sessionmaker[Session]) -> None:
    # 2027-03-01 03:00 UTC es todavía 2027-02-28 22:00 en Bogotá.
    clock = FixedClock(datetime(2027, 3, 1, 3, 0, tzinfo=UTC))
    budget = ReadBudget(session_factory, clock)
    assert budget.reserve(None, TOOL, k.READ_MANUAL).ok
    assert budget.status().mes == "2027-02"
    clock.set(datetime(2027, 3, 1, 6, 0, tzinfo=UTC))
    assert budget.status().mes == "2027-03" and budget.status().gastado_usd == 0


def test_aviso_al_80_por_ciento_una_sola_vez(session_factory: sessionmaker[Session]) -> None:
    _config(session_factory, presupuesto_mensual_usd=0.01, costo_por_lectura_usd=0.002)
    budget = ReadBudget(session_factory, FixedClock(NOW))
    warns = [budget.reserve(None, TOOL, k.READ_MANUAL).warn_80 for _ in range(5)]
    assert warns == [False, False, False, True, False]


def test_lecturas_manuales_del_dia(session_factory: sessionmaker[Session]) -> None:
    budget = ReadBudget(session_factory, FixedClock(NOW))
    budget.reserve(None, TOOL, k.READ_MANUAL)
    budget.reserve(None, TOOL, k.READ_PROGRAMMED)
    with session_factory() as session:
        repo = FuentesRepository(session)
        assert repo.manual_reads_since(NOW - timedelta(hours=1)) == 1
        assert repo.manual_reads_since(NOW + timedelta(hours=1)) == 0


def test_configuracion_invalida_vuelve_a_los_valores_seguros(
    session_factory: sessionmaker[Session],
) -> None:
    from app.models.config_models import Setting

    with session_factory() as session:
        session.add(Setting(key=k.KEY_CONFIG, value={"presupuesto_mensual_usd": "mucho"}))
        session.commit()
        config = load_config(session)
    assert config.presupuesto_mensual_usd == 2.0 and config.max_piezas_por_dia == 2
    assert config.hora_lectura == "06:30" and config.horizonte_max_dias == 5
