"""Prueba de contrato de las herramientas de Composio: UN lugar para ajustar lo "no confirmado".

Cuando se pruebe con la cuenta real y algún nombre de parámetro o la forma de la respuesta
difiera, se corrige en ``app/integrations/composio/tools.py`` (argumentos) y en
``tests/composio/fake_composio.py`` (respuestas) y esta prueba debe seguir verde. Lo
no confirmado está listado en ``docs/integracion-composio.md``.
"""

from __future__ import annotations

import pytest

from app.integrations.composio import constants as c
from app.integrations.composio import tools as t
from app.integrations.composio.errors import UnsafeArgumentsError

FILE = t.file_object("perchas-abc.jpg", "image/jpeg", "uploads/abc")


def test_constructores_de_argumentos_respetan_la_lista_blanca() -> None:
    built = {
        c.FB_PHOTO: t.fb_photo_args("123", "texto", FILE),
        c.FB_VIDEO: t.fb_video_args("123", "texto", FILE),
        c.FB_REEL: t.fb_reel_args("123", "texto", FILE),
        c.IG_CREATE: t.ig_create_image_args("456", "texto", FILE),
        c.IG_PUBLISH: t.ig_publish_args("456", "CNT1", video=False),
    }
    for slug, args in built.items():
        t.check_arguments(slug, args)
    assert t.ig_create_reel_args("456", "x", FILE)["media_type"] == "REELS"
    t.check_arguments(c.IG_CREATE, t.ig_create_reel_args("456", "x", FILE))


def test_instagram_imagen_usa_image_file_nunca_url_publica() -> None:
    args = t.ig_create_image_args("456", "x", FILE)
    assert "image_file" in args and "image_url" not in args  # ADR-023
    assert "image_url" not in t.ALLOWED_ARGS[c.IG_CREATE]


def test_ninguna_herramienta_obsoleta_esta_permitida() -> None:
    assert not (c.DEPRECATED_TOOLS & set(t.ALLOWED_ARGS))
    for slug in c.DEPRECATED_TOOLS:
        with pytest.raises(UnsafeArgumentsError):
            t.check_arguments(slug, {})


def test_las_escrituras_estan_marcadas_como_tales() -> None:
    assert {c.FB_PHOTO, c.FB_VIDEO, c.FB_REEL, c.IG_CREATE, c.IG_PUBLISH} == t.WRITE_TOOLS
    assert not (t.WRITE_TOOLS & {c.FB_GET_POST, c.IG_GET_MEDIA, c.IG_LIMIT})


def test_ningun_argumento_admite_datos_de_clientes_ni_secretos() -> None:
    banned = {
        "phone",
        "telefono",
        "email",
        "correo",
        "nombre_cliente",
        "token",
        "api_key",
        "secret",
    }
    for allowed in t.ALLOWED_ARGS.values():
        assert not (allowed & banned)


def test_texto_final_con_etiquetas_normalizadas() -> None:
    assert t.compose_text("Hola", ("a", "#b", " ", "#")) == "Hola\n\n#a #b"
    assert t.compose_text(None, ()) == ""


def test_lectura_tolerante_de_respuestas() -> None:
    nested = {"data": {"response_data": {"post_id": "1_2", "id": "2"}}}
    assert t.find_str(nested, ("post_id", "id")) == "1_2"
    assert t.find_str({"id": 123}, ("id",)) == "123"
    assert t.find_str({"id": True}, ("id",)) is None
    assert t.find_str({}, ("id",)) is None


def test_la_version_por_defecto_tiene_forma_de_fecha_y_no_es_latest() -> None:
    from app.integrations.composio.accounts import VERSION

    assert VERSION.match(c.DEFAULT_TOOLKIT_VERSION)


def test_herramientas_de_lectura_de_scrapecreators_estan_permitidas_y_no_escriben() -> None:
    """ADR-025: lista blanca de argumentos (sin cursores) y ninguna va en ``WRITE_TOOLS``."""
    t.check_arguments(c.SC_IG_POSTS, {"handle": "ana", "trim": True})
    t.check_arguments(c.SC_FB_POSTS, {"url": "https://www.facebook.com/ana"})
    t.check_arguments(
        c.SC_TT_VIDEOS, {"handle": "ana", "trim": True, "region": "CO", "sort_by": "latest"}
    )
    for slug in (c.SC_IG_POSTS, c.SC_FB_POSTS, c.SC_TT_VIDEOS):
        assert slug not in t.WRITE_TOOLS
        with pytest.raises(UnsafeArgumentsError):
            t.check_arguments(slug, {"next_cursor": "abc"})
    with pytest.raises(UnsafeArgumentsError):
        t.check_arguments(c.SC_FB_POSTS, {"page_id": "1"})


def test_version_de_scrapecreators_se_fija_aunque_haya_otra_configurada() -> None:
    fixed = c.TOOLKIT_VERSIONS["SCRAPECREATORS_"]
    assert c.pinned_version_for(c.SC_IG_POSTS, c.DEFAULT_TOOLKIT_VERSION) == fixed
    assert c.pinned_version_for(c.SC_TT_VIDEOS, "20260101_01") == fixed
    # Facebook e Instagram no cambian.
    assert c.pinned_version_for(c.FB_GET_POST, "20260101_01") == "20260101_01"
