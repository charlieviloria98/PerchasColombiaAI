"""P-19 / P-33: cada red usa SU texto (``posts.extra.variantes``) y el editado por el dueño."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.automation.approvals import effective_caption, effective_hashtags
from app.automation.engine import AutomationEngine
from app.models.enums import Platform
from app.models.publishing import Post

from .conftest import GOOD_TEXT, seed_publication


def _set_variants(factory: sessionmaker[Session], post_id: int) -> None:
    with factory() as s:
        post = s.get(Post, post_id)
        assert post is not None
        extra = dict(post.extra or {})
        extra["variantes"] = {
            "FACEBOOK": {"texto": "Texto para Facebook", "cta": "Escríbanos", "hashtags": ["#fb"]},
            "INSTAGRAM": {"texto": "Texto para Instagram", "cta": "", "hashtags": ["#ig"]},
        }
        post.extra = extra
        s.commit()


def test_cada_red_ve_su_propio_texto_y_hashtags(
    client: TestClient, factory: sessionmaker[Session], engine: AutomationEngine
) -> None:
    fb, post_id, _ = seed_publication(factory, engine, platform=Platform.FACEBOOK)
    ig, _, _ = seed_publication(factory, engine, platform=Platform.INSTAGRAM, post_id=post_id)
    _set_variants(factory, post_id)
    a = client.get(f"/api/approvals/{fb}").json()
    b = client.get(f"/api/approvals/{ig}").json()
    assert a["texto"] == "Texto para Facebook\n\nEscríbanos" and a["hashtags"] == ["#fb"]
    assert b["texto"] == "Texto para Instagram" and b["hashtags"] == ["#ig"]
    # La huella cambia con el texto de la red: aprobar exige la de esa red.
    assert a["huella"] != b["huella"]


def test_el_texto_editado_gana_a_la_variante_y_sin_variante_se_usa_el_comun(
    factory: sessionmaker[Session], engine: AutomationEngine, client: TestClient
) -> None:
    _, post_id, _ = seed_publication(factory, engine, platform=Platform.FACEBOOK)
    with factory() as s:
        post = s.get(Post, post_id)
        assert post is not None
        assert effective_caption(None, post, Platform.FACEBOOK) == GOOD_TEXT  # sin variantes
        assert effective_hashtags(post, Platform.FACEBOOK) == ("#Bordados", "#PerchasColombia")
    _set_variants(factory, post_id)
    with factory() as s:
        post = s.get(Post, post_id)
        assert post is not None
        assert effective_caption({"texto_final": "Editado"}, post, Platform.FACEBOOK) == "Editado"
        assert effective_caption({}, post, Platform.TIKTOK) == GOOD_TEXT  # red sin variante
