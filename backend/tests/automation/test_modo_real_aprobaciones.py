"""F-02: al activar el modo real de una red, lo aprobado en simulador pide aprobación de nuevo."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy.orm import Session, sessionmaker

from app.automation.engine import AutomationEngine
from app.automation.real_mode_guard import REASON, invalidate_approvals
from app.core.clock import FixedClock
from app.models.enums import Platform
from app.models.enums import PublishStatus as S
from tests.automation.conftest import FB, IG, START, enqueue, set_setting

LATER = START + timedelta(hours=3)


def test_activar_una_red_invalida_las_aprobaciones_solo_de_esa_red(
    engine: AutomationEngine, session_factory: sessionmaker[Session], clock: FixedClock
) -> None:
    set_setting(session_factory, "aprobacion_por_publicacion", True)
    fb1, _ = enqueue(engine, session_factory, FB, run_at=LATER)
    fb2, _ = enqueue(engine, session_factory, FB, run_at=LATER)
    ig, _ = enqueue(engine, session_factory, IG, run_at=LATER)
    engine.approvals.approve(fb1.id, session_ref=None)
    engine.approvals.approve(ig.id, session_ref=None)
    assert engine.queue.get(fb1.id).status is S.PROGRAMADO
    assert engine.queue.get(fb2.id).status is S.PENDIENTE_APROBACION

    moved = invalidate_approvals(session_factory, clock, None, Platform.FACEBOOK)

    assert moved == 2
    for job in (fb1, fb2):
        snap = engine.queue.get(job.id)
        assert snap.status is S.PENDIENTE_APROBACION
        with session_factory() as s:
            from app.models.publishing import Job

            row = s.get(Job, job.id)
            assert row is not None and row.payload["motivo_pendiente"] == REASON
            assert row.payload.get("aprobacion") is None
    assert engine.queue.get(ig.id).status is S.PROGRAMADO  # otra red: no se toca
    assert invalidate_approvals(session_factory, clock, None, Platform.TIKTOK) == 0
