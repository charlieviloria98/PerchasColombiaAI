"""Escrituras atómicas y serializadas del motor sobre SQLite.

``write_session`` toma el candado de escritura del proceso y abre la transacción con
``BEGIN IMMEDIATE``: quien lee el último hash de la cadena de eventos lo hace con el candado de
escritura de SQLite ya tomado, así que dos hilos no pueden bifurcar la cadena.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy.orm import Session, sessionmaker

WRITE_LOCK = threading.RLock()


@contextmanager
def write_session(factory: sessionmaker[Session]) -> Iterator[Session]:
    """Sesión de escritura: candado del proceso + ``BEGIN IMMEDIATE`` + commit al salir."""
    with WRITE_LOCK:
        session = factory()
        try:
            session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            yield session
            session.commit()
        except BaseException:
            session.rollback()
            raise
        finally:
            session.close()


@contextmanager
def read_session(factory: sessionmaker[Session]) -> Iterator[Session]:
    """Sesión de solo lectura (se cierra sin commit)."""
    session = factory()
    try:
        yield session
    finally:
        session.rollback()
        session.close()
