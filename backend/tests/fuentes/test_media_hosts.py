"""Hosts de CDN: forma exacta por red y trucos de sufijo."""

from __future__ import annotations

import pytest

from app.fuentes.media_hosts import is_allowed_media_host


@pytest.mark.parametrize(
    ("host", "red"),
    [
        ("scontent-bog1-1.cdninstagram.com", "INSTAGRAM"),
        ("instagram.fbog2-1.fna.fbcdn.net", "INSTAGRAM"),
        ("scontent.xx.fbcdn.net", "FACEBOOK"),
        ("video-bog1-1.xx.fbcdn.net", "FACEBOOK"),
        ("p16-sign.tiktokcdn.com", "TIKTOK"),
        ("v16m.tiktokcdn-us.com", "TIKTOK"),
        ("api16-normal-c-useast1a.tiktokv.com", "TIKTOK"),
        ("p16-sign-va.ibyteimg.com", "TIKTOK"),
    ],
)
def test_hosts_permitidos(host: str, red: str) -> None:
    assert is_allowed_media_host(host, red)


@pytest.mark.parametrize(
    ("host", "red"),
    [
        ("scontent.cdninstagram.com.evil.net", "INSTAGRAM"),
        ("evilfbcdn.net", "FACEBOOK"),
        ("evil-scontent.cdninstagram.com.attacker.io", "INSTAGRAM"),
        ("cdninstagram.com", "INSTAGRAM"),
        ("external.fbcdn.net", "FACEBOOK"),
        ("external-bog1-1.xx.fbcdn.net", "FACEBOOK"),
        ("www.tiktok.com", "TIKTOK"),
        ("video-bog1-1.xx.fbcdn.net", "INSTAGRAM"),
        ("scontent-bog1-1.cdninstagram.com", "TIKTOK"),
        ("127.0.0.1", "INSTAGRAM"),
        ("", "INSTAGRAM"),
    ],
)
def test_hosts_rechazados(host: str, red: str) -> None:
    assert not is_allowed_media_host(host, red)
