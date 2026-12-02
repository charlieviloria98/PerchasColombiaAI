"""Acceso a datos del módulo «Fuentes autorizadas» y su configuración (``fuentes.config``)."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any, Final

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.clock import to_local
from app.fuentes import constants as k
from app.models.config_models import Setting
from app.models.enums import PublishStatus
from app.models.fuentes import FuenteAutorizada, FuenteLectura, FuentePublicacion
from app.models.publishing import Job, Post, PostTarget

_HOUR: Final[re.Pattern[str]] = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
MICRO: Final[int] = 1_000_000


class FuentesConfig(BaseModel):
    """Configuración del módulo. Un valor ausente o inválido vuelve a los valores seguros."""

    model_config = ConfigDict(extra="forbid")

    presupuesto_mensual_usd: float = Field(default=2.0, ge=0, le=1000)
    costo_por_lectura_usd: float = Field(default=0.002, ge=0, le=10)
    hora_lectura: str = Field(default="06:30", pattern=_HOUR.pattern)
    max_piezas_por_dia: int = Field(default=2, ge=0, le=8)
    max_items_por_fuente: int = Field(default=3, ge=0, le=10)
    anticipacion_min_horas: int = Field(default=12, ge=1, le=72)
    horizonte_max_dias: int = Field(default=5, ge=1, le=6)
    pausa_presupuesto_mes: str | None = None

    @property
    def costo_micro(self) -> int:
        return round(self.costo_por_lectura_usd * MICRO)

    @property
    def limite_micro(self) -> int:
        return round(self.presupuesto_mensual_usd * MICRO)


def load_config(session: Session) -> FuentesConfig:
    row = session.get(Setting, k.KEY_CONFIG)
    if row is None or row.value is None:
        return FuentesConfig()
    try:
        return FuentesConfig.model_validate(row.value)
    except ValidationError:
        return FuentesConfig()


def save_config(session: Session, config: FuentesConfig, now: datetime) -> None:
    value = config.model_dump()
    row = session.get(Setting, k.KEY_CONFIG)
    if row is None:
        session.add(
            Setting(
                key=k.KEY_CONFIG,
                value=value,
                description="Configuración de Fuentes autorizadas",
                updated_at=now,
            )
        )
    else:
        row.value = value
        row.updated_at = now
    session.flush()


def month_of(moment: datetime) -> str:
    """``AAAA-MM`` en hora de Bogotá."""
    return to_local(moment).strftime("%Y-%m")


class FuentesRepository:
    def __init__(self, session: Session) -> None:
        self._s = session

    # ------------------------------------------------------------------ fuentes
    def get(self, fuente_id: int) -> FuenteAutorizada | None:
        return self._s.get(FuenteAutorizada, fuente_id)

    def list_visible(self) -> list[FuenteAutorizada]:
        return list(
            self._s.scalars(
                select(FuenteAutorizada)
                .where(FuenteAutorizada.estado != k.SOURCE_DELETED)
                .order_by(FuenteAutorizada.id)
            )
        )

    def active_sources(self) -> list[FuenteAutorizada]:
        """Activas, la más antigua primero."""
        return list(
            self._s.scalars(
                select(FuenteAutorizada)
                .where(FuenteAutorizada.estado == k.SOURCE_ACTIVE)
                .order_by(FuenteAutorizada.created_at, FuenteAutorizada.id)
            )
        )

    def count_visible(self) -> int:
        return int(
            self._s.scalar(
                select(func.count())
                .select_from(FuenteAutorizada)
                .where(FuenteAutorizada.estado != k.SOURCE_DELETED)
            )
            or 0
        )

    def exists_active(self, red: str, identificador: str) -> bool:
        return (
            self._s.scalar(
                select(FuenteAutorizada.id).where(
                    FuenteAutorizada.red == red,
                    FuenteAutorizada.identificador == identificador,
                    FuenteAutorizada.estado != k.SOURCE_DELETED,
                )
            )
            is not None
        )

    # ------------------------------------------------------------------ publicaciones
    def publication_by_origin(self, red: str, id_origen: str) -> FuentePublicacion | None:
        return self._s.scalars(
            select(FuentePublicacion).where(
                FuentePublicacion.red == red, FuentePublicacion.id_origen == id_origen
            )
        ).first()

    def add_publication(self, pub: FuentePublicacion) -> bool:
        """Inserta; ``False`` si ya existía (carrera o repetición): no se duplica nunca."""
        try:
            with self._s.begin_nested():
                self._s.add(pub)
                self._s.flush()
        except IntegrityError:
            return False
        return True

    def sha_exists(self, sha256: str, *, excluding: int) -> bool:
        return (
            self._s.scalar(
                select(FuentePublicacion.id).where(
                    FuentePublicacion.sha256_original == sha256,
                    FuentePublicacion.id != excluding,
                    FuentePublicacion.estado != k.PUB_DISCARDED,
                )
            )
            is not None
        )

    def publications_of(
        self, fuente_id: int, *, offset: int = 0, limit: int = 20
    ) -> list[FuentePublicacion]:
        return list(
            self._s.scalars(
                select(FuentePublicacion)
                .where(FuentePublicacion.fuente_id == fuente_id)
                .order_by(FuentePublicacion.id.desc())
                .offset(offset)
                .limit(limit)
            )
        )

    def count_publications(self, fuente_id: int) -> int:
        return int(
            self._s.scalar(
                select(func.count())
                .select_from(FuentePublicacion)
                .where(FuentePublicacion.fuente_id == fuente_id)
            )
            or 0
        )

    def resumable(self, now: datetime) -> list[FuentePublicacion]:
        """Piezas que pueden seguir sin volver a leer la fuente (ya descargadas)."""
        resumable_states = [k.PUB_DOWNLOADED, k.PUB_IN_DRIVE, k.PUB_TEXT_READY]
        rows = list(
            self._s.scalars(
                select(FuentePublicacion)
                .join(FuenteAutorizada, FuenteAutorizada.id == FuentePublicacion.fuente_id)
                .where(FuenteAutorizada.estado == k.SOURCE_ACTIVE)
                .order_by(FuentePublicacion.id)
            )
        )
        out: list[FuentePublicacion] = []
        for pub in rows:
            since = (pub.meta or {}).get("desde")
            if pub.estado in resumable_states or (
                pub.estado == k.PUB_ERROR
                and since in resumable_states
                and pub.intentos < k.MAX_PIECE_ATTEMPTS
            ):
                out.append(pub)
        return out

    def expire_detected(self, now: datetime) -> int:
        """Las ``DETECTADA`` con más de 7 días pasan a ``DESCARTADA`` (caducada)."""
        limit = now - timedelta(days=k.DETECTED_EXPIRY_DAYS)
        rows = self._s.scalars(
            select(FuentePublicacion).where(
                FuentePublicacion.estado == k.PUB_DETECTED, FuentePublicacion.created_at < limit
            )
        ).all()
        for pub in rows:
            pub.estado = k.PUB_DISCARDED
            pub.codigo_motivo = "caducada"
            pub.motivo = "La publicación caducó sin procesarse."
            pub.texto_origen = None
        return len(rows)

    def purge_old_texts(self, now: datetime) -> int:
        limit = now - timedelta(days=k.SOURCE_TEXT_KEEP_DAYS)
        rows = self._s.scalars(
            select(FuentePublicacion).where(
                FuentePublicacion.texto_origen.is_not(None), FuentePublicacion.created_at < limit
            )
        ).all()
        for pub in rows:
            pub.texto_origen = None
        return len(rows)

    # ------------------------------------------------------------------ contadores del panel
    def counters(self, fuente_id: int) -> dict[str, int]:
        pubs = self._s.execute(
            select(FuentePublicacion.estado, func.count())
            .where(FuentePublicacion.fuente_id == fuente_id)
            .group_by(FuentePublicacion.estado)
        ).all()
        by_state = {str(s): int(n) for s, n in pubs}
        post_ids = select(FuentePublicacion.post_id).where(
            FuentePublicacion.fuente_id == fuente_id, FuentePublicacion.post_id.is_not(None)
        )
        published = int(
            self._s.scalar(
                select(func.count())
                .select_from(PostTarget)
                .where(
                    PostTarget.post_id.in_(post_ids), PostTarget.status == PublishStatus.PUBLICADO
                )
            )
            or 0
        )
        pending = int(
            self._s.scalar(
                select(func.count())
                .select_from(Job)
                .join(PostTarget, PostTarget.id == Job.post_target_id)
                .where(
                    PostTarget.post_id.in_(post_ids),
                    Job.status == PublishStatus.PENDIENTE_APROBACION,
                )
            )
            or 0
        )
        downloaded = sum(
            by_state.get(s, 0)
            for s in (k.PUB_DOWNLOADED, k.PUB_IN_DRIVE, k.PUB_TEXT_READY, k.PUB_QUEUED)
        )
        return {
            "descargadas": downloaded,
            "pendientes_aprobacion": pending,
            "publicadas": published,
            "descartadas": by_state.get(k.PUB_DISCARDED, 0),
        }

    def pending_approval_jobs(self, fuente_id: int) -> list[str]:
        post_ids = select(FuentePublicacion.post_id).where(
            FuentePublicacion.fuente_id == fuente_id, FuentePublicacion.post_id.is_not(None)
        )
        return list(
            self._s.scalars(
                select(Job.id)
                .join(PostTarget, PostTarget.id == Job.post_target_id)
                .where(
                    PostTarget.post_id.in_(post_ids),
                    Job.status == PublishStatus.PENDIENTE_APROBACION,
                )
            )
        )

    def job_status_for_post(self, post_id: int) -> str | None:
        status = self._s.scalar(
            select(Job.status)
            .join(PostTarget, PostTarget.id == Job.post_target_id)
            .where(PostTarget.post_id == post_id)
            .order_by(Job.created_at)
            .limit(1)
        )
        return None if status is None else str(getattr(status, "value", status))

    # ------------------------------------------------------------------ lecturas (presupuesto)
    def spent_micro(self, month: str) -> int:
        return int(
            self._s.scalar(
                select(func.coalesce(func.sum(FuenteLectura.costo_micro_usd), 0)).where(
                    FuenteLectura.mes_local == month
                )
            )
            or 0
        )

    def manual_reads_since(self, since: datetime) -> int:
        return int(
            self._s.scalar(
                select(func.count())
                .select_from(FuenteLectura)
                .where(FuenteLectura.origen == k.READ_MANUAL, FuenteLectura.iniciada_en >= since)
            )
            or 0
        )

    def posts_from_sources_between(
        self, start: datetime, end: datetime
    ) -> list[tuple[int, dict[str, Any]]]:
        """(post_id, extra) de piezas de fuentes con algún destino programado en el rango."""
        rows = self._s.execute(
            select(Post.id, Post.extra)
            .join(PostTarget, PostTarget.post_id == Post.id)
            .where(PostTarget.scheduled_for >= start, PostTarget.scheduled_for < end)
            .group_by(Post.id, Post.extra)
        ).all()
        return [
            (int(pid), extra)
            for pid, extra in rows
            if isinstance(extra, dict) and extra.get("origen") == k.EXTRA_ORIGIN
        ]
