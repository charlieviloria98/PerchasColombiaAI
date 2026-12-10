"""Estilo de texto deducido del nombre de la carpeta de Drive (la categoría no cambia)."""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.ai.models import ContentCategoryKey as K
from app.core.clock import FixedClock
from app.models.audit import AuditEvent
from app.models.publishing import Post
from app.planning.planner import DeterministicContentPlanner
from app.planning.style_key import exact_style_key, style_key_for
from tests.planning.helpers import mark_calendar_seeded, seed_catalog, slots_between

DAY = date(2027, 3, 8)


@pytest.mark.parametrize(
    ("slug", "expected"),
    [
        # Los cuatro estilos tal cual (comportamiento anterior)
        ("bordados", K.BORDADOS),
        ("estampados", K.ESTAMPADOS),
        ("dotaciones", K.DOTACIONES),
        ("camisas_polos", K.CAMISAS_POLOS),
        ("camisas-polos", K.CAMISAS_POLOS),
        # Carpetas reales del dueño
        ("gorras_bordadas", K.BORDADOS),
        ("camisas_polo_bordadas", K.CAMISAS_POLOS),
        ("toallas_bordadas", K.BORDADOS),
        ("camisas_estampadas", K.ESTAMPADOS),
        ("camisa_oxford_bordadas", K.BORDADOS),
        ("camisas_bordadas", K.BORDADOS),
        ("video_camisas_estampadas", K.ESTAMPADOS),
        ("servicio_bordado", K.BORDADOS),
        ("video_toallas_bordadas", K.BORDADOS),
        ("video_gorra_bordada", K.BORDADOS),
        ("video_camisas_polo_bordadas", K.CAMISAS_POLOS),
        # Otras formas razonables
        ("dotacion_empresarial", K.DOTACIONES),
        ("Polos Estampados", K.CAMISAS_POLOS),
        ("Dotación", K.DOTACIONES),
    ],
)
def test_estilo_deducido(slug: str, expected: K) -> None:
    assert style_key_for(slug) is expected


@pytest.mark.parametrize(
    "slug", [None, "", "otros_productos", "promociones", "sin_categoria", "napolitano", "apolo"]
)
def test_sin_estilo_si_nada_coincide(slug: str | None) -> None:
    # «napolitano» o «apolo» contienen «polo» pero no empiezan por esa palabra.
    assert style_key_for(slug) is None


def test_estilo_exacto_solo_acepta_los_cuatro() -> None:
    assert exact_style_key("bordados") is K.BORDADOS
    assert exact_style_key("gorras_bordadas") is None
    assert exact_style_key(None) is None


def _one_slot(clock: FixedClock):  # type: ignore[no-untyped-def]
    slot = slots_between(DAY, 1)[0]
    clock.set(slot)
    return slot


def test_carpeta_real_ya_genera_texto_y_conserva_su_categoria(
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    planner: DeterministicContentPlanner,
) -> None:
    mark_calendar_seeded(session_factory)
    seed_catalog(
        session_factory, per_category=2, categories=(("gorras_bordadas", "Gorras Bordadas", 50),)
    )
    items = planner.plan_for_slot(_one_slot(clock))
    assert items, "con una carpeta «gorras_bordadas» la franja debe quedar planificada"
    with session_factory() as s:
        posts = s.scalars(select(Post)).all()
        assert len(posts) == 1
        extra = posts[0].extra or {}
        assert not extra.get("intento_fallido")
        assert extra["decision"]["categoria"] == "gorras_bordadas"


def test_carpeta_sin_estilo_sigue_sin_texto(
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    planner: DeterministicContentPlanner,
) -> None:
    mark_calendar_seeded(session_factory)
    seed_catalog(
        session_factory, per_category=2, categories=(("otros_productos", "Otros productos", 50),)
    )
    assert planner.plan_for_slot(_one_slot(clock)) == ()
    with session_factory() as s:
        discarded = s.scalars(
            select(AuditEvent).where(AuditEvent.action == "planner.file_discarded")
        ).all()
        assert discarded
        assert "no tiene un estilo de texto definido" in str(discarded[0].payload)
