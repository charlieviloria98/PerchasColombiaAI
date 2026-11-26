"""Carrera al leer el último hash de job_events (misma clase que M-02 de la auditoría)."""

from __future__ import annotations

import threading

from sqlalchemy.orm import Session, sessionmaker

from app.automation.engine import AutomationEngine
from app.automation.events import append_job_event, verify_job_events_chain
from app.core.clock import FixedClock
from app.models.publishing import JobEvent
from tests.automation.conftest import enqueue

HILOS = 8
POR_HILO = 15


def test_append_job_event_concurrente_mantiene_la_cadena(
    engine: AutomationEngine, session_factory: sessionmaker[Session], clock: FixedClock
) -> None:
    job, _ = enqueue(engine, session_factory)
    barrera = threading.Barrier(HILOS)
    errores: list[BaseException] = []

    def trabajo(n: int) -> None:
        try:
            barrera.wait(timeout=10)
            for i in range(POR_HILO):
                with session_factory() as s:
                    append_job_event(
                        s,
                        job_id=job.id,
                        event_type=f"prueba_{n}_{i}",
                        clock=clock,
                        hmac_key=None,
                    )
                    s.commit()
        except BaseException as exc:
            errores.append(exc)

    hilos = [threading.Thread(target=trabajo, args=(n,)) for n in range(HILOS)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join(timeout=60)

    assert not errores, errores[:3]
    with session_factory() as s:
        total = s.query(JobEvent).filter(JobEvent.event_type.like("prueba_%")).count()
        assert total == HILOS * POR_HILO
        assert verify_job_events_chain(s).ok
