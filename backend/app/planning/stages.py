"""Las reglas del planificador, en el orden en que se evalúan (documentado en docs/planificador.md).

Cada regla estrecha el conjunto de candidatos y deja una línea de rastro. Ninguna usa azar: el
desempate sale de ``sha256(semilla | elemento)`` y la semilla se deriva de la franja.

Orden:

* R0 ``elegibilidad``: guardarraíles (ya usado hoy, sin categoría, exclusiones del administrador,
  anti-repetición de archivo en N días; esta última se relaja SOLO si no queda nada, y se registra).
* R1 ``campanas``: campaña activa con prioridad y cupo semanal.
* R2 ``prioridades``: pesos 0..100 por categoría (peso 0 = no se elige, salvo campaña).
* R3 ``temporada``: multiplica los pesos de las categorías sugeridas por el calendario comercial.
* R4 ``reglas_admin``: "preferir" del administrador multiplica pesos (las "excluir" van en R0).
* R5 ``variedad``: no repetir la categoría anterior si hay alternativas.
* R6 ``alternancia``: foto/video distinto del anterior si hay alternativas.
* R7 ``reparto``: elige la categoría con mayor déficit respecto a su cuota por pesos.
* R8 ``rotacion``: dentro de la categoría, el archivo menos usado / usado hace más tiempo.
* Desempate: ``sha256(semilla | archivo)`` más bajo.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from typing import Final

from app.planning.domain import Candidate, PlanState, SlotInput, Stage

_EPOCH: Final[datetime] = datetime(1970, 1, 1, tzinfo=UTC)


def make_seed(slot_key: str) -> str:
    """Semilla determinista de una franja (fecha + franja)."""
    return hashlib.sha256(f"perchas-planificador|{slot_key}".encode()).hexdigest()


def tie_key(seed: str, item: str) -> str:
    """Clave de desempate reproducible: nunca aleatoria."""
    return hashlib.sha256(f"{seed}|{item}".encode()).hexdigest()


def _slug(candidate: Candidate) -> str:
    return candidate.category_slug or ""


class EligibilityStage:
    name = "elegibilidad"

    def apply(self, ctx: SlotInput, state: PlanState) -> None:
        pool = list(state.candidates)

        today = [c for c in pool if c.media_id in ctx.used_today]
        pool = [c for c in pool if c.media_id not in ctx.used_today]
        if today:
            state.candidates = pool
            state.note(
                "R0 elegibilidad", f"{len(today)} archivo(s) ya planificados hoy, descartados"
            )

        no_category = [c for c in pool if c.category_slug is None]
        pool = [c for c in pool if c.category_slug is not None]
        if no_category:
            state.candidates = pool
            state.note(
                "R0 elegibilidad", f"{len(no_category)} archivo(s) sin categoría, descartados"
            )

        excluded = {
            r.category_slug
            for r in ctx.admin_rules
            if r.action == "excluir" and r.applies(ctx.weekday, ctx.slot_label)
        }
        if excluded:
            pool = [c for c in pool if c.category_slug not in excluded]
            state.candidates = pool
            state.note(
                "R0 elegibilidad",
                "regla del administrador: se excluyen las categorías "
                + ", ".join(sorted(excluded)),
            )

        days = ctx.config.anti_repeticion_dias
        cutoff = ctx.slot - timedelta(days=days)
        fresh = [c for c in pool if c.last_used_at is None or c.last_used_at <= cutoff]
        if fresh:
            removed = len(pool) - len(fresh)
            state.candidates = fresh
            state.note(
                "R0 elegibilidad",
                f"anti-repetición: {removed} archivo(s) usados en los últimos {days} días "
                "descartados",
            )
        elif pool:
            oldest = min((c.last_used_at or _EPOCH) for c in pool)
            state.candidates = [c for c in pool if (c.last_used_at or _EPOCH) == oldest]
            state.note(
                "R0 elegibilidad",
                f"RELAJADA: todos los archivos se usaron en los últimos {days} días; se conservan "
                "los de uso más antiguo (inventario insuficiente)",
            )
        else:
            state.candidates = []
            state.note("R0 elegibilidad", "sin archivos elegibles")


class CampaignStage:
    name = "campanas"

    def apply(self, ctx: SlotInput, state: PlanState) -> None:
        for campaign in sorted(ctx.campaigns, key=lambda c: (-c.priority, c.id)):
            label = f"campaña «{campaign.name}» (prioridad {campaign.priority})"
            if campaign.blocked_reason:
                state.note("R1 campañas", f"{label} no aplica: {campaign.blocked_reason}")
                continue
            if campaign.used_this_week >= campaign.max_per_week:
                state.note(
                    "R1 campañas",
                    f"{label} no aplica: ya tiene {campaign.used_this_week} de "
                    f"{campaign.max_per_week} publicaciones permitidas esta semana",
                )
                continue
            pool = [c for c in state.candidates if c.media_id in campaign.media_ids]
            if not pool:
                state.note("R1 campañas", f"{label} no aplica: sin archivos elegibles")
                continue
            state.candidates = pool
            state.campaign = campaign
            state.note(
                "R1 campañas",
                f"{label} tiene prioridad; cupo {campaign.used_this_week + 1} de "
                f"{campaign.max_per_week} esta semana",
            )
            return
        state.note("R1 campañas", "sin campaña aplicable; contenido habitual")


class PriorityStage:
    name = "prioridades"

    def apply(self, ctx: SlotInput, state: PlanState) -> None:
        state.weights = {slug: float(w) for slug, w in ctx.weights.items()}
        slugs = sorted({_slug(c) for c in state.candidates})
        shown = ", ".join(f"{s}={state.weights.get(s, 0):g}" for s in slugs)
        if state.campaign is None:
            kept = [c for c in state.candidates if state.weights.get(_slug(c), 0.0) > 0]
            dropped = len(state.candidates) - len(kept)
            state.candidates = kept
            state.note(
                "R2 prioridades",
                f"pesos {shown}; {dropped} archivo(s) con peso 0 descartados",
            )
        else:
            state.note("R2 prioridades", f"pesos {shown} (la campaña manda sobre el peso 0)")


class SeasonStage:
    name = "temporada"

    def apply(self, ctx: SlotInput, state: PlanState) -> None:
        boosted: list[str] = []
        for slug, events in sorted(ctx.season.items()):
            if slug in state.weights and state.weights[slug] > 0:
                state.weights[slug] *= ctx.config.impulso_temporada
                boosted.append(f"{slug} x{ctx.config.impulso_temporada:g} ({', '.join(events)})")
        detail = (
            "; ".join(boosted) if boosted else "sin temporada cercana que afecte las categorías"
        )
        state.note("R3 temporada", detail)


class AdminRulesStage:
    name = "reglas_admin"

    def apply(self, ctx: SlotInput, state: PlanState) -> None:
        applied: list[str] = []
        for rule in ctx.admin_rules:
            if rule.action != "preferir" or not rule.applies(ctx.weekday, ctx.slot_label):
                continue
            if state.weights.get(rule.category_slug, 0.0) > 0:
                state.weights[rule.category_slug] *= rule.factor
                applied.append(f"{rule.name}: {rule.category_slug} x{rule.factor:g}")
        state.note(
            "R4 reglas del administrador",
            "; ".join(applied) if applied else "sin reglas de preferencia aplicables",
        )


class VarietyStage:
    name = "variedad"

    def apply(self, ctx: SlotInput, state: PlanState) -> None:
        last = ctx.history[0] if ctx.history else None
        slugs = {_slug(c) for c in state.candidates}
        if last is not None and last.category_slug in slugs and len(slugs) > 1:
            state.candidates = [c for c in state.candidates if _slug(c) != last.category_slug]
            state.note("R5 variedad", f"no se repite la categoría anterior ({last.category_slug})")
        elif last is not None and last.category_slug in slugs:
            state.note(
                "R5 variedad",
                f"solo queda la categoría {last.category_slug}: no hay alternativas, se permite",
            )
        else:
            state.note("R5 variedad", "la categoría anterior no está entre los candidatos")


class AlternationStage:
    name = "alternancia"

    def apply(self, ctx: SlotInput, state: PlanState) -> None:
        last = ctx.history[0] if ctx.history else None
        if last is None:
            state.note("R6 alternancia", "sin historial previo")
            return
        other = [c for c in state.candidates if c.media_type != last.media_type]
        if other:
            state.candidates = other
            state.note(
                "R6 alternancia",
                f"el anterior fue {last.media_type.value}; se prefiere el otro tipo",
            )
        else:
            state.note(
                "R6 alternancia",
                f"solo hay {last.media_type.value}: no hay alternativas, se permite",
            )


class DistributionStage:
    name = "reparto"

    def apply(self, ctx: SlotInput, state: PlanState) -> None:
        slugs = sorted({_slug(c) for c in state.candidates})
        weights = {s: state.weights.get(s, 0.0) for s in slugs}
        if sum(weights.values()) <= 0:
            weights = {s: 1.0 for s in slugs}
        total = sum(weights.values())
        window = ctx.history[: ctx.config.ventana_historial]
        counts = {s: sum(1 for h in window if h.category_slug == s) for s in slugs}
        deficits = {s: weights[s] / total * (len(window) + 1) - counts[s] for s in slugs}
        best = max(slugs, key=lambda s: (round(deficits[s], 9), -int(tie_key(ctx.seed, s), 16)))
        state.candidates = [c for c in state.candidates if _slug(c) == best]
        shown = ", ".join(f"{s}={deficits[s]:.2f}" for s in slugs)
        state.note("R7 reparto por pesos", f"déficit por categoría ({shown}); gana {best}")


class RotationStage:
    name = "rotacion"

    def apply(self, ctx: SlotInput, state: PlanState) -> None:
        best = min(
            state.candidates,
            key=lambda c: (
                c.last_used_at or _EPOCH,
                c.use_count,
                tie_key(ctx.seed, c.drive_file_id),
            ),
        )
        state.candidates = [best]
        state.note(
            "R8 rotación",
            "menos usado y de uso más antiguo; desempate por semilla "
            f"{ctx.seed[:8]} (franja {ctx.slot_key})",
        )


def default_stages() -> list[Stage]:
    """Las reglas en su orden documentado."""
    return [
        EligibilityStage(),
        CampaignStage(),
        PriorityStage(),
        SeasonStage(),
        AdminRulesStage(),
        VarietyStage(),
        AlternationStage(),
        DistributionStage(),
        RotationStage(),
    ]
