"""Migración 0009: sube y baja sin tocar nada existente; restricciones de las tablas nuevas."""

from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from sqlalchemy import Engine, inspect, text
from sqlalchemy.exc import IntegrityError

from app.storage.db import create_db_engine
from app.storage.migrate import make_alembic_config

NEW = {"fuentes_autorizadas", "fuentes_publicaciones", "fuentes_lecturas"}
NOW = "2027-01-01 00:00:00"


@pytest.fixture
def engine(tmp_path: Path) -> Engine:
    created = create_db_engine(tmp_path / "m.db")
    command.upgrade(make_alembic_config(created), "0008")
    return created


def _tables(engine: Engine) -> set[str]:
    return set(inspect(engine).get_table_names())


def _insert_source(engine: Engine, estado: str = "ACTIVA", ident: str = "ana") -> None:
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO fuentes_autorizadas (red, identificador, permiso_otorgado_por, "
                "permiso_confirmado_en, declaracion_version, categoria, redes_destino, "
                "importar_desde, estado, errores_seguidos, created_at, updated_at) "
                "VALUES ('INSTAGRAM', :i, 'Ana', :n, 'v1', 'bordados', '[]', :n, :e, 0, :n, :n)"
            ),
            {"i": ident, "n": NOW, "e": estado},
        )


def test_sube_y_baja_sin_tocar_las_tablas_existentes(engine: Engine) -> None:
    before = _tables(engine)
    assert not NEW & before
    command.upgrade(make_alembic_config(engine), "0009")
    assert _tables(engine) >= NEW
    command.downgrade(make_alembic_config(engine), "0008")
    assert _tables(engine) == before


def test_indice_unico_parcial_de_fuente_activa(engine: Engine) -> None:
    command.upgrade(make_alembic_config(engine), "0009")
    _insert_source(engine)
    with pytest.raises(IntegrityError):
        _insert_source(engine)
    _insert_source(engine, estado="ELIMINADA")  # una eliminada no bloquea
    _insert_source(engine, estado="PAUSADA", ident="otra")


def test_publicacion_de_origen_es_unica_por_red(engine: Engine) -> None:
    command.upgrade(make_alembic_config(engine), "0009")
    _insert_source(engine)
    insert = text(
        "INSERT INTO fuentes_publicaciones (fuente_id, red, id_origen, tipo, num_elementos, "
        "estado, intentos, created_at, updated_at) "
        "VALUES (1, 'INSTAGRAM', 'C1', 'IMAGEN', 1, 'DETECTADA', 0, :n, :n)"
    )
    with engine.begin() as conn:
        conn.execute(insert, {"n": NOW})
    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(insert, {"n": NOW})
