"""Preparación por red: adaptación, texto y sustitución justificada de archivos."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.ai.factory import build_copy_service_factory
from app.ai.models import CopyContext, CopyResult, PlatformCopy
from app.ai.simulated import SimulatedTextProvider
from app.automation.slots import SlotCalendar
from app.core.clock import FixedClock
from app.models.audit import AuditEvent
from app.models.config_models import Setting
from app.models.enums import MediaType, Platform
from app.models.enums import PublishStatus as S
from app.models.publishing import Job, Post, PostTarget
from app.planning.planner import DeterministicContentPlanner
from app.planning.stages import make_seed, tie_key
from app.schemas.settings import IaConfig
from tests.planning.helpers import (
    FakeAdapter,
    FakeSource,
    mark_calendar_seeded,
    seed_catalog,
    slots_between,
)

DAY = date(2027, 3, 8)


def _one_slot(clock: FixedClock):  # type: ignore[no-untyped-def]
    slot = slots_between(DAY, 1)[0]
    clock.set(slot)
    return slot


def test_archivo_no_adaptable_omite_esa_red_con_motivo(
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    planner: DeterministicContentPlanner,
    adapter: FakeAdapter,
) -> None:
    mark_calendar_seeded(session_factory)
    seed_catalog(session_factory, per_category=1)
    adapter.bad_profiles["facebook_photo"] = "El archivo es demasiado pequeño para Facebook."
    adapter.bad_profiles["facebook_video"] = "El video supera la duración permitida."
    items = planner.plan_for_slot(_one_slot(clock))
    assert items and Platform.FACEBOOK not in {i.platform for i in items}
    with session_factory() as s:
        fb = s.scalars(select(PostTarget).where(PostTarget.platform == Platform.FACEBOOK)).one()
        assert fb.status is S.OMITIDO and "Facebook" in (fb.error_message or "")
        assert s.scalars(
            select(AuditEvent).where(AuditEvent.action == "planner.network_omitted")
        ).first()
        # No hubo sustitución de archivo: un solo post, sin intentos fallidos
        posts = s.scalars(select(Post)).all()
        assert len(posts) == 1 and not (posts[0].extra or {})["sustituciones"]


def test_tiktok_omite_imagenes_con_motivo(
    session_factory: sessionmaker[Session], clock: FixedClock, planner: DeterministicContentPlanner
) -> None:
    mark_calendar_seeded(session_factory)
    seed_catalog(session_factory, per_category=1, video_parity=1)  # solo imágenes
    planner.plan_for_slot(_one_slot(clock))
    with session_factory() as s:
        tt = s.scalars(select(PostTarget).where(PostTarget.platform == Platform.TIKTOK)).one()
        assert tt.status is S.OMITIDO and "no admite imágenes" in (tt.error_message or "")


def test_si_ninguna_red_sirve_se_sustituye_registrando_y_justificando(
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    planner: DeterministicContentPlanner,
    adapter: FakeAdapter,
) -> None:
    mark_calendar_seeded(session_factory)
    seed_catalog(session_factory, per_category=2, categories=(("bordados", "Bordados", 10),))
    slot = _one_slot(clock)
    seed = make_seed(SlotCalendar.slot_key(slot))
    first, second = sorted(("bordados-00", "bordados-01"), key=lambda f: tie_key(seed, f))
    adapter.bad_files[first] = "Duración excesiva."
    items = planner.plan_for_slot(slot)
    assert items
    with session_factory() as s:
        good = s.get(Post, items[0].post_id)
        assert good is not None
        subs = (good.extra or {})["sustituciones"]
        assert subs and subs[0]["archivo"] == first and "Duración excesiva" in subs[0]["motivo"]
        sub = s.scalars(select(AuditEvent).where(AuditEvent.action == "planner.substitution")).one()
        assert sub.payload["archivo_original"] == first  # type: ignore[index]
        assert sub.payload["archivo_elegido"] == second  # type: ignore[index]
        discarded = select(AuditEvent).where(AuditEvent.action == "planner.file_discarded")
        assert s.scalars(discarded).first()


def test_sin_descargador_todas_las_redes_quedan_omitidas_y_nada_se_encola(
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    planner: DeterministicContentPlanner,
    source: FakeSource,
) -> None:
    mark_calendar_seeded(session_factory)
    seed_catalog(session_factory, per_category=1)
    source.missing = {f"{s}-00" for s in ("bordados", "estampados", "dotaciones", "camisas_polos")}
    assert planner.plan_for_slot(_one_slot(clock)) == ()
    with session_factory() as s:
        assert s.scalars(select(Job)).first() is None
        assert s.scalars(select(AuditEvent).where(AuditEvent.action == "planner.exhausted")).first()


class _PromesaFalsa(SimulatedTextProvider):
    """Modelo que inventa un descuento: el validador determinista debe descartarlo."""

    def generate_copy(self, context: CopyContext) -> CopyResult:
        real = super().generate_copy(context)
        bad = [
            PlatformCopy(
                platform=v.platform,
                text="Llévalo con 50% de descuento hoy.",
                cta=v.cta,
                hashtags=v.hashtags,
            )
            for v in real.variants
        ]
        return CopyResult(variants=tuple(bad), meta=real.meta)


def test_texto_descartado_por_el_validador_omite_las_redes_con_motivo(
    session_factory: sessionmaker[Session], clock: FixedClock, make_planner: Any
) -> None:
    mark_calendar_seeded(session_factory)
    seed_catalog(session_factory, per_category=2)
    factory = build_copy_service_factory(_PromesaFalsa(), clock, IaConfig, lambda r: None)
    with session_factory() as s:
        s.add(Setting(key="planificador", value={"max_sustituciones": 0}))
        s.commit()
    planner = make_planner(copy_factory=factory)
    assert planner.plan_for_slot(_one_slot(clock)) == ()
    with session_factory() as s:
        targets = s.scalars(select(PostTarget)).all()
        assert targets and all(t.status is S.OMITIDO for t in targets)
        assert all("descartado por el validador" in (t.error_message or "") for t in targets)
        assert s.scalars(select(Job)).first() is None


def test_un_video_nuevo_se_prepara_para_las_cuatro_redes(
    session_factory: sessionmaker[Session], clock: FixedClock, planner: DeterministicContentPlanner
) -> None:
    mark_calendar_seeded(session_factory)
    seed_catalog(session_factory, per_category=1, categories=(("bordados", "Bordados", 10),))
    with session_factory() as s:
        from app.models.content import MediaFile

        s.scalars(select(MediaFile)).one().media_type = MediaType.VIDEO
        s.commit()
    items = planner.plan_for_slot(_one_slot(clock))
    assert {i.platform for i in items} == set(Platform)
