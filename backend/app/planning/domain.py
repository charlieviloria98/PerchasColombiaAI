"""Tipos del planificador: entradas inmutables de una franja y el rastro de la decisión."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Literal, Protocol

from app.models.enums import MediaType, Platform
from app.planning.config import PlannerConfig


@dataclass(frozen=True)
class Candidate:
    """Archivo del inventario que puede elegirse."""

    media_id: int
    drive_file_id: str
    media_type: MediaType
    category_id: int | None
    category_slug: str | None
    category_name: str | None
    last_used_at: datetime | None
    use_count: int


@dataclass(frozen=True)
class CampaignCandidate:
    """Campaña activa en la fecha de la franja."""

    id: int
    name: str
    priority: int
    max_per_week: int
    used_this_week: int
    media_ids: frozenset[int]
    product_names: Mapping[int, str]
    promotion_id: int | None
    blocked_reason: str | None
    platforms: tuple[Platform, ...] | None
    description: str | None = None


@dataclass(frozen=True)
class HistoryEntry:
    """Contenido original reciente (el más nuevo primero)."""

    media_id: int
    category_slug: str | None
    media_type: MediaType
    planned_for: datetime


@dataclass(frozen=True)
class AdminRule:
    """Regla del administrador (``priority_rules`` protegida con ``params.tipo = regla_admin``)."""

    name: str
    action: Literal["excluir", "preferir"]
    category_slug: str
    weekdays: frozenset[int] | None = None
    slot_label: str | None = None
    factor: float = 2.0

    def applies(self, weekday: int, slot_label: str) -> bool:
        if self.weekdays is not None and weekday not in self.weekdays:
            return False
        return not (self.slot_label is not None and self.slot_label != slot_label)


@dataclass(frozen=True)
class SlotInput:
    """Todo lo que las reglas pueden mirar. Se construye UNA vez por franja."""

    slot: datetime
    slot_key: str
    local_day: date
    weekday: int
    slot_label: str
    seed: str
    config: PlannerConfig
    candidates: tuple[Candidate, ...]
    campaigns: tuple[CampaignCandidate, ...]
    weights: Mapping[str, float]
    history: tuple[HistoryEntry, ...]
    admin_rules: tuple[AdminRule, ...]
    season: Mapping[str, tuple[str, ...]]
    used_today: frozenset[int]


@dataclass(frozen=True)
class TraceStep:
    """Una línea del rastro auditable: qué regla, qué hizo y cuántos candidatos quedaron."""

    rule: str
    detail: str
    remaining: int

    def to_json(self) -> dict[str, Any]:
        return {"regla": self.rule, "detalle": self.detail, "quedan": self.remaining}


@dataclass
class PlanState:
    """Estado mutable que recorre las reglas, en orden."""

    candidates: list[Candidate]
    weights: dict[str, float] = field(default_factory=dict)
    campaign: CampaignCandidate | None = None
    trace: list[TraceStep] = field(default_factory=list)

    def note(self, rule: str, detail: str) -> None:
        self.trace.append(TraceStep(rule, detail, len(self.candidates)))


@dataclass(frozen=True)
class Decision:
    """Resultado de elegir el contenido de una franja."""

    slot_key: str
    seed: str
    candidate: Candidate
    campaign: CampaignCandidate | None
    trace: tuple[TraceStep, ...]

    @property
    def promotion_id(self) -> int | None:
        return self.campaign.promotion_id if self.campaign else None

    def to_json(self) -> dict[str, Any]:
        return {
            "franja": self.slot_key,
            "semilla": self.seed,
            "archivo": self.candidate.drive_file_id,
            "categoria": self.candidate.category_slug,
            "tipo": self.candidate.media_type.value,
            "campana_id": self.campaign.id if self.campaign else None,
            "promocion_id": self.promotion_id,
            "reglas": [step.to_json() for step in self.trace],
        }


class Stage(Protocol):
    """Una regla del planificador. Se añaden reglas nuevas sin tocar las existentes (OCP)."""

    name: str

    def apply(self, ctx: SlotInput, state: PlanState) -> None: ...
