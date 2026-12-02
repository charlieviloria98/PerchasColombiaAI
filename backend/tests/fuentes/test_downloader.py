"""Descargas: hosts, esquema, IP, redirecciones, topes y sin credenciales ni URL en logs."""

from __future__ import annotations

import logging
from pathlib import Path

import httpx
import pytest

from app.core.http import SafeHttpClient
from app.fuentes import constants as k
from app.fuentes.downloader import DownloadError, MediaDownloader
from app.media.workdir import WorkDir
from tests.fuentes.fakes import CDN_HOST, PUBLIC_IP, FakeCdn, make_jpeg

URL = f"https://{CDN_HOST}/v/a.jpg?token=SECRETO-DE-LA-URL"


def _downloader(tmp_path: Path, cdn: FakeCdn, resolver: object = None) -> MediaDownloader:
    def factory() -> SafeHttpClient:
        return SafeHttpClient(
            (),
            allowed_host_suffixes=k.CDN_SUFFIXES,
            resolver=resolver or (lambda _h, _p: [PUBLIC_IP]),  # type: ignore[arg-type]
            transport=httpx.MockTransport(cdn.handle),
            max_redirects=k.DOWNLOAD_MAX_REDIRECTS,
        )

    return MediaDownloader(WorkDir(tmp_path / "w"), factory)


def test_descarga_correcta_nombre_uuid_y_huella(tmp_path: Path) -> None:
    cdn = FakeCdn({"/v/a.jpg": (200, make_jpeg())})
    file = _downloader(tmp_path, cdn).download(URL, "INSTAGRAM", "image")
    assert file.path.exists() and file.path.suffix == ".jpg" and file.is_image
    assert len(file.sha256) == 64
    sent = cdn.requests[0]
    assert "authorization" not in sent.headers and "cookie" not in sent.headers
    assert set(sent.headers) >= {"accept", "user-agent"}


@pytest.mark.parametrize(
    "url",
    [
        "https://scontent.cdninstagram.com.evil.net/a.jpg",
        "https://evilfbcdn.net/a.jpg",
        "https://127.0.0.1/a.jpg",
        "http://scontent-bog1-1.cdninstagram.com/a.jpg",
        "https://scontent-bog1-1.cdninstagram.com:8443/a.jpg",
        "https://u:p@scontent-bog1-1.cdninstagram.com/a.jpg",
    ],
)
def test_urls_no_permitidas(tmp_path: Path, url: str) -> None:
    cdn = FakeCdn({"/a.jpg": (200, make_jpeg())})
    with pytest.raises(DownloadError):
        _downloader(tmp_path, cdn).download(url, "INSTAGRAM", "image")
    assert cdn.requests == []


def test_ip_privada_tras_resolver_se_bloquea(tmp_path: Path) -> None:
    cdn = FakeCdn({"/v/a.jpg": (200, make_jpeg())})
    downloader = _downloader(tmp_path, cdn, resolver=lambda _h, _p: ["10.0.0.5"])
    with pytest.raises(DownloadError) as exc:
        downloader.download(URL, "INSTAGRAM", "image")
    assert exc.value.codigo == "descarga_bloqueada" and cdn.requests == []


def test_redireccion_fuera_de_la_lista_se_bloquea(tmp_path: Path) -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "https://evil.example.com/a.jpg"})

    def factory() -> SafeHttpClient:
        return SafeHttpClient(
            (),
            allowed_host_suffixes=k.CDN_SUFFIXES,
            resolver=lambda _h, _p: [PUBLIC_IP],
            transport=httpx.MockTransport(handle),
            max_redirects=2,
        )

    with pytest.raises(DownloadError) as exc:
        MediaDownloader(WorkDir(tmp_path / "w"), factory).download(URL, "INSTAGRAM", "image")
    assert exc.value.codigo == "descarga_bloqueada"


def test_tope_de_tamano_por_content_length_y_por_flujo(tmp_path: Path) -> None:
    big = b"\xff\xd8\xff" + b"0" * (k.MAX_IMAGE_BYTES + 10)
    cdn = FakeCdn({"/v/a.jpg": (200, big)})
    with pytest.raises(DownloadError) as exc:
        _downloader(tmp_path, cdn).download(URL, "INSTAGRAM", "image")
    assert exc.value.codigo == "demasiado_grande"


def test_formato_no_permitido_y_vacio(tmp_path: Path) -> None:
    cdn = FakeCdn({"/v/a.jpg": (200, b"<html>no es imagen</html>"), "/v/b.jpg": (200, b"")})
    downloader = _downloader(tmp_path, cdn)
    with pytest.raises(DownloadError) as first:
        downloader.download(URL, "INSTAGRAM", "image")
    assert first.value.codigo == "formato_no_permitido"
    with pytest.raises(DownloadError) as second:
        downloader.download(f"https://{CDN_HOST}/v/b.jpg", "INSTAGRAM", "image")
    assert second.value.codigo == "vacio"


@pytest.mark.parametrize("status", [403, 410])
def test_url_caducada_se_puede_reintentar(tmp_path: Path, status: int) -> None:
    cdn = FakeCdn({"/v/a.jpg": (status, b"")})
    with pytest.raises(DownloadError) as exc:
        _downloader(tmp_path, cdn).download(URL, "INSTAGRAM", "image")
    assert exc.value.retryable


def test_la_url_no_aparece_en_los_logs(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    # httpx/httpcore ya están en WARNING por ``core.logging.NOISY_LOGGERS``: aquí se mide el módulo.
    caplog.set_level(logging.DEBUG, logger="app.fuentes")
    caplog.set_level(logging.WARNING, logger="httpx")
    cdn = FakeCdn({"/v/a.jpg": (403, b"")})
    with pytest.raises(DownloadError):
        _downloader(tmp_path, cdn).download(URL, "INSTAGRAM", "image")
    with pytest.raises(DownloadError):
        _downloader(tmp_path, cdn).download(
            "https://evil.net/a.jpg?token=SECRETO-DE-LA-URL", "INSTAGRAM", "image"
        )
    assert "SECRETO-DE-LA-URL" not in caplog.text
