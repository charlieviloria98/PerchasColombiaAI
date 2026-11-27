"""Ingesta de métricas: lectura periódica por API y registro manual (TikTok y WhatsApp)."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.analytics.domain import (
    API_PLATFORMS,
    MANUAL_PLATFORMS,
    MAX_METRIC_VALUE,
    METRIC_KEYS,
    METRIC_LABELS,
    MetricsUnavailableError,
    PostRef,
)
from app.analytics.ports import MetricsSource
from app.core.audit import AuditService
from app.core.clock import Clock
from app.core.errors import NotFoundError, ValidationAppError
from app.models.ai_analytics import Metric
from app.models.enums import PublishStatus
from app.models.publishing import PostTarget

logger = logging.getLogger(__name__)

DEFAULT_MIN_INTERVAL = timedelta(hours=6)
DEFAULT_LOOKBACK = timedelta(days=30)
MAX_PER_RUN = 200


@dataclass(frozen=True)
class IngestSummary:
    attempted: int = 0
    stored: int = 0
    unavailable: int = 0
    failed: int = 0
    skipped_recent: int = 0


class MetricsIngestService:
    """Lee las métricas de las publicaciones recientes y las guarda con su fecha de captura."""

    def __init__(
        self,
        factory: sessionmaker[Session],
        clock: Clock,
        source: MetricsSource,
        *,
        min_interval: timedelta = DEFAULT_MIN_INTERVAL,
        lookback: timedelta = DEFAULT_LOOKBACK,
    ) -> None:
        self._factory = factory
        self._clock = clock
        self._source = source
        self._min_interval = min_interval
        self._lookback = lookback

    def run(self) -> IngestSummary:
        now = self._clock.now()
        with self._factory() as session:
            targets = list(
                session.scalars(
                    select(PostTarget)
                    .where(
                        PostTarget.status == PublishStatus.PUBLICADO,
                        PostTarget.platform.in_(API_PLATFORMS),
                        PostTarget.external_id.is_not(None),
                        PostTarget.published_at.is_not(None),
                        PostTarget.published_at >= now - self._lookback,
                    )
                    .order_by(PostTarget.published_at.desc())
                    .limit(MAX_PER_RUN)
                )
            )
            last_capture = {
                row[0]: row[1]
                for row in session.execute(
                    select(Metric.post_target_id, func.max(Metric.captured_at)).group_by(
                        Metric.post_target_id
                    )
                )
            }
            attempted = stored = unavailable = failed = skipped = 0
            for target in targets:
                captured = last_capture.get(target.id)
                if captured is not None and now - captured < self._min_interval:
                    skipped += 1
                    continue
                if target.external_id is None or target.published_at is None:
                    continue
                attempted += 1
                ref = PostRef(target.id, target.platform, target.external_id, target.published_at)
                try:
                    reading = self._source.fetch(ref)
                except MetricsUnavailableError:
                    unavailable += 1
                    continue
                except Exception as exc:  # una publicación con error no detiene a las demás
                    failed += 1
                    logger.warning(
                        "No se pudieron leer las métricas de un destino",
                        extra={"destino": target.id, "tipo_error": type(exc).__name__},
                    )
                    continue
                self._store(session, target, reading.values, now)
                stored += 1
            session.commit()
        return IngestSummary(attempted, stored, unavailable, failed, skipped)

    @staticmethod
    def _store(
        session: Session,
        target: PostTarget,
        values: Mapping[str, float | None],
        captured_at: datetime,
    ) -> None:
        for name in METRIC_KEYS:
            if name not in values:
                continue
            raw = values[name]
            ok = (
                raw is not None
                and not isinstance(raw, bool)
                and 0 <= raw <= MAX_METRIC_VALUE
                and raw == raw  # descarta NaN
            )
            exists = session.scalar(
                select(Metric.id).where(
                    Metric.post_target_id == target.id,
                    Metric.name == name,
                    Metric.captured_at == captured_at,
                )
            )
            if exists is not None:
                continue
            session.add(
                Metric(
                    post_target_id=target.id,
                    platform=target.platform,
                    name=name,
                    value=float(raw) if ok and raw is not None else None,
                    available=bool(ok),
                    captured_at=captured_at,
                    created_at=captured_at,
                    updated_at=captured_at,
                )
            )


def record_manual_metrics(
    session: Session,
    clock: Clock,
    post_target_id: int,
    values: Mapping[str, int],
    *,
    audit_key: bytes | None = None,
    session_ref: str | None = None,
) -> int:
    """Registro manual del dueño (TikTok y WhatsApp asistidos). Devuelve cuántas métricas guardó."""
    target = session.get(PostTarget, post_target_id)
    if target is None:
        raise NotFoundError("No se encontró la publicación.")
    if target.platform not in MANUAL_PLATFORMS:
        raise ValidationAppError(
            "Las métricas de esta red se leen automáticamente; solo TikTok y WhatsApp se "
            "registran a mano."
        )
    if target.status is not PublishStatus.PUBLICADO:
        raise ValidationAppError("Solo se registran métricas de publicaciones ya publicadas.")
    clean: dict[str, int] = {}
    for name, value in values.items():
        if name not in METRIC_KEYS:
            raise ValidationAppError(f"Métrica desconocida: {name}.")
        if (
            isinstance(value, bool)
            or not isinstance(value, int)
            or not 0 <= value <= MAX_METRIC_VALUE
        ):
            raise ValidationAppError(
                f"El valor de {METRIC_LABELS[name]} debe ser un entero entre 0 y "
                f"{MAX_METRIC_VALUE:,}.".replace(",", ".")
            )
        clean[name] = value
    if not clean:
        raise ValidationAppError("Indique al menos una métrica.")
    now = clock.now()
    for name, value in clean.items():
        previous = session.scalar(
            select(Metric).where(
                Metric.post_target_id == target.id,
                Metric.name == name,
                Metric.captured_at == now,
            )
        )
        if previous is not None:  # mismo instante: se corrige el valor en vez de duplicar
            previous.value = float(value)
            previous.available = True
            continue
        session.add(
            Metric(
                post_target_id=target.id,
                platform=target.platform,
                name=name,
                value=float(value),
                available=True,
                captured_at=now,
                created_at=now,
                updated_at=now,
            )
        )
    AuditService(session, clock, audit_key).record(
        actor="panel",
        action="analytics.manual_metrics",
        entity_type="post_targets",
        entity_id=str(target.id),
        payload={"sesion": session_ref, "metricas": sorted(clean)},
    )
    session.commit()
    return len(clean)
