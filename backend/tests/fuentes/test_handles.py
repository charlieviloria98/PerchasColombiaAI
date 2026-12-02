"""Normalización de la cuenta por red: formatos válidos y rechazos. Nunca se abre el enlace."""

from __future__ import annotations

import pytest

from app.fuentes.handles import InvalidAccountError, display_account, normalize_account


@pytest.mark.parametrize(
    ("red", "raw", "expected"),
    [
        ("INSTAGRAM", "@Ana.Gomez", "ana.gomez"),
        ("INSTAGRAM", "ana_g", "ana_g"),
        ("INSTAGRAM", "https://www.instagram.com/Ana.Gomez/", "ana.gomez"),
        ("TIKTOK", "@Ana_G", "ana_g"),
        ("TIKTOK", "https://www.tiktok.com/@ana_g", "ana_g"),
        (
            "FACEBOOK",
            "https://www.facebook.com/Perchas.Colombia",
            "https://www.facebook.com/perchas.colombia",
        ),
        (
            "FACEBOOK",
            "facebook.com/perchas-colombia-123",
            "https://www.facebook.com/perchas-colombia-123",
        ),
        (
            "FACEBOOK",
            "https://m.facebook.com/profile.php?id=100012345678",
            "https://www.facebook.com/profile.php?id=100012345678",
        ),
    ],
)
def test_formatos_validos(red: str, raw: str, expected: str) -> None:
    assert normalize_account(red, raw) == expected


@pytest.mark.parametrize(
    ("red", "raw"),
    [
        ("INSTAGRAM", "https://user:pass@www.instagram.com/ana"),
        ("INSTAGRAM", "https://evil.com/ana"),
        ("INSTAGRAM", "https://www.instagram.com/p/ABC123/"),
        ("INSTAGRAM", "https://www.instagram.com/reel/ABC123/"),
        ("INSTAGRAM", "https://www.instagram.com/ana?hl=es"),
        ("INSTAGRAM", "ana gomez"),
        ("INSTAGRAM", "ana\x00"),
        ("INSTAGRAM", "ana‮"),
        ("INSTAGRAM", "a" * 201),
        ("INSTAGRAM", "explore"),
        ("INSTAGRAM", ""),
        ("TIKTOK", "https://www.tiktok.com/video/123"),
        ("TIKTOK", "https://www.tiktok.com.evil.net/@ana"),
        ("TIKTOK", "a"),
        ("FACEBOOK", "https://www.facebook.com/groups/123"),
        ("FACEBOOK", "https://www.facebook.com/watch/?v=1"),
        ("FACEBOOK", "https://www.facebook.com/ana.page?ref=x"),
        ("FACEBOOK", "https://www.facebook.com/profile.php?id=12&x=1"),
        ("FACEBOOK", "https://www.facebook.com:8443/ana.page"),
        ("FACEBOOK", "https://facebook.com.evil.net/ana.page"),
        ("FACEBOOK", "https://user@www.facebook.com/ana.page"),
        ("FACEBOOK", "https://www.facebook.com/ana.page#frag"),
        ("FACEBOOK", "https://www.facebook.com/ana.page/posts/1"),
        ("OTRA", "ana"),
    ],
)
def test_formatos_rechazados(red: str, raw: str) -> None:
    with pytest.raises(InvalidAccountError):
        normalize_account(red, raw)


def test_display_account() -> None:
    assert display_account("INSTAGRAM", "ana") == "@ana"
    assert display_account("FACEBOOK", "https://www.facebook.com/ana.page") == "ana.page"
