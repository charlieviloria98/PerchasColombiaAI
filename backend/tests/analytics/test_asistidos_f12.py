"""F-12: los destinos asistidos (``asistido-…``) no cuentan como publicaciones reales."""

from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.models.enums import Platform
from app.models.publishing import PostTarget
from tests.analytics.helpers import NOW, WEEK48_MORNING, make_published


def _mark_assisted(factory: sessionmaker[Session], target_id: int, ext: str) -> None:
    with factory() as session:
        target = session.get(PostTarget, target_id)
        assert target is not None
        target.external_id = ext
        session.commit()


def test_el_dashboard_cuenta_aparte_los_listos_para_publicar_a_mano(
    client: TestClient, factory: sessionmaker[Session]
) -> None:
    moment = NOW - timedelta(hours=1)
    make_published(factory, published_at=moment)  # real
    asistido = make_published(factory, platform=Platform.WHATSAPP, published_at=moment)
    _mark_assisted(factory, asistido, "asistido-0123456789abcdef")
    body = client.get("/api/dashboard/summary").json()
    assert body["por_dia"][-1] == {"dia": "2026-12-02", "publicadas": 1, "listas_a_mano": 1}


def test_las_estadisticas_no_incluyen_los_asistidos(
    client: TestClient, factory: sessionmaker[Session]
) -> None:
    make_published(
        factory, platform=Platform.FACEBOOK, published_at=WEEK48_MORNING, metrics={"reach": 300}
    )
    asistido = make_published(
        factory, platform=Platform.TIKTOK, published_at=WEEK48_MORNING, metrics={"reach": 9999}
    )
    _mark_assisted(factory, asistido, "asistido-fedcba9876543210")
    body = client.get("/api/stats", params={"desde": "2026-11-23", "hasta": "2026-11-29"}).json()
    assert {r["red"] for r in body["por_red"]} == {"facebook"}
    assert body["serie"] == [{"dia": "2026-11-24", "facebook": 300}]


def test_los_posts_exponen_external_id_para_mostrar_listo_para_publicar_a_mano(
    client: TestClient, factory: sessionmaker[Session]
) -> None:
    real = make_published(factory, platform=Platform.FACEBOOK, published_at=NOW)
    asistido = make_published(factory, platform=Platform.WHATSAPP, published_at=NOW)
    _mark_assisted(factory, real, "fb-123")
    _mark_assisted(factory, asistido, "asistido-0011223344556677")
    items = client.get("/api/posts", params={"page_size": 50}).json()["items"]
    by_id = {i["id"]: i for i in items}
    assert by_id[real]["external_id"] == "fb-123"
    assert by_id[asistido]["external_id"].startswith("asistido-")
    assert "external_id" in items[0]
