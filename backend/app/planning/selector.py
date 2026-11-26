"""``ContentSelector``: ejecuta las reglas en orden y devuelve UNA decisión con su rastro."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from app.planning.domain import Decision, PlanState, SlotInput, Stage, TraceStep
from app.planning.stages import default_stages


@dataclass(frozen=True)
class Selection:
    """Decisión o, si no hay contenido posible, el rastro que explica por qué."""

    decision: Decision | None
    trace: tuple[TraceStep, ...]


class ContentSelector:
    def __init__(self, stages: Sequence[Stage] | None = None) -> None:
        self._stages: tuple[Stage, ...] = (
            tuple(stages) if stages is not None else tuple(default_stages())
        )

    @property
    def stage_names(self) -> tuple[str, ...]:
        return tuple(s.name for s in self._stages)

    def select(self, ctx: SlotInput, *, excluded_media: frozenset[int] = frozenset()) -> Selection:
        state = PlanState(
            candidates=[c for c in ctx.candidates if c.media_id not in excluded_media]
        )
        for stage in self._stages:
            stage.apply(ctx, state)
            if not state.candidates:
                state.note(stage.name, "no quedan candidatos: no se publica nada en esta franja")
                return Selection(None, tuple(state.trace))
        chosen = state.candidates[0]
        return Selection(
            Decision(
                slot_key=ctx.slot_key,
                seed=ctx.seed,
                candidate=chosen,
                campaign=state.campaign,
                trace=tuple(state.trace),
            ),
            tuple(state.trace),
        )
