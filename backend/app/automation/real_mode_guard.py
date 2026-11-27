"""Al pasar una red a modo real, las aprobaciones dadas en simulador dejan de valer (F-02).

Lo aprobado cuando la red era un simulador no estaba pensado para publicarse de verdad: cada
trabajo no final de esa red (pendiente, programado, reprogramado, fallido o procesando)
vuelve a ``PENDIENTE_APROBACION`` con el motivo :data:`REASON` y su aprobación borrada.
"""

from __future__ import annotations

import logging
from typing import Final

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.automation.approvals import ApprovalManager
from app.automation.config import ConfigReader
from app.automation.db import write_session
from app.automation.queue import JobQueue
from app.core.audit import AuditService
from app.core.clock import Clock
from app.models.enums import JobType, Platform
from app.models.enums import PublishStatus as S
from app.models.publishing import Job, PostTarget

logger = logging.getLogger(__name__)

REASON: Final[str] = "cambio a modo real: vuelva a aprobar"

#: Estados no finales (N-01): también ``FALLIDO`` (reintento manual) y ``PROCESANDO``.
_NON_FINAL: Final[tuple[S, ...]] = (
    S.PENDIENTE_APROBACION,
    S.PROGRAMADO,
    S.REPROGRAMADO,
    S.FALLIDO,
    S.PROCESANDO,
)
# Su aprobación se borra sin mover el estado: el worker (PROCESANDO) la vuelve a comprobar antes
# de publicar y el reintento manual (FALLIDO) la exige.
_CLEAR_IN_PLACE: Final[frozenset[S]] = frozenset({S.PENDIENTE_APROBACION, S.FALLIDO, S.PROCESANDO})


def invalidate_approvals(
    factory: sessionmaker[Session], clock: Clock, audit_key: bytes | None, platform: Platform
) -> int:
    """Devuelve a pendiente de aprobación los trabajos de ``platform``. Devuelve cuántos."""
    config = ConfigReader(factory, clock, lambda: audit_key)
    queue = JobQueue(factory, clock, lambda: audit_key, approval_required=config.approval_required)
    manager = ApprovalManager(
        factory=factory,
        clock=clock,
        queue=queue,
        config=config,
        audit_key_provider=lambda: audit_key,
    )
    with factory() as session:
        rows = list(
            session.execute(
                select(Job.id, Job.status)
                .join(PostTarget, PostTarget.id == Job.post_target_id)
                .where(
                    Job.job_type == JobType.PUBLICAR,
                    PostTarget.platform == platform,
                    Job.status.in_(_NON_FINAL),
                )
            )
        )
    moved = 0
    for job_id, status in rows:
        if status in _CLEAR_IN_PLACE:
            with write_session(factory) as session:
                job = session.get(Job, job_id, populate_existing=True)
                if job is None or job.status not in _CLEAR_IN_PLACE:
                    continue
                job.payload = {
                    **(job.payload or {}),
                    "aprobacion": None,
                    "motivo_pendiente": REASON,
                }
                AuditService(session, clock, audit_key).record(
                    actor="propietario-local",
                    action="approval.invalidated",
                    entity_type="job",
                    entity_id=job.id,
                    payload={"motivo": REASON},
                )
            moved += 1
            continue
        done = manager.require_reapproval(
            job_id, REASON, changed=("modo_real",), force=True, notify=True
        )
        moved += 1 if done is not None else 0
    return moved
