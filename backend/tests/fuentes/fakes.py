"""Dobles de prueba de Fuentes autorizadas: ScrapeCreators sobre FakeComposio y un CDN falso."""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from typing import Any

import httpx
from PIL import Image

from app.core.http import SafeHttpClient
from app.fuentes.constants import CDN_SUFFIXES
from tests.composio.fake_composio import FakeComposio, _account

SC_ACCOUNT = "ca_sc_0001"
CDN_HOST = "scontent-bog1-1.cdninstagram.com"
PUBLIC_IP = "104.18.0.7"


def make_jpeg(color: int = 40) -> bytes:
    image = Image.new("RGB", (1200, 1000), (200, color, color))
    for x in range(0, 1200, 40):
        for y in range(0, 1000, 40):
            image.paste((x % 255, (y + color) % 255, (x + y) % 255), (x, y, x + 20, y + 20))
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=88)
    return buffer.getvalue()


def ig_item(code: str, *, ts: int, text: str = "Nueva gorra", color: int = 40) -> dict[str, Any]:
    return {
        "code": code,
        "taken_at": ts,
        "media_type": 1,
        "image_versions2": {"candidates": [{"url": f"https://{CDN_HOST}/v/{code}.jpg?c={color}"}]},
        "caption": {"text": text},
    }


@dataclass
class FakeScrape(FakeComposio):
    """``FakeComposio`` + las 3 lecturas de ScrapeCreators (respuesta fija por herramienta)."""

    responses: dict[str, dict[str, Any]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        super().__post_init__()
        self.accounts.append(_account(SC_ACCOUNT, "scrapecreators", "ACTIVE"))

    def _run(self, slug: str, args: dict[str, Any], account: str) -> dict[str, Any]:
        if slug.startswith("SCRAPECREATORS_"):
            return self.responses.get(slug, {"items": []})
        return super()._run(slug, args, account)


@dataclass
class FakeCdn:
    """CDN falso: sirve bytes por ruta (``path -> (status, bytes)``)."""

    files: dict[str, tuple[int, bytes]] = field(default_factory=dict)
    requests: list[httpx.Request] = field(default_factory=list)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        status, body = self.files.get(request.url.path, (404, b""))
        return httpx.Response(status, content=body, headers={"content-type": "image/jpeg"})

    def client(self) -> SafeHttpClient:
        return SafeHttpClient(
            (),
            allowed_host_suffixes=CDN_SUFFIXES,
            resolver=lambda _h, _p: [PUBLIC_IP],
            transport=httpx.MockTransport(self.handle),
        )
