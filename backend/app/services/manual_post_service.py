"""Publicación manual: valida, adapta por red y encola (``POST /api/posts/manual``).

Controles, en este orden:

1. ``programada_para`` con zona horaria y en el futuro.
2. El archivo existe en el inventario y está activo.
3. ``CopyValidator`` OBLIGATORIO sobre el texto, red por red (sin cifras ni promesas inventadas).
4. Límites diarios: contenidos originales por día local y publicaciones por red en 24 h móviles
   (el worker los vuelve a comprobar al publicar).
5. Adaptación por red (``MediaAdapter``): la que no se pueda queda OMITIDA con motivo.
6. Encolado con clave idempotente (misma franja + red + archivo = un solo job).

En modo simulador la publicación queda marcada como simulada.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from datetime import UTC, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.models import AuthorizedFacts
from app.ai.validators import CopyValidator
from app.automation.config import EffectiveLimits
from app.automation.queue import JobSnapshot
from app.automation.slots import SlotCalendar
from app.core.audit import AuditService
from app.core.clock import Clock
from app.core.config import TIMEZONE
from app.core.errors import ConflictError, NotFoundError, ValidationAppError
from app.core.real_mode import RealModeFn
from app.models.enums import MediaStatus, Platform
from app.models.publishing import Job, PostTarget
from app.planning.adaptation import PLATFORM_LABELS, AdaptOutcome, adapt_for_platforms
from app.planning.context import day_bounds_utc
from app.planning.ports import (
    FactsProvider,
    JobEnqueuer,
    MediaAdapterPort,
    MediaSourcePort,
    NullMediaSource,
    no_facts,
)
from app.repositories.planning_repository import PlanningRepository
from app.repositories.posts_repository import PostRow
from app.schemas.automation import PostItem
from app.schemas.manual_posts import ManualPostCreate, ManualPostResponse
from app.services.posts_service import PostsService

logger = logging.getLogger(__name__)

WINDOW = timedelta(hours=24)
MAX_AHEAD = timedelta(days=366)
ACTOR = "panel"


def manual_key(slot_key: str, platform: Platform, drive_file_id: str) -> str:
    """Clave idempotente de una publicación manual: franja + red + archivo."""
    return hashlib.sha256(
        f"manual|{slot_key}|{platform.value}|{drive_file_id}".encode()
    ).hexdigest()


def parse_schedule(value: str, now: datetime) -> datetime:
    try:
        moment = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValidationAppError("La fecha de programación no es válida.") from exc
    if moment.tzinfo is None:
        raise ValidationAppError("La fecha de programación debe incluir la zona horaria.")
    moment = moment.astimezone(UTC)
    if moment <= now:
        raise ValidationAppError("La fecha de programación debe ser futura.")
    if moment - now > MAX_AHEAD:
        raise ValidationAppError("La fecha de programación no puede superar un año.")
    return moment


def _max_in_window(times: list[datetime]) -> int:
    ordered = sorted(times)
    best = 0
    for i, start in enumerate(ordered):
        count = sum(1 for t in ordered[i:] if t < start + WINDOW)
        best = max(best, count)
    return best


class _ManualPosts(PostsService):
    def to_item(self, row: PostRow) -> PostItem:
        return self._item(row)


class ManualPostService:
    def __init__(
        self,
        session: Session,
        clock: Clock,
        *,
        validator: CopyValidator,
        adapter: MediaAdapterPort,
        enqueuer: JobEnqueuer,
        limits: Callable[[], EffectiveLimits],
        real_mode: RealModeFn = lambda _platform: False,
        media_source: MediaSourcePort | None = None,
        facts_provider: FactsProvider = no_facts,
        audit_key: bytes | None = None,
        session_ref: str | None = None,
    ) -> None:
        self._session = session
        self._clock = clock
        self._validator = validator
        self._adapter = adapter
        self._enqueuer = enqueuer
        self._limits = limits
        self._real_mode = real_mode
        self._source: MediaSourcePort = media_source or NullMediaSource()
        self._facts: AuthorizedFacts = facts_provider()
        self._audit = AuditService(session, clock, audit_key)
        self._session_ref = session_ref
        self._repo = PlanningRepository(session)
        self._tz = ZoneInfo(TIMEZONE)

    def create(self, body: ManualPostCreate) -> ManualPostResponse:
        now = self._clock.now()
        when = parse_schedule(body.programada_para, now)
        platforms = tuple(Platform(name.upper()) for name in body.redes)
        media = self._repo.media_by_drive_id(body.drive_file_id)
        if media is None or media.status is not MediaStatus.ACTIVO:
            raise NotFoundError(
                "El archivo no está en el inventario de Drive (o ya no está activo)."
            )

        self._validate_text(body.texto, platforms, now)
        self._check_limits(when, platforms)
        slot_key = SlotCalendar.slot_key(when)
        keys = {p: manual_key(slot_key, p, body.drive_file_id) for p in platforms}
        existing = self._session.scalars(
            select(Job.id).where(Job.idempotency_key.in_(list(keys.values())))
        ).first()
        if existing is not None:
            raise ConflictError("Ya hay una publicación manual igual (mismo archivo, red y hora).")

        outcomes = adapt_for_platforms(
            source=self._source,
            adapter=self._adapter,
            drive_file_id=media.drive_file_id,
            media_type=media.media_type,
            platforms=platforms,
            original_name=media.name,
        )
        viable = [p for p in platforms if outcomes[p].ok]
        if not viable:
            reasons = " ".join(o.reason or "" for o in outcomes.values())
            raise ValidationAppError(
                f"Ninguna de las redes elegidas puede recibir este archivo. {reasons}".strip()
            )

        simulated = not all(self._real_mode(p) for p in platforms)
        post = self._repo.add_post(
            media_id=media.id,
            campaign_id=None,
            promotion_id=None,
            category_id=media.category_id,
            caption=body.texto,
            hashtags=(),
            extra=self._extra(body, outcomes, when, simulated),
        )
        targets = {
            p: self._repo.add_target(
                post_id=post.id,
                platform=p,
                scheduled_for=when,
                simulated=not self._real_mode(p),
                omitted_reason=None if outcomes[p].ok else outcomes[p].reason,
            )
            for p in platforms
        }
        media.last_used_at = when
        media.use_count += 1
        self._audit.record(
            actor=ACTOR,
            action="manual_post.create",
            entity_type="post",
            entity_id=str(post.id),
            payload={
                "sesion": self._session_ref,
                "archivo": body.drive_file_id,
                "redes": [p.value for p in viable],
                "omitidas": {p.value: outcomes[p].reason for p in platforms if not outcomes[p].ok},
                "programada_para": when.isoformat(),
                "simulado": simulated,
            },
        )
        self._session.commit()

        for p in viable:
            job, _ = self._enqueuer.enqueue(
                idempotency_key=keys[p],
                run_at=when,
                post_target_id=targets[p].id,
                payload={"manual": {"franja": slot_key, "red": p.value}},
            )
            self._tag(job)
        self._session.expire_all()
        rows = [
            PostRow(self._refresh(targets[p].id), post, None, body.drive_file_id) for p in platforms
        ]
        viewer = _ManualPosts(self._session, real_mode=self._real_mode)
        return ManualPostResponse(items=[viewer.to_item(r) for r in rows], simulado=simulated)

    # ------------------------------------------------------------------ validaciones
    def _validate_text(self, text: str, platforms: tuple[Platform, ...], now: datetime) -> None:
        problems: list[str] = []
        for platform in platforms:
            report = self._validator.validate(
                platform, text, "", [], self._facts, now=now, require_cta=False
            )
            if not report.ok:
                problems.append(f"{PLATFORM_LABELS[platform]}: {'; '.join(report.reasons)}")
        if problems:
            raise ValidationAppError(
                "El texto no pasó la revisión de contenido. " + " | ".join(problems)
            )

    def _check_limits(self, when: datetime, platforms: tuple[Platform, ...]) -> None:
        limits = self._limits()
        local_day = when.astimezone(self._tz).date()
        start, end = day_bounds_utc(datetime.combine(local_day, time(0, 0), tzinfo=self._tz))
        originals = self._repo.originals_between(start, end)
        if len(originals) >= limits.max_contenidos_dia:
            raise ConflictError(
                f"Ese día ya tiene {len(originals)} contenidos programados "
                f"(el límite es {limits.max_contenidos_dia})."
            )
        for platform in platforms:
            times = self._repo.platform_times(platform, when - WINDOW, when + WINDOW)
            if _max_in_window([*times, when]) > limits.max_por_red_dia:
                raise ConflictError(
                    f"{PLATFORM_LABELS[platform]} ya tiene {limits.max_por_red_dia} publicaciones "
                    "en 24 horas alrededor de esa hora."
                )

    # ------------------------------------------------------------------ auxiliares
    def _extra(
        self,
        body: ManualPostCreate,
        outcomes: dict[Platform, AdaptOutcome],
        when: datetime,
        simulated: bool,
    ) -> dict[str, Any]:
        return {
            "origen": "manual",
            "titulo": body.texto.splitlines()[0][:80],
            "simulado": simulated,
            "programada_para": when.isoformat(),
            "redes": {
                p.value: (
                    {"estado": "programada", "perfil": o.profile_key, "adaptacion": o.meta}
                    if o.ok
                    else {"estado": "omitida", "motivo": o.reason, "codigo": o.reason_code}
                )
                for p, o in outcomes.items()
            },
        }

    def _refresh(self, target_id: int) -> PostTarget:
        target = self._session.get(PostTarget, target_id, populate_existing=True)
        assert target is not None  # noqa: S101 (recién creado)
        return target

    @staticmethod
    def _tag(job: JobSnapshot) -> None:
        logger.info("Publicación manual encolada", extra={"job": job.id})
