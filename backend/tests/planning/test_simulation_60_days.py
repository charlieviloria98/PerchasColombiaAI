"""Simulación de 60 días: variedad, alternancia, anti-repetición, límites y trazabilidad."""

from __future__ import annotations

import random
from collections import Counter
from datetime import date, timedelta
from itertools import pairwise
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.automation.constants import HARD_MAX_CONTENTS_PER_DAY
from app.core.clock import FixedClock
from app.models.audit import AuditEvent
from app.models.enums import MediaType
from app.models.enums import PublishStatus as S
from app.models.publishing import Job, JobEvent, PostTarget
from app.planning.planner import DeterministicContentPlanner
from tests.planning.helpers import (
    mark_calendar_seeded,
    scheduled_posts,
    seed_catalog,
    slots_between,
)

DAYS = 60
START_DAY = date(2027, 2, 16)
ANTI_REPEAT_DAYS = 14


@pytest.fixture
def simulated(
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    planner: DeterministicContentPlanner,
) -> list[dict[str, Any]]:
    mark_calendar_seeded(session_factory)
    seed_catalog(session_factory, per_category=12)
    for slot in slots_between(START_DAY, DAYS):
        clock.set(slot)
        planner.plan_for_slot(slot)
    return scheduled_posts(session_factory)


def test_dos_contenidos_originales_por_dia_durante_60_dias(simulated: list[dict[str, Any]]) -> None:
    assert len(simulated) == DAYS * 2
    per_day = Counter(p["at"].astimezone().date() for p in simulated)
    assert max(per_day.values()) <= HARD_MAX_CONTENTS_PER_DAY
    assert set(per_day.values()) == {2}


def test_no_repite_el_mismo_archivo_en_14_dias(simulated: list[dict[str, Any]]) -> None:
    last_seen: dict[str, Any] = {}
    for post in simulated:
        previous = last_seen.get(post["file"])
        if previous is not None:
            assert post["at"] - previous >= timedelta(days=ANTI_REPEAT_DAYS), post["file"]
        last_seen[post["file"]] = post["at"]


def test_nunca_la_misma_categoria_dos_veces_seguidas(simulated: list[dict[str, Any]]) -> None:
    for before, after in pairwise(simulated):
        assert before["cat"] != after["cat"], (before["at"], after["at"])


def test_alterna_foto_y_video(simulated: list[dict[str, Any]]) -> None:
    pairs = list(pairwise(simulated))
    alternated = sum(1 for a, b in pairs if a["type"] != b["type"])
    assert alternated / len(pairs) >= 0.9
    kinds = {p["type"] for p in simulated}
    assert kinds == {MediaType.IMAGEN, MediaType.VIDEO}


def test_el_reparto_sigue_los_pesos_y_todas_las_categorias_aparecen(
    simulated: list[dict[str, Any]],
) -> None:
    counts = Counter(p["cat"] for p in simulated)
    assert set(counts) == {"bordados", "estampados", "dotaciones", "camisas_polos"}
    assert (
        counts["bordados"] > counts["estampados"] > counts["dotaciones"] >= counts["camisas_polos"]
    )


def test_cada_decision_queda_explicada_en_auditoria_y_job_events(
    session_factory: sessionmaker[Session], simulated: list[dict[str, Any]]
) -> None:
    with session_factory() as s:
        decisions = s.scalars(
            select(AuditEvent).where(AuditEvent.action == "planner.decision")
        ).all()
        assert len(decisions) == len(simulated)
        payload = decisions[0].payload or {}
        rules = [step["regla"] for step in payload["reglas"]]
        assert rules[0].startswith("R0") and any(r.startswith("R8") for r in rules)
        assert payload["semilla"] and payload["franja"]
        job_decisions = s.scalar(
            select(func.count(JobEvent.id)).where(JobEvent.event_type == "planner.decision")
        )
        assert job_decisions == s.scalar(select(func.count(Job.id)))
        assert job_decisions and job_decisions >= len(simulated)


def test_se_encola_un_job_por_red_con_clave_idempotente(
    session_factory: sessionmaker[Session], simulated: list[dict[str, Any]]
) -> None:
    with session_factory() as s:
        targets = s.scalars(select(PostTarget).where(PostTarget.error_code.is_(None))).all()
        jobs = s.scalars(select(Job)).all()
        assert len(jobs) == len(targets)
        # ADR-021: cada trabajo nace pendiente de aprobación del dueño.
        assert {t.status for t in targets} == {S.PENDIENTE_APROBACION}
        assert len({j.idempotency_key for j in jobs}) == len(jobs)


def test_planear_dos_veces_la_misma_franja_no_duplica(
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    planner: DeterministicContentPlanner,
) -> None:
    mark_calendar_seeded(session_factory)
    seed_catalog(session_factory)
    slot = slots_between(START_DAY, 1)[0]
    clock.set(slot)
    first = planner.plan_for_slot(slot)
    second = planner.plan_for_slot(slot)
    assert [(i.post_id, i.platform) for i in first] == [(i.post_id, i.platform) for i in second]
    with session_factory() as s:
        assert s.scalar(select(func.count(Job.id))) == len(first)


def test_sin_azar_el_planificador_no_usa_random(
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    planner: DeterministicContentPlanner,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def prohibido(*_a: object, **_k: object) -> float:
        raise AssertionError("El planificador no puede usar números aleatorios")

    for name in ("random", "choice", "shuffle", "randint", "sample"):
        monkeypatch.setattr(random, name, prohibido)
    mark_calendar_seeded(session_factory)
    seed_catalog(session_factory)
    for slot in slots_between(START_DAY, 3):
        clock.set(slot)
        planner.plan_for_slot(slot)


def test_las_redes_programadas_son_las_compatibles(
    session_factory: sessionmaker[Session], simulated: list[dict[str, Any]]
) -> None:
    """Solo TikTok se omite, y únicamente para imágenes."""
    with session_factory() as s:
        omitted = s.scalars(select(PostTarget).where(PostTarget.error_code == "omitida")).all()
        for target in omitted:
            assert target.platform.value == "TIKTOK", target.error_message
            assert "no admite imágenes" in (target.error_message or "")
        programmed = s.scalar(
            select(func.count(PostTarget.id)).where(PostTarget.status == S.PENDIENTE_APROBACION)
        )
        assert programmed and programmed > len(simulated)
