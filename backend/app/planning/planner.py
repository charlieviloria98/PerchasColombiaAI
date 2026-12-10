"""``DeterministicContentPlanner``: implementa el puerto ``ContentPlanner`` del motor (Fase 2).

Por franja elige UN contenido original (no se multiplica por redes), lo prepara para cada red
compatible y lo encola con una clave idempotente. Todo es reproducible: las reglas viven en
``planning/stages.py`` y la decisión (con su explicación) queda en ``audit_events``, en
``job_events`` y en ``posts.extra``.

Flujo por franja:

1. Idempotencia: si la franja ya tiene su contenido, se devuelve el mismo (nunca se duplica).
2. Límite diario: no se planifica por encima de ``max_contenidos_dia`` (el worker lo vuelve a
   comprobar al publicar).
3. Reglas R0..R8 -> un archivo.
4. Por red: ``MediaAdapter`` (si no es adaptable la red queda OMITIDA con motivo) ->
   ``CopyService.generate`` (si se descarta, OMITIDA con motivo).
5. Si NINGUNA red puede recibir el archivo, y solo entonces, se sustituye por el siguiente
   candidato dejando constancia justificada (hasta ``max_sustituciones`` veces).
6. Se crean ``post`` y ``post_targets``, se encola un job por red viable y se registra la decisión.
"""

from __future__ import annotations

import dataclasses
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session, sessionmaker

from app.ai.errors import AIError
from app.ai.models import (
    CampaignInfo,
    ContentCategoryKey,
    CopyContext,
    PlatformCopy,
    ProductInfo,
    PromotionFact,
)
from app.automation.constants import HARD_MAX_CONTENTS_PER_DAY
from app.automation.db import read_session, write_session
from app.automation.events import append_job_event
from app.automation.planner import PlannedItem
from app.automation.queue import make_idempotency_key
from app.automation.slots import SlotCalendar
from app.core.audit import AuditService
from app.core.clock import Clock
from app.core.config import TIMEZONE
from app.core.real_mode import RealModeFn
from app.models.campaigns import Promotion
from app.models.content import MediaFile
from app.models.enums import Platform
from app.models.publishing import Post, PostTarget
from app.planning.adaptation import PLATFORM_LABELS, AdaptOutcome, adapt_for_platforms
from app.planning.config import load_planner_config
from app.planning.context import build_slot_input, day_bounds_utc
from app.planning.domain import CampaignCandidate, Decision, SlotInput
from app.planning.empty_slot_notice import EmptySlotHook, EmptySlotKind
from app.planning.ports import (
    CopyFactory,
    FactsProvider,
    JobEnqueuer,
    MediaAdapterPort,
    MediaSourcePort,
    NullMediaSource,
    no_facts,
)
from app.planning.selector import ContentSelector
from app.planning.style_key import style_key_for
from app.repositories.planning_repository import PlanningRepository
from app.services.commercial_calendar_service import CommercialCalendarService

logger = logging.getLogger(__name__)

ACTOR_PLANNER = "planificador"

#: Del más restrictivo al menos: el texto común del post sale del primero que se aprobó, de modo
#: que cumple los límites de todas las redes aprobadas.
_RESTRICTIVE_FIRST: tuple[Platform, ...] = (
    Platform.WHATSAPP,
    Platform.FACEBOOK,
    Platform.TIKTOK,
    Platform.INSTAGRAM,
)


@dataclass(frozen=True)
class NetworkResult:
    """Qué pasó con una red: programada (con su variante de texto) u omitida (con motivo)."""

    platform: Platform
    adaptation: AdaptOutcome
    variant: PlatformCopy | None = None
    reason: str | None = None

    @property
    def ok(self) -> bool:
        return self.reason is None and self.variant is not None

    def to_json(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "estado": "programada" if self.ok else "omitida",
            "perfil": self.adaptation.profile_key,
        }
        if self.adaptation.meta:
            data["adaptacion"] = self.adaptation.meta
        if not self.ok:
            data["motivo"] = self.reason
            data["codigo"] = self.adaptation.reason_code
        return data


def _category_key(slug: str | None) -> ContentCategoryKey | None:
    if slug is None:
        return None
    try:
        return ContentCategoryKey(slug.replace("-", "_"))
    except ValueError:
        return None


class DeterministicContentPlanner:
    def __init__(
        self,
        *,
        factory: sessionmaker[Session],
        clock: Clock,
        adapter: MediaAdapterPort,
        copy_factory: CopyFactory,
        media_source: MediaSourcePort | None = None,
        facts_provider: FactsProvider = no_facts,
        enqueuer: JobEnqueuer | None = None,
        selector: ContentSelector | None = None,
        max_per_day: Callable[[], int] = lambda: HARD_MAX_CONTENTS_PER_DAY,
        real_mode: RealModeFn = lambda _platform: False,
        audit_key_provider: Callable[[], bytes | None] = lambda: None,
        timezone: str = TIMEZONE,
        on_empty_slot: EmptySlotHook | None = None,
    ) -> None:
        self._factory = factory
        self._clock = clock
        self._adapter = adapter
        self._copy_factory = copy_factory
        self._source: MediaSourcePort = media_source or NullMediaSource()
        self._facts = facts_provider
        self._enqueuer = enqueuer
        self._selector = selector or ContentSelector()
        self._max_per_day = max_per_day
        self._real_mode = real_mode
        self._audit_key = audit_key_provider
        self._tz = ZoneInfo(timezone)
        self._on_empty_slot = on_empty_slot

    # ================================================================== puerto del motor
    def plan_for_slot(self, slot: datetime) -> Sequence[PlannedItem]:
        slot = slot.astimezone(ZoneInfo("UTC"))
        self._ensure_calendar()
        with read_session(self._factory) as session:
            config = load_planner_config(session)
            repo = PlanningRepository(session)
            existing = repo.existing_slot_post(SlotCalendar.slot_key(slot))
            if existing is not None:
                return self._items_of(repo, existing)
            ctx = build_slot_input(session, slot, self._tz, config)
            day_start, day_end = day_bounds_utc(
                datetime.combine(ctx.local_day, datetime.min.time(), tzinfo=self._tz)
            )
            planned_today = len(repo.originals_between(day_start, day_end))

        limit = min(self._max_per_day(), HARD_MAX_CONTENTS_PER_DAY)
        if planned_today >= limit:
            self._audit(
                "planner.skipped",
                ctx.slot_key,
                {"motivo": f"límite diario de {limit} contenidos ya planificado"},
            )
            return ()
        return self._plan(ctx)

    # ================================================================== núcleo
    def _plan(self, ctx: SlotInput) -> Sequence[PlannedItem]:
        excluded: set[int] = set()
        substitutions: list[dict[str, Any]] = []
        for attempt in range(1 + ctx.config.max_sustituciones):
            selection = self._selector.select(ctx, excluded_media=frozenset(excluded))
            decision = selection.decision
            if decision is None:
                self._audit(
                    "planner.no_content",
                    ctx.slot_key,
                    {
                        "motivo": "ninguna regla dejó un archivo publicable",
                        "reglas": [t.to_json() for t in selection.trace],
                        "sustituciones": substitutions,
                    },
                )
                self._notify_empty(ctx, "sin_contenido" if not substitutions else "sin_red_viable")
                return ()
            results = self._prepare_networks(ctx, decision)
            if any(r.ok for r in results):
                return self._commit(ctx, decision, results, substitutions)
            reason = "; ".join(r.reason or "sin motivo" for r in results) or "sin redes activas"
            substitutions.append({"archivo": decision.candidate.drive_file_id, "motivo": reason})
            self._record_failed_attempt(ctx, decision, results)
            excluded.add(decision.candidate.media_id)
            logger.warning(
                "Archivo sin ninguna red viable; se prueba el siguiente candidato",
                extra={"franja": ctx.slot_key, "intento": attempt + 1},
            )
        self._audit(
            "planner.exhausted",
            ctx.slot_key,
            {
                "motivo": "se agotaron las sustituciones permitidas sin una red viable",
                "sustituciones": substitutions,
            },
        )
        self._notify_empty(ctx, "sin_red_viable")
        return ()

    def _notify_empty(self, ctx: SlotInput, kind: EmptySlotKind) -> None:
        """Avisa al dueño de la franja vacía (gancho opcional; nunca interrumpe el plan)."""
        if self._on_empty_slot is None:
            return
        try:
            self._on_empty_slot(ctx, kind)
        except Exception:
            logger.exception("No se pudo avisar de la franja vacía")

    # ------------------------------------------------------------------ redes
    def _platforms_for(self, ctx: SlotInput, decision: Decision) -> tuple[Platform, ...]:
        enabled = ctx.config.enabled_platforms()
        campaign = decision.campaign
        if campaign is not None and campaign.platforms is not None:
            allowed = set(campaign.platforms)
            return tuple(p for p in enabled if p in allowed)
        return enabled

    def _prepare_networks(self, ctx: SlotInput, decision: Decision) -> list[NetworkResult]:
        platforms = self._platforms_for(ctx, decision)
        adaptations = adapt_for_platforms(
            source=self._source,
            adapter=self._adapter,
            drive_file_id=decision.candidate.drive_file_id,
            media_type=decision.candidate.media_type,
            platforms=platforms,
        )
        viable = [p for p in platforms if adaptations[p].ok]
        variants: dict[Platform, PlatformCopy] = {}
        copy_reasons: dict[Platform, str] = {}
        if viable:
            variants, copy_reasons = self._write_copy(ctx, decision, viable)
        results: list[NetworkResult] = []
        for platform in platforms:
            adaptation = adaptations[platform]
            if not adaptation.ok:
                results.append(NetworkResult(platform, adaptation, None, adaptation.reason))
            elif platform in variants:
                results.append(NetworkResult(platform, adaptation, variants[platform]))
            else:
                label = PLATFORM_LABELS[platform]
                results.append(
                    NetworkResult(
                        platform,
                        adaptation,
                        None,
                        copy_reasons.get(platform, f"{label}: no se generó el texto."),
                    )
                )
        return results

    def _write_copy(
        self, ctx: SlotInput, decision: Decision, platforms: Sequence[Platform]
    ) -> tuple[dict[Platform, PlatformCopy], dict[Platform, str]]:
        candidate = decision.candidate
        # Estilo deducido del nombre de la carpeta (la categoría no cambia).
        key = style_key_for(candidate.category_slug)
        if key is None:
            reason = (
                f"La categoría «{candidate.category_slug}» no tiene un estilo de texto definido; "
                "no se genera texto."
            )
            return {}, {p: f"{PLATFORM_LABELS[p]}: {reason}" for p in platforms}
        campaign = decision.campaign
        product_name = (
            campaign.product_names.get(candidate.media_id) if campaign is not None else None
        ) or f"Línea de {(candidate.category_name or key.value).lower()}"
        try:
            with self._factory() as session:
                facts = self._facts()
                if decision.promotion_id is not None:
                    promo = session.get(Promotion, decision.promotion_id)
                    if promo is not None:
                        fact = PromotionFact(
                            title=promo.title,
                            authorized_conditions=promo.authorized_conditions,
                            valid_from=promo.valid_from,
                            valid_to=promo.valid_to,
                            active=promo.active,
                        )
                        facts = dataclasses.replace(facts, promotions=(*facts.promotions, fact))
                context = CopyContext(
                    product=ProductInfo(name=product_name, category=key),
                    platforms=tuple(platforms),
                    campaign=_campaign_info(campaign),
                    facts=facts,
                )
                outcome = self._copy_factory(session).generate(context)
        except AIError as exc:
            return {}, {
                p: f"{PLATFORM_LABELS[p]}: la IA no pudo generar el texto ({exc.message})"
                for p in platforms
            }
        variants = {v.platform: v for v in outcome.approved}
        reasons = {
            d.platform: (
                f"{PLATFORM_LABELS[d.platform]}: texto descartado por el validador "
                f"({'; '.join(d.reasons)})"
            )
            for d in outcome.discarded
        }
        return variants, reasons

    # ------------------------------------------------------------------ persistencia
    def _commit(
        self,
        ctx: SlotInput,
        decision: Decision,
        results: list[NetworkResult],
        substitutions: list[dict[str, Any]],
    ) -> Sequence[PlannedItem]:
        simulated = not all(self._real_mode(r.platform) for r in results)
        ok_results = [r for r in results if r.ok]
        lead = next(r for p in _RESTRICTIVE_FIRST for r in ok_results if r.platform is p)
        assert lead.variant is not None  # noqa: S101 (ok => hay variante)
        caption = f"{lead.variant.text}\n\n{lead.variant.cta}".strip()
        candidate = decision.candidate
        campaign = decision.campaign
        title = (
            (campaign.product_names.get(candidate.media_id) if campaign else None)
            or candidate.category_name
            or candidate.drive_file_id
        )
        explanation = decision.to_json()
        extra: dict[str, Any] = {
            "origen": "planificador",
            "franja": ctx.slot_key,
            "titulo": title,
            "simulado": simulated,
            "decision": explanation,
            "redes": {r.platform.value: r.to_json() for r in results},
            "variantes": {
                r.platform.value: {
                    "texto": r.variant.text,
                    "cta": r.variant.cta,
                    "hashtags": list(r.variant.hashtags),
                }
                for r in ok_results
                if r.variant is not None
            },
            "sustituciones": substitutions,
        }
        planned: list[tuple[int, int, Platform]] = []
        with write_session(self._factory) as session:
            repo = PlanningRepository(session)
            post = repo.add_post(
                media_id=candidate.media_id,
                campaign_id=campaign.id if campaign else None,
                promotion_id=decision.promotion_id,
                category_id=candidate.category_id,
                caption=caption,
                hashtags=lead.variant.hashtags,
                extra=extra,
            )
            for result in results:
                target = repo.add_target(
                    post_id=post.id,
                    platform=result.platform,
                    scheduled_for=ctx.slot,
                    simulated=not self._real_mode(result.platform),
                    omitted_reason=None if result.ok else result.reason,
                )
                if result.ok:
                    planned.append((post.id, target.id, result.platform))
            self._touch_media(session, candidate.media_id, ctx.slot, count_use=True)
            audit = AuditService(session, self._clock, self._audit_key())
            audit.record(
                actor=ACTOR_PLANNER,
                action="planner.decision",
                entity_type="post",
                entity_id=str(post.id),
                payload={**explanation, "redes": extra["redes"], "sustituciones": substitutions},
            )
            for result in results:
                if not result.ok:
                    audit.record(
                        actor=ACTOR_PLANNER,
                        action="planner.network_omitted",
                        entity_type="post",
                        entity_id=str(post.id),
                        payload={
                            "red": result.platform.value,
                            "motivo": result.reason,
                            "archivo": candidate.drive_file_id,
                            "franja": ctx.slot_key,
                        },
                    )
            for sub in substitutions:
                audit.record(
                    actor=ACTOR_PLANNER,
                    action="planner.substitution",
                    entity_type="post",
                    entity_id=str(post.id),
                    payload={
                        "franja": ctx.slot_key,
                        "archivo_original": sub["archivo"],
                        "archivo_elegido": candidate.drive_file_id,
                        "justificacion": sub["motivo"],
                    },
                )
        return self._enqueue(ctx, explanation, planned)

    def _enqueue(
        self, ctx: SlotInput, explanation: dict[str, Any], planned: list[tuple[int, int, Platform]]
    ) -> list[PlannedItem]:
        items = [PlannedItem(post_id=p, post_target_id=t, platform=pl) for p, t, pl in planned]
        if self._enqueuer is None:
            return items
        for post_id, target_id, platform in planned:
            key = make_idempotency_key(post_id, platform, ctx.slot_key)
            job, created = self._enqueuer.enqueue(
                idempotency_key=key,
                run_at=ctx.slot,
                post_target_id=target_id,
                payload={"planificador": {"franja": ctx.slot_key, "red": platform.value}},
            )
            if created:
                with write_session(self._factory) as session:
                    append_job_event(
                        session,
                        job_id=job.id,
                        event_type="planner.decision",
                        clock=self._clock,
                        hmac_key=self._audit_key(),
                        detail={"red": platform.value, "decision": explanation},
                    )
        return items

    def _record_failed_attempt(
        self, ctx: SlotInput, decision: Decision, results: list[NetworkResult]
    ) -> None:
        """Deja constancia del archivo descartado por no tener ninguna red viable."""
        with write_session(self._factory) as session:
            repo = PlanningRepository(session)
            post = repo.add_post(
                media_id=decision.candidate.media_id,
                campaign_id=decision.campaign.id if decision.campaign else None,
                promotion_id=decision.promotion_id,
                category_id=decision.candidate.category_id,
                caption=None,
                hashtags=(),
                extra={
                    "origen": "planificador",
                    "franja": ctx.slot_key,
                    "intento_fallido": True,
                    "decision": decision.to_json(),
                    "redes": {r.platform.value: r.to_json() for r in results},
                },
            )
            for result in results:
                repo.add_target(
                    post_id=post.id,
                    platform=result.platform,
                    scheduled_for=ctx.slot,
                    simulated=not self._real_mode(result.platform),
                    omitted_reason=result.reason or "sin motivo",
                )
            self._touch_media(session, decision.candidate.media_id, ctx.slot, count_use=False)
            AuditService(session, self._clock, self._audit_key()).record(
                actor=ACTOR_PLANNER,
                action="planner.file_discarded",
                entity_type="post",
                entity_id=str(post.id),
                payload={
                    "franja": ctx.slot_key,
                    "archivo": decision.candidate.drive_file_id,
                    "motivo": "ninguna red puede recibir el archivo",
                    "redes": {r.platform.value: r.reason for r in results},
                },
            )

    @staticmethod
    def _touch_media(session: Session, media_id: int, slot: datetime, *, count_use: bool) -> None:
        media = session.get(MediaFile, media_id)
        if media is not None:
            media.last_used_at = slot
            if count_use:
                media.use_count += 1

    def _items_of(self, repo: PlanningRepository, post: Post) -> list[PlannedItem]:
        targets: list[PostTarget] = repo.targets_of(post.id)
        return [
            PlannedItem(post_id=post.id, post_target_id=t.id, platform=t.platform)
            for t in targets
            if t.error_code != "omitida"
        ]

    def _ensure_calendar(self) -> None:
        """Siembra (una sola vez) las fechas comerciales 2026-2028 que usa la regla de temporada."""
        try:
            with self._factory() as session:
                CommercialCalendarService(session, self._clock).ensure_seeded()
        except Exception:
            logger.exception("No se pudo sembrar el calendario comercial")

    def _audit(self, action: str, slot_key: str, payload: dict[str, Any]) -> None:
        try:
            with write_session(self._factory) as session:
                AuditService(session, self._clock, self._audit_key()).record(
                    actor=ACTOR_PLANNER,
                    action=action,
                    entity_type="franja",
                    entity_id=slot_key,
                    payload=payload,
                )
        except Exception:
            logger.exception("No se pudo auditar la decisión del planificador")


def _campaign_info(campaign: CampaignCandidate | None) -> CampaignInfo | None:
    if campaign is None:
        return None
    return CampaignInfo(name=campaign.name, objective=(campaign.description or "")[:200])
