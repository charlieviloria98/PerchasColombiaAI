"""Parsers: imagen, video y carrusel por red, forma desconocida e id malicioso."""

from __future__ import annotations

from typing import Any

from app.fuentes.parsers import parse_posts

IMG = "https://scontent-bog1-1.cdninstagram.com/v/a.jpg"
VID = "https://scontent-bog1-1.cdninstagram.com/v/a.mp4"


def test_instagram_imagen_video_y_carrusel() -> None:
    data: dict[str, Any] = {
        "items": [
            {
                "code": "Aimg",
                "taken_at": 1_800_000_000,
                "image_versions2": {"candidates": [{"url": IMG}]},
                "caption": {"text": "  Hola  "},
            },
            {"code": "Avid", "taken_at": 1_800_000_100, "video_versions": [{"url": VID}]},
            {
                "code": "Acar",
                "carousel_media": [
                    {"image_versions2": {"candidates": [{"url": IMG}]}},
                    {"video_versions": [{"url": VID}]},
                ],
            },
        ]
    }
    posts = parse_posts("INSTAGRAM", data)
    assert posts is not None
    by_id = {p.id_origen: p for p in posts}
    assert by_id["Aimg"].tipo == "IMAGEN" and by_id["Aimg"].texto == "Hola"
    assert by_id["Aimg"].fecha is not None
    assert by_id["Avid"].tipo == "VIDEO" and by_id["Avid"].media[0].kind == "video"
    assert by_id["Acar"].tipo == "CARRUSEL" and len(by_id["Acar"].media) == 2


def test_facebook_imagen_y_video() -> None:
    data = {
        "posts": [
            {"id": "123_1", "text": "Hola", "image": {"uri": IMG}, "creation_time": 1_800_000_000},
            {"post_id": "123_2", "message": "Video", "hd_url": VID},
        ]
    }
    posts = parse_posts("FACEBOOK", data)
    assert posts is not None
    assert [p.tipo for p in posts] == ["IMAGEN", "VIDEO"]


def test_tiktok_prefiere_play_addr_sin_marca_de_agua() -> None:
    clean = "https://v16m.tiktokcdn.com/clean.mp4"
    marked = "https://v16m.tiktokcdn.com/marked.mp4"
    data = {
        "aweme_list": [
            {
                "aweme_id": "7000000001",
                "desc": "x",
                "create_time": 1_800_000_000,
                "video": {
                    "download_addr": {"url_list": [marked]},
                    "play_addr": {"url_list": [clean]},
                },
            }
        ]
    }
    posts = parse_posts("TIKTOK", data)
    assert posts is not None and posts[0].media[0].url == clean


def test_forma_desconocida_devuelve_none() -> None:
    assert parse_posts("INSTAGRAM", {"algo": "raro"}) is None
    assert parse_posts("INSTAGRAM", {"items": [{"nada": 1}]}) is None
    assert parse_posts("OTRA", {"items": []}) is None


def test_lista_vacia_es_valida() -> None:
    assert parse_posts("INSTAGRAM", {"items": []}) == [] or parse_posts("INSTAGRAM", {}) == []


def test_id_malicioso_y_urls_no_https_se_omiten() -> None:
    data = {
        "items": [
            {"code": "../../etc/passwd", "image_versions2": {"candidates": [{"url": IMG}]}},
            {"code": "ok1", "image_versions2": {"candidates": [{"url": "http://x.com/a.jpg"}]}},
            {"code": "ok2", "image_versions2": {"candidates": [{"url": IMG}]}},
        ]
    }
    posts = parse_posts("INSTAGRAM", data)
    assert posts is not None and [p.id_origen for p in posts] == ["ok2"]
