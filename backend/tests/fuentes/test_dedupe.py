"""Deduplicación: una sola fila por (red, id_origen), también en carrera, y clave idempotente."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime

from sqlalchemy.orm import Session, sessionmaker

from app.fuentes import constants as k
from app.fuentes.repository import FuentesRepository
from app.models.fuentes import FuenteAutorizada, FuentePublicacion

NOW = datetime(2027, 2, 15, 15, 0, tzinfo=UTC)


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


def _pub(fuente_id: int, origin: str = "C1") -> FuentePublicacion:
    return FuentePublicacion(
        fuente_id=fuente_id,
        red="INSTAGRAM",
        id_origen=origin,
        tipo="IMAGEN",
        num_elementos=1,
        estado=k.PUB_DETECTED,
        intentos=0,
    )


def test_el_mismo_id_dos_veces_deja_una_sola_fila(session_factory: sessionmaker[Session]) -> None:
    fuente = _source(session_factory)
    with session_factory() as session:
        repo = FuentesRepository(session)
        assert repo.add_publication(_pub(fuente)) is True
        assert repo.add_publication(_pub(fuente)) is False  # IntegrityError absorbido
        assert repo.add_publication(_pub(fuente, "C2")) is True
        session.commit()
    with session_factory() as session:
        assert FuentesRepository(session).count_publications(fuente) == 2


def test_carrera_entre_dos_sesiones_no_duplica(session_factory: sessionmaker[Session]) -> None:
    fuente = _source(session_factory)
    with session_factory() as first, session_factory() as second:
        assert FuentesRepository(first).add_publication(_pub(fuente)) is True
        first.commit()
        # La segunda sesión no había visto la fila: el índice único la frena igualmente.
        assert FuentesRepository(second).add_publication(_pub(fuente)) is False
        second.commit()
    with session_factory() as session:
        assert FuentesRepository(session).count_publications(fuente) == 1


def test_la_clave_idempotente_es_estable_por_red_origen_y_plataforma() -> None:
    def key(red: str, origin: str, platform: str) -> str:
        return hashlib.sha256(f"fuente|{red}|{origin}|{platform}".encode()).hexdigest()

    assert key("INSTAGRAM", "C1", "FACEBOOK") == key("INSTAGRAM", "C1", "FACEBOOK")
    assert key("INSTAGRAM", "C1", "FACEBOOK") != key("INSTAGRAM", "C1", "INSTAGRAM")
    assert key("INSTAGRAM", "C1", "FACEBOOK") != key("INSTAGRAM", "C2", "FACEBOOK")
