"""Servicio de generación de textos: proveedor + validador + control de costos (F5-04, F5-07).

Flujo por solicitud:

1. Antes de CADA llamada se comprueba el tope de gasto (``CostGuard``).
2. Se pide al proveedor una variante por red pendiente y cada una pasa por el
   ``CopyValidator`` determinista.
3. Las que fallan se regeneran, como máximo ``max_regenerations`` (2) veces; después se
   DESCARTAN con el motivo. Una variante descartada nunca llega a ``PROGRAMADO``.
4. Cada llamada queda en ``ai_generations``; además se guarda una fila de resultado
   (``copy_resultado``). Con ``pause_threshold`` (3) resultados rechazados SEGUIDOS se avisa
   (notificación CRITICA) y se llama a ``on_pause`` para que la automatización se pause.

Los errores reintentables (límite de uso, servidor, conexión) y los de configuración (clave,
modelo, facturación) se registran y se propagan: no se resuelven regenerando.
"""

from __future__ import annotations

import dataclasses
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.costs import CostGuard, facts_to_json
from app.ai.errors import (
    AIBudgetExceededError,
    AIError,
    AIInvalidOutputError,
    AIRefusalError,
    AITruncatedError,
    AIUnexpectedStopError,
)
from app.ai.models import CopyContext, GenerationMeta, PlatformCopy, TokenUsage
from app.ai.ports import TextProvider
from app.ai.prompts import build_copy_prompt
from app.ai.validators import CopyValidator
from app.core.clock import Clock
from app.models.ai_analytics import AIGeneration
from app.models.enums import AIGenerationStatus, NotificationLevel, Platform
from app.services.notification_service import create_notification

logger = logging.getLogger(__name__)

PURPOSE_COPY: Final[str] = "copy"
PURPOSE_RESULT: Final[str] = "copy_resultado"
DEFAULT_MAX_REGENERATIONS: Final[int] = 2
DEFAULT_PAUSE_THRESHOLD: Final[int] = 3

#: Fallos del modelo que se resuelven regenerando (el resto se propaga).
_REGENERABLE: Final[tuple[type[AIError], ...]] = (
    AIRefusalError,
    AITruncatedError,
    AIInvalidOutputError,
    AIUnexpectedStopError,
)


@dataclass(frozen=True)
class DiscardedVariant:
    platform: Platform
    reasons: tuple[str, ...]
    attempts: int


@dataclass(frozen=True)
class CopyOutcome:
    approved: tuple[PlatformCopy, ...]
    discarded: tuple[DiscardedVariant, ...]
    calls: int
    cost_micro_usd: int
    budget_blocked: bool = False
    automation_paused: bool = False

    @property
    def ok(self) -> bool:
        return not self.discarded


class CopyService:
    def __init__(
        self,
        provider: TextProvider,
        validator: CopyValidator,
        guard: CostGuard,
        session: Session,
        clock: Clock,
        *,
        max_regenerations: int = DEFAULT_MAX_REGENERATIONS,
        pause_threshold: int = DEFAULT_PAUSE_THRESHOLD,
        on_pause: Callable[[str], None] | None = None,
    ) -> None:
        self._provider = provider
        self._validator = validator
        self._guard = guard
        self._session = session
        self._clock = clock
        self._max_regenerations = max_regenerations
        self._threshold = pause_threshold
        self._on_pause = on_pause

    def generate(self, context: CopyContext) -> CopyOutcome:
        now = self._clock.now()
        facts = dataclasses.replace(
            context.facts,
            promotions=tuple(p for p in context.facts.promotions if p.is_valid_at(now)),
            # C-01: el nombre del producto (dato de configuración) autoriza sus propios números.
            product_names=tuple(
                dict.fromkeys((*context.facts.product_names, context.product.name))
            ),
        )
        base = dataclasses.replace(context, facts=facts)
        pending: list[Platform] = list(dict.fromkeys(context.platforms))
        approved: dict[Platform, PlatformCopy] = {}
        reasons: dict[Platform, list[str]] = {p: [] for p in pending}
        attempts = {p: 0 for p in pending}
        calls = 0
        cost = 0
        blocked = False
        last_meta: GenerationMeta | None = None

        for _ in range(1 + self._max_regenerations):
            if not pending:
                break
            try:
                self._guard.check_before_call()
            except AIBudgetExceededError as exc:
                blocked = True
                for platform in pending:
                    reasons[platform].append(f"TOPE: {exc.message}")
                break
            attempt_ctx = dataclasses.replace(base, platforms=tuple(pending))
            for platform in pending:
                attempts[platform] += 1
            try:
                with self._guard.budget_scope():
                    result = self._provider.generate_copy(attempt_ctx)
            except AIError as exc:
                meta = exc.meta or self._empty_meta(attempt_ctx)
                last_meta = meta
                calls += max(meta.calls, 1)
                cost += meta.cost_micro_usd
                self._guard.record(
                    purpose=PURPOSE_COPY,
                    meta=meta,
                    status=AIGenerationStatus.ERROR,
                    response=exc.message,
                    commercial_data=self._data(attempt_ctx),
                    validation_errors=[f"{exc.code}: {exc.message}"],
                    post_id=context.post_id,
                )
                self._session.commit()
                self._guard.release_held()
                if isinstance(exc, AIBudgetExceededError):  # tope alcanzado a mitad de generación
                    blocked = True
                    for platform in pending:
                        reasons[platform].append(f"TOPE: {exc.message}")
                    break
                if not isinstance(exc, _REGENERABLE):
                    raise
                for platform in pending:
                    reasons[platform].append(f"IA: {exc.message}")
                continue

            last_meta = result.meta
            calls += result.meta.calls
            cost += result.meta.cost_micro_usd
            errors: list[str] = []
            returned: set[Platform] = set()
            for variant in result.variants:
                if variant.platform not in pending or variant.platform in returned:
                    continue
                returned.add(variant.platform)
                report = self._validator.validate_copy(
                    variant, facts, now=now, stop_reason=result.meta.stop_reason
                )
                if report.ok:
                    approved[variant.platform] = variant
                else:
                    detail = [f"{variant.platform}: {r}" for r in report.reasons]
                    errors += detail
                    reasons[variant.platform] += report.reasons
            for platform in pending:
                if platform not in returned:
                    errors.append(f"{platform}: la IA no devolvió la variante")
                    reasons[platform].append("VACIO: la IA no devolvió la variante")
            pending = [p for p in pending if p not in approved]
            self._guard.record(
                purpose=PURPOSE_COPY,
                meta=result.meta,
                status=AIGenerationStatus.RECHAZADA if errors else AIGenerationStatus.APROBADA,
                response=json.dumps(
                    [v.model_dump(mode="json") for v in result.variants], ensure_ascii=False
                ),
                commercial_data=self._data(attempt_ctx),
                validation_errors=errors,
                post_id=context.post_id,
            )
            self._session.commit()
            self._guard.release_held()

        discarded = tuple(
            DiscardedVariant(p, tuple(dict.fromkeys(reasons[p])), attempts[p]) for p in pending
        )
        paused = self._close(context, last_meta, discarded, blocked)
        return CopyOutcome(
            approved=tuple(approved[p] for p in context.platforms if p in approved),
            discarded=discarded,
            calls=calls,
            cost_micro_usd=cost,
            budget_blocked=blocked,
            automation_paused=paused,
        )

    # -- auxiliares --------------------------------------------------------------------------
    @staticmethod
    def _data(context: CopyContext) -> dict[str, object]:
        return {
            "producto": context.product.name,
            "categoria": context.product.category.value,
            "plataformas": [p.value for p in context.platforms],
            "datos_autorizados": facts_to_json(context.facts),
        }

    def _empty_meta(self, context: CopyContext) -> GenerationMeta:
        prompt = build_copy_prompt(context)
        return GenerationMeta(
            provider="claude" if not self._provider.is_simulated else "simulado",
            model="SIMULADO" if self._provider.is_simulated else "desconocido",
            prompt_version=prompt.version,
            prompt_sha256=prompt.sha256,
            prompt_text=prompt.record_text,
            usage=TokenUsage(),
            cost_micro_usd=0,
            calls=0,
            stop_reason="error",
            simulated=self._provider.is_simulated,
        )

    def _close(
        self,
        context: CopyContext,
        last_meta: GenerationMeta | None,
        discarded: tuple[DiscardedVariant, ...],
        blocked: bool,
    ) -> bool:
        """Guarda la fila de resultado y aplica la pausa por rechazos seguidos."""
        meta = dataclasses.replace(
            last_meta or self._empty_meta(context),
            usage=TokenUsage(),
            cost_micro_usd=0,
            calls=0,
        )
        if blocked:
            status = AIGenerationStatus.ERROR
        elif discarded:
            status = AIGenerationStatus.RECHAZADA
        else:
            status = AIGenerationStatus.APROBADA
        row = self._guard.record(
            purpose=PURPOSE_RESULT,
            meta=meta,
            status=status,
            response=None,
            commercial_data=self._data(context),
            validation_errors=[f"{d.platform}: {'; '.join(d.reasons)}" for d in discarded],
            post_id=context.post_id,
            accumulate=False,
        )
        row_id = row.id
        paused = False
        message = ""
        if status is AIGenerationStatus.RECHAZADA and self._streak_reached():
            paused = True
            message = (
                f"La IA produjo {self._threshold} resultados seguidos rechazados por el "
                "validador. Se pausa la automatización hasta que la revises."
            )
            create_notification(
                self._session,
                self._clock,
                level=NotificationLevel.CRITICA,
                title="Textos de IA rechazados repetidamente",
                message=message,
                entity_type="ai_generations",
                entity_id=str(row_id),
            )
        # A-02: se confirma ANTES de pausar. ``on_pause`` abre su propia conexión con
        # ``BEGIN IMMEDIATE``; con escrituras pendientes en esta sesión se bloquearía y, al fallar,
        # revertiría la fila del rechazo y la notificación.
        self._session.commit()
        if paused and self._on_pause is not None:
            try:
                self._on_pause(message)
            except Exception:
                logger.exception("No se pudo aplicar la pausa automática por rechazos seguidos")
                create_notification(
                    self._session,
                    self._clock,
                    level=NotificationLevel.CRITICA,
                    title="No se pudo pausar la automatización",
                    message=(
                        "La IA acumuló rechazos seguidos y la pausa automática falló. "
                        "Pausa la automatización manualmente."
                    ),
                    entity_type="ai_generations",
                    entity_id=str(row_id),
                )
                self._session.commit()
        if paused:
            logger.error("Pausa por rechazos seguidos del validador de IA")
        return paused

    def _streak_reached(self) -> bool:
        statuses = self._session.scalars(
            select(AIGeneration.status)
            .where(AIGeneration.purpose == PURPOSE_RESULT)
            .order_by(AIGeneration.id.desc())
            .limit(self._threshold)
        ).all()
        return len(statuses) == self._threshold and all(
            s is AIGenerationStatus.RECHAZADA for s in statuses
        )
