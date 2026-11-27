"""Recomendaciones de la IA con datos de soporte y propuestas dentro de los límites (RF-20).

Reglas (F9-xx, Prompt maestro sección 16):

* A la IA solo viajan AGREGADOS (promedios por red, categoría, franja y tipo de contenido):
  nunca textos de publicaciones, nombres de campañas, datos de clientes ni rutas.
* Sin muestra suficiente (umbral configurable) no se llama a la IA y no se recomienda nada.
* Toda llamada pasa por ``CostGuard`` (tope mensual y diario) y queda en ``ai_generations``.
* La IA solo PROPONE. Los pesos los valida ``PriorityAdjuster`` (rango permitido por regla) y el
  presupuesto ``BudgetGuard.check``; el dueño decide aceptar o rechazar cada propuesta.
* Toda salida lleva el aviso "correlación, no causalidad"; el texto con lenguaje causal se
  descarta.
"""

from __future__ import annotations

import dataclasses
import json
import logging
import math
import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Final, Literal

from sqlalchemy.orm import Session, sessionmaker

from app.ai.costs import CostGuard
from app.ai.errors import AIBudgetExceededError, AIError
from app.ai.models import (
    AnalysisDatum,
    AnalysisInput,
    GenerationMeta,
    Recommendation,
    TokenUsage,
)
from app.ai.ports import TextProvider
from app.ai.prompts import build_analysis_prompt
from app.analytics.aggregates import GroupStats, group, load_facts, totals
from app.analytics.store import DocStore
from app.core.audit import AuditService
from app.core.clock import Clock
from app.core.errors import ConflictError, NotFoundError, ValidationAppError
from app.models.enums import AIGenerationStatus
from app.repositories.priority_repository import PriorityRepository
from app.schemas.analytics import (
    ProposalItem,
    ProposalPage,
    RecommendationItem,
    RecommendationsResponse,
    SupportItem,
)
from app.schemas.settings import IaConfig
from app.services.budget_service import BudgetGuard
from app.services.priority_adjustment import PriorityAdjuster, ProposedAdjustment

logger = logging.getLogger(__name__)

PURPOSE_ANALYSIS: Final[str] = "analisis"
WINDOW_DAYS: Final[int] = 90
DEFAULT_MIN_SAMPLE: Final[int] = 20
MIN_SAMPLE_BOUNDS: Final[tuple[int, int]] = (5, 1000)
KEY_CONFIG: Final[str] = "analytics.config"
KEY_LATEST: Final[str] = "analytics.recommendations"
KEY_PROPOSALS: Final[str] = "analytics.proposals"
MAX_PROPOSALS_KEPT: Final[int] = 200
WEIGHT_FACTOR_RANGE: Final[tuple[float, float]] = (0.8, 1.25)
MIN_WEIGHT_STEP: Final[int] = 2

DISCLAIMER: Final[str] = (
    "Correlación, no causalidad: estas observaciones muestran asociaciones entre los datos, "
    "no demuestran que un cambio sea la causa de un resultado. Úselas como ideas para probar."
)
_CAUSAL = re.compile(
    r"\b(porque|debido\s+a|gracias\s+a|provoc\w*|caus[aoóe]\w*|a\s+causa\s+de|se\s+debe\s+a"
    r"|ocasion[aóo]\w*|es\s+el\s+motivo)\b",
    re.IGNORECASE,
)

Confidence = Literal["baja", "media", "alta"]
RunStatus = Literal["ok", "tope_ia", "error_ia"]


def clean_text(value: str, limit: int = 600) -> str:
    """Texto plano: sin caracteres de control (se muestra como texto, nunca como HTML: F9-08)."""
    normalized = unicodedata.normalize("NFKC", value)
    kept = "".join(
        ch for ch in normalized if ch in "\n " or not unicodedata.category(ch).startswith("C")
    )
    return kept.strip()[:limit]


def has_causal_language(*texts: str) -> bool:
    return any(_CAUSAL.search(t) for t in texts)


@dataclass(frozen=True)
class AnalysisRun:
    status: RunStatus
    message: str
    recommendations: tuple[RecommendationItem, ...] = ()
    simulated: bool = False
    dropped: int = 0


class AnalysisRunner:
    """Una llamada a ``TextProvider.analyze`` bajo ``CostGuard`` y con registro completo."""

    def __init__(
        self,
        session: Session,
        clock: Clock,
        provider: TextProvider,
        ia_config: Callable[[], IaConfig],
    ) -> None:
        self._session = session
        self._clock = clock
        self._provider = provider
        self._guard = CostGuard(session, clock, ia_config)

    def run(
        self, data: AnalysisInput, *, confidence_cap: Confidence, purpose: str = PURPOSE_ANALYSIS
    ) -> AnalysisRun:
        try:
            self._guard.check_before_call()
        except AIBudgetExceededError as exc:
            return AnalysisRun("tope_ia", exc.message)
        try:
            with self._guard.budget_scope():
                result = self._provider.analyze(data)
        except AIError as exc:
            self._guard.record(
                purpose=purpose,
                meta=exc.meta or self._empty_meta(data),
                status=AIGenerationStatus.ERROR,
                response=exc.message,
                commercial_data=self._commercial(data),
                validation_errors=[f"{exc.code}: {exc.message}"],
            )
            self._session.commit()
            self._guard.release_held()
            if isinstance(exc, AIBudgetExceededError):
                return AnalysisRun("tope_ia", exc.message)
            return AnalysisRun("error_ia", exc.message)
        kept, dropped = self._filter(result.recommendations, confidence_cap)
        self._guard.record(
            purpose=purpose,
            meta=result.meta,
            status=AIGenerationStatus.APROBADA if kept else AIGenerationStatus.RECHAZADA,
            response=json.dumps([i.model_dump(mode="json") for i in kept], ensure_ascii=False),
            commercial_data=self._commercial(data),
            validation_errors=(
                [f"{dropped} recomendación(es) descartada(s) por lenguaje causal"]
                if dropped
                else None
            ),
        )
        self._session.commit()
        self._guard.release_held()
        return AnalysisRun(
            "ok",
            "Recomendaciones generadas." if kept else "La IA no devolvió recomendaciones válidas.",
            tuple(kept),
            simulated=result.meta.simulated or self._provider.is_simulated,
            dropped=dropped,
        )

    @staticmethod
    def _commercial(data: AnalysisInput) -> dict[str, Any]:
        return {"datos_agregados": [dataclasses.asdict(d) for d in data.data[:200]]}

    def _empty_meta(self, data: AnalysisInput) -> GenerationMeta:
        prompt = build_analysis_prompt(data)
        simulated = self._provider.is_simulated
        return GenerationMeta(
            provider="simulado" if simulated else "claude",
            model="SIMULADO" if simulated else "desconocido",
            prompt_version=prompt.version,
            prompt_sha256=prompt.sha256,
            prompt_text=prompt.record_text,
            usage=TokenUsage(),
            cost_micro_usd=0,
            calls=0,
            stop_reason="error",
            simulated=simulated,
        )

    @staticmethod
    def _filter(
        items: tuple[Recommendation, ...], cap: Confidence
    ) -> tuple[list[RecommendationItem], int]:
        order: dict[str, int] = {"baja": 0, "media": 1, "alta": 2}
        kept: list[RecommendationItem] = []
        dropped = 0
        for rec in items:
            support = [(s.metric, s.observation) for s in rec.supporting_data]
            blob = [rec.title, rec.proposal, rec.caveats, *(o for _, o in support)]
            if has_causal_language(*blob):
                dropped += 1
                continue
            confidence: Confidence = rec.confidence
            if order[confidence] > order[cap]:
                confidence = cap
            kept.append(
                RecommendationItem(
                    titulo=clean_text(rec.title, 160),
                    propuesta=clean_text(rec.proposal),
                    datos_de_soporte=[
                        SupportItem(metrica=clean_text(m, 120), observacion=clean_text(o))
                        for m, o in support
                    ],
                    confianza=confidence,
                    limitaciones=clean_text(rec.caveats),
                )
            )
        return kept, dropped


def aggregate_data(period_label: str, groups: dict[str, list[GroupStats]]) -> list[AnalysisDatum]:
    """Convierte agregados en ``AnalysisDatum``. Solo números y nombres de categoría/red."""
    data: list[AnalysisDatum] = []
    for dimension, stats_list in groups.items():
        for stats in stats_list:
            if stats.con_datos == 0:
                continue
            label = f"{dimension}={stats.clave}"
            data.append(
                AnalysisDatum(
                    f"publicaciones_con_datos[{label}]",
                    str(stats.con_datos),
                    period_label,
                    "metricas_agregadas",
                )
            )
            reach = stats.average("reach")
            if reach is not None:
                data.append(
                    AnalysisDatum(
                        f"alcance_promedio[{label}]",
                        f"{reach:.1f}",
                        period_label,
                        "metricas_agregadas",
                    )
                )
            rate = stats.engagement_rate
            if rate is not None:
                data.append(
                    AnalysisDatum(
                        f"tasa_interaccion[{label}]",
                        f"{rate * 100:.2f}%",
                        period_label,
                        "metricas_agregadas",
                    )
                )
    return data


class RecommendationService:
    def __init__(
        self,
        session: Session,
        factory: sessionmaker[Session],
        clock: Clock,
        provider: TextProvider,
        ia_config: Callable[[], IaConfig],
        *,
        audit_key: bytes | None = None,
        session_ref: str | None = None,
    ) -> None:
        self._session = session
        self._factory = factory
        self._clock = clock
        self._provider = provider
        self._ia_config = ia_config
        self._audit = AuditService(session, clock, audit_key)
        self._audit_key = audit_key
        self._session_ref = session_ref
        self._store = DocStore(session)

    # ------------------------------------------------------------------ configuración
    def min_sample(self) -> int:
        raw = self._store.get(KEY_CONFIG)
        value = raw.get("muestra_minima") if isinstance(raw, dict) else None
        if isinstance(value, int) and not isinstance(value, bool):
            return min(max(value, MIN_SAMPLE_BOUNDS[0]), MIN_SAMPLE_BOUNDS[1])
        return DEFAULT_MIN_SAMPLE

    def set_min_sample(self, value: int) -> int:
        if isinstance(value, bool) or not MIN_SAMPLE_BOUNDS[0] <= value <= MIN_SAMPLE_BOUNDS[1]:
            raise ValidationAppError(
                f"La muestra mínima debe estar entre {MIN_SAMPLE_BOUNDS[0]} y "
                f"{MIN_SAMPLE_BOUNDS[1]} publicaciones con métricas."
            )
        self._store.put(KEY_CONFIG, {"muestra_minima": value}, "Umbral de muestra de la analítica")
        self._audit.record(
            actor="panel",
            action="analytics.config",
            entity_type="analytics",
            entity_id="muestra_minima",
            payload={"sesion": self._session_ref, "valor": value},
        )
        self._session.commit()
        return value

    # ------------------------------------------------------------------ recomendaciones
    def latest(self) -> RecommendationsResponse:
        raw = self._store.get(KEY_LATEST)
        if isinstance(raw, dict):
            return RecommendationsResponse.model_validate(raw)
        return RecommendationsResponse(
            estado="sin_generar",
            mensaje="Todavía no se han generado recomendaciones.",
            muestra_minima=self.min_sample(),
            aviso=DISCLAIMER,
        )

    def generate(self) -> RecommendationsResponse:
        now = self._clock.now()
        start = now - timedelta(days=WINDOW_DAYS)
        facts = load_facts(self._session, start, now + timedelta(days=1))
        minimum = self.min_sample()
        stats = totals(facts)
        sample = stats.con_datos
        label = f"últimos {WINDOW_DAYS} días"
        if sample < minimum:
            response = RecommendationsResponse(
                estado="sin_muestra",
                mensaje=(
                    f"Todavía no hay datos suficientes para recomendar: {sample} de {minimum} "
                    "publicaciones con métricas. No se hacen recomendaciones con muestras pequeñas."
                ),
                generado_en=now.isoformat(),
                periodo=label,
                muestra=sample,
                muestra_minima=minimum,
                aviso=DISCLAIMER,
            )
            return self._save_latest(response)
        groups = {
            "red": group(facts, "red"),
            "categoria": group(facts, "categoria"),
            "franja": group(facts, "franja"),
            "tipo": group(facts, "tipo"),
        }
        data = aggregate_data(label, groups)
        cap: Confidence = (
            "baja" if sample < 2 * minimum else "media" if sample < 3 * minimum else "alta"
        )
        run = AnalysisRunner(self._session, self._clock, self._provider, self._ia_config).run(
            AnalysisInput(
                data=tuple(data),
                question=(
                    "Con estas métricas agregadas, propón mejoras para la distribución de "
                    "publicaciones. Indica los datos que sustentan cada propuesta y recuerda "
                    "que son asociaciones, no causas."
                ),
            ),
            confidence_cap=cap,
        )
        # Las propuestas numéricas salen de los agregados (código determinista), no del texto
        # libre de la IA, y pasan igual por PriorityAdjuster / BudgetGuard.
        self._build_proposals(groups, minimum, cap)
        response = RecommendationsResponse(
            estado=run.status,
            mensaje=run.message,
            generado_en=now.isoformat(),
            periodo=label,
            muestra=sample,
            muestra_minima=minimum,
            simulado=run.simulated,
            aviso=DISCLAIMER,
            recomendaciones=list(run.recommendations),
            descartadas=run.dropped,
        )
        return self._save_latest(response)

    def _save_latest(self, response: RecommendationsResponse) -> RecommendationsResponse:
        response = response.model_copy(update={"id": self._store.next_id("recomendaciones")})
        self._store.put(KEY_LATEST, response.model_dump(mode="json"), "Última corrida de la IA")
        self._session.commit()
        return response

    # ------------------------------------------------------------------ propuestas
    def _load_proposals(self) -> list[dict[str, Any]]:
        raw = self._store.get(KEY_PROPOSALS)
        items = raw.get("items") if isinstance(raw, dict) else None
        return [i for i in items if isinstance(i, dict)] if isinstance(items, list) else []

    def _save_proposals(self, items: list[dict[str, Any]]) -> None:
        pending = [i for i in items if i["estado"] == "propuesta"]
        decided = [i for i in items if i["estado"] != "propuesta"][-MAX_PROPOSALS_KEPT:]
        self._store.put(KEY_PROPOSALS, {"items": decided + pending}, "Propuestas de la analítica")

    def _build_proposals(
        self, groups: dict[str, list[GroupStats]], minimum: int, confidence: Confidence
    ) -> None:
        items = self._load_proposals()
        # las propuestas pendientes anteriores se reemplazan por las nuevas
        items = [i for i in items if i["estado"] != "propuesta"]
        created = self._weight_proposals(groups["categoria"], groups["red"], minimum, confidence)
        created += self._budget_proposals(groups["red"], minimum, confidence)
        for proposal in created:
            proposal["id"] = self._store.next_id("propuestas")
            items.append(proposal)
        self._save_proposals(items)
        self._session.commit()

    def _confidence_for(self, size: int, group_min: int, cap: Confidence) -> Confidence:
        order = ["baja", "media", "alta"]
        own: Confidence = (
            "baja" if size < 2 * group_min else "media" if size < 4 * group_min else "alta"
        )
        return own if order.index(own) <= order.index(cap) else cap

    def _weight_proposals(
        self,
        by_category: list[GroupStats],
        by_network: list[GroupStats],
        minimum: int,
        cap: Confidence,
    ) -> list[dict[str, Any]]:
        overall = _merge(by_network).engagement_rate
        if overall is None or overall == 0:
            return []
        adjuster = PriorityAdjuster(self._session, self._clock, audit_key=self._audit_key)
        adjuster.ensure_rules()
        repo = PriorityRepository(self._session)
        group_min = max(5, minimum // 4)
        out: list[dict[str, Any]] = []
        by_name = {c.name: c for c in repo.categories()}
        for stats in by_category:
            category = by_name.get(stats.clave)
            rate = stats.engagement_rate
            if category is None or rate is None or stats.con_datos < group_min:
                continue
            rule = repo.rule_for_category(category.id)
            if (
                rule is None
                or rule.protected
                or not rule.ai_adjustable
                or not rule.active
                or category.priority <= 0
            ):
                continue
            factor = min(max(rate / overall, WEIGHT_FACTOR_RANGE[0]), WEIGHT_FACTOR_RANGE[1])
            low, high = math.ceil(rule.min_weight), math.floor(rule.max_weight)
            target = min(max(round(category.priority * factor), low), high)
            if abs(target - category.priority) < MIN_WEIGHT_STEP:
                continue
            direction = "subir" if target > category.priority else "bajar"
            out.append(
                {
                    "tipo": "peso",
                    "objetivo": category.slug,
                    "descripcion": (
                        f"{direction.capitalize()} el peso de «{category.name}» de "
                        f"{category.priority} a {target}."
                    ),
                    "actual": float(category.priority),
                    "propuesto": float(target),
                    "rango": [float(rule.min_weight), float(rule.max_weight)],
                    "estado": "propuesta",
                    "motivo": "Propuesta dentro del rango permitido; el dueño decide.",
                    "soporte": {
                        "metrica": "tasa_interaccion",
                        "observacion": (
                            f"Se observa una tasa de interacción de {rate * 100:.2f}% en "
                            f"«{category.name}» frente a {overall * 100:.2f}% del total "
                            f"({stats.con_datos} publicaciones con datos). Es una asociación, "
                            "no una causa."
                        ),
                    },
                    "confianza": self._confidence_for(stats.con_datos, group_min, cap),
                    "creada_en": self._clock.now().isoformat(),
                    "decidida_en": None,
                }
            )
        return out

    def _budget_proposals(
        self, by_network: list[GroupStats], minimum: int, cap: Confidence
    ) -> list[dict[str, Any]]:
        group_min = max(5, minimum // 4)
        ranked = [
            g for g in by_network if g.con_datos >= group_min and g.engagement_rate is not None
        ]
        if not ranked:
            return []
        best = max(ranked, key=lambda g: g.engagement_rate or 0.0)
        guard = BudgetGuard(self._factory, self._clock)
        # El tope se consulta ANTES de proponer cualquier monto (RF-25).
        probe = guard.check(0)
        if probe.available_cop < 2000:
            return []
        amount = (probe.available_cop // 2) // 1000 * 1000
        verdict = guard.check(amount)
        rate = best.engagement_rate or 0.0
        pesos = f"${amount:,}".replace(",", ".")
        return [
            {
                "tipo": "presupuesto",
                "objetivo": best.clave,
                "descripcion": (
                    f"Considerar destinar hasta {pesos} COP del presupuesto semanal a "
                    f"publicidad en {best.clave}. La app no compra anuncios: es solo una guía."
                ),
                "actual": float(probe.available_cop),
                "propuesto": float(amount),
                "rango": [0.0, float(probe.available_cop)],
                "estado": "propuesta" if verdict.allowed else "rechazada",
                "motivo": verdict.reason,
                "soporte": {
                    "metrica": "tasa_interaccion",
                    "observacion": (
                        f"{best.clave} muestra la mayor tasa de interacción observada "
                        f"({rate * 100:.2f}%, {best.con_datos} publicaciones con datos). "
                        "Es una asociación, no una causa."
                    ),
                },
                "confianza": self._confidence_for(best.con_datos, group_min, cap),
                "creada_en": self._clock.now().isoformat(),
                "decidida_en": None,
            }
        ]

    def list_proposals(self, status: str | None = None) -> ProposalPage:
        items = self._load_proposals()
        if status is not None:
            items = [i for i in items if i["estado"] == status]
        models = [ProposalItem.model_validate(i) for i in reversed(items)]
        return ProposalPage(items=models, total=len(models))

    def _find(self, proposal_id: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        items = self._load_proposals()
        for item in items:
            if item["id"] == proposal_id:
                return items, item
        raise NotFoundError("No se encontró la propuesta.")

    def reject(self, proposal_id: int) -> ProposalItem:
        items, item = self._find(proposal_id)
        if item["estado"] != "propuesta":
            raise ConflictError("La propuesta ya fue resuelta.")
        item["estado"] = "rechazada"
        item["motivo"] = "Rechazada por el dueño."
        item["decidida_en"] = self._clock.now().isoformat()
        self._save_proposals(items)
        self._audit_decision("analytics.proposal.reject", item)
        self._session.commit()
        return ProposalItem.model_validate(item)

    def accept(self, proposal_id: int) -> ProposalItem:
        items, item = self._find(proposal_id)
        if item["estado"] != "propuesta":
            raise ConflictError("La propuesta ya fue resuelta.")
        item["decidida_en"] = self._clock.now().isoformat()
        if item["tipo"] == "peso":
            outcome = PriorityAdjuster(self._session, self._clock, audit_key=self._audit_key).apply(
                [ProposedAdjustment(item["objetivo"], float(item["propuesto"]), item["motivo"])],
                source="analisis_aceptado_por_dueno",
            )
            if not outcome.applied:
                reason = outcome.rejected[0].reason if outcome.rejected else "no se pudo aplicar"
                item["estado"] = "invalida"
                item["motivo"] = f"No se aplicó: {reason}."
                self._save_proposals(items)
                self._audit_decision("analytics.proposal.invalid", item)
                self._session.commit()
                raise ConflictError(f"La propuesta ya no es válida: {reason}.")
            item["estado"] = "aceptada"
            item["motivo"] = "Aplicada por el dueño dentro del rango permitido."
        else:
            verdict = BudgetGuard(self._factory, self._clock).check(int(item["propuesto"]))
            if not verdict.allowed:
                item["estado"] = "invalida"
                item["motivo"] = verdict.reason
                self._save_proposals(items)
                self._audit_decision("analytics.proposal.invalid", item)
                self._session.commit()
                raise ConflictError(f"La propuesta ya no cabe en el presupuesto: {verdict.reason}")
            item["estado"] = "aceptada"
            item["motivo"] = "Aceptada como guía. La app no compra anuncios ni registra gasto."
        self._save_proposals(items)
        self._audit_decision("analytics.proposal.accept", item)
        self._session.commit()
        return ProposalItem.model_validate(item)

    def _audit_decision(self, action: str, item: dict[str, Any]) -> None:
        self._audit.record(
            actor="panel",
            action=action,
            entity_type="analytics_proposals",
            entity_id=str(item["id"]),
            payload={
                "sesion": self._session_ref,
                "tipo": item["tipo"],
                "objetivo": item["objetivo"],
                "propuesto": item["propuesto"],
                "estado": item["estado"],
            },
        )


def _merge(groups: list[GroupStats]) -> GroupStats:
    """Suma de grupos como si fuera un solo grupo (para la tasa global)."""
    merged = GroupStats("total")
    for g in groups:
        merged.publicaciones += g.publicaciones
        merged.con_datos += g.con_datos
        for name, value in g.totales.items():
            merged.totales[name] = merged.totales.get(name, 0.0) + value
        for name, n in g.muestras.items():
            merged.muestras[name] = merged.muestras.get(name, 0) + n
    return merged
