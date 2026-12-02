"""Proveedor: sin clave/conexión no hay llamadas de pago; versión fija, argumentos y topes."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from app.fuentes import provider as p
from app.fuentes.runtime import FuentesRuntime
from app.integrations.composio import constants as c
from app.integrations.composio.errors import (
    ComposioBalanceError,
    ComposioUnavailableError,
)
from tests.composio.fake_composio import API_KEY
from tests.fuentes.fakes import SC_ACCOUNT, FakeScrape, ig_item

IG_TOOL = c.SC_IG_POSTS


def _executes(fake: FakeScrape) -> list[Any]:
    return [r for r in fake.composio_requests() if "/tools/execute/" in r.url.path]


def test_sin_clave_no_hay_ninguna_llamada(fuentes: FuentesRuntime, composio: FakeScrape) -> None:
    found = asyncio.run(fuentes.reader.discover())
    assert found.estado == p.SIN_CLAVE_COMPOSIO
    assert composio.composio_requests() == []


def test_sin_scrapecreators_no_se_ejecuta_nada(ready: FuentesRuntime, composio: FakeScrape) -> None:
    composio.accounts = [a for a in composio.accounts if a["toolkit"]["slug"] != "scrapecreators"]
    assert asyncio.run(ready.reader.discover()).estado == p.FALTA_SCRAPECREATORS
    assert _executes(composio) == []


def test_estados_de_la_conexion(ready: FuentesRuntime, composio: FakeScrape) -> None:
    sc = next(a for a in composio.accounts if a["toolkit"]["slug"] == "scrapecreators")
    assert asyncio.run(ready.reader.discover()) == p.Discovery(p.OK, SC_ACCOUNT)
    sc["status"] = "EXPIRED"
    assert asyncio.run(ready.reader.discover()).estado == p.CONEXION_INACTIVA
    sc["status"] = "ACTIVE"
    composio.accounts.append({**sc, "id": "ca_sc_0002"})
    assert asyncio.run(ready.reader.discover()).estado == p.VARIAS_CONEXIONES


def test_lectura_con_version_fija_argumentos_de_la_lista_blanca_y_un_intento(
    ready: FuentesRuntime, composio: FakeScrape
) -> None:
    # El dueño fijó otra versión en composio.config: ScrapeCreators la ignora.
    ready.composio.settings.set_toolkit_version("20260101_01")
    composio.responses[IG_TOOL] = {"items": [ig_item("A1", ts=1_800_000_000)]}
    result = asyncio.run(ready.reader.list_posts(SC_ACCOUNT, "INSTAGRAM", "ana"))
    assert result.posts is not None and [x.id_origen for x in result.posts] == ["A1"]
    body = json.loads(_executes(composio)[0].content)
    assert body["version"] == c.TOOLKIT_VERSIONS["SCRAPECREATORS_"]
    assert body["arguments"] == {"handle": "ana", "trim": True}
    assert "next_cursor" not in body["arguments"]


def test_argumentos_de_facebook_y_tiktok(ready: FuentesRuntime, composio: FakeScrape) -> None:
    asyncio.run(ready.reader.list_posts(SC_ACCOUNT, "FACEBOOK", "https://www.facebook.com/ana.p"))
    asyncio.run(ready.reader.list_posts(SC_ACCOUNT, "TIKTOK", "ana"))
    assert composio.calls(c.SC_FB_POSTS) == [{"url": "https://www.facebook.com/ana.p"}]
    assert composio.calls(c.SC_TT_VIDEOS) == [
        {"handle": "ana", "trim": True, "region": "CO", "sort_by": "latest"}
    ]


def test_respuesta_de_mas_de_2_mb_es_aceptada(ready: FuentesRuntime, composio: FakeScrape) -> None:
    items = [ig_item(f"P{i}", ts=1_800_000_000, text="x" * 900) for i in range(50)]
    composio.responses[IG_TOOL] = {"items": items, "relleno": "y" * (3 * 1024 * 1024)}
    result = asyncio.run(ready.reader.list_posts(SC_ACCOUNT, "INSTAGRAM", "ana"))
    assert result.posts is not None and len(result.posts) == 50


def test_un_solo_intento_ante_un_fallo_temporal(
    ready: FuentesRuntime, composio: FakeScrape
) -> None:
    composio.fault(IG_TOOL, "status_before", status=503, times=3)
    with pytest.raises(ComposioUnavailableError):
        asyncio.run(ready.reader.list_posts(SC_ACCOUNT, "INSTAGRAM", "ana"))
    assert len([r for r in composio.composio_requests() if "/tools/execute/" in r.url.path]) == 1


def test_402_es_error_de_saldo(ready: FuentesRuntime, composio: FakeScrape) -> None:
    composio.fault(IG_TOOL, "status_before", status=402)
    with pytest.raises(ComposioBalanceError):
        asyncio.run(ready.reader.list_posts(SC_ACCOUNT, "INSTAGRAM", "ana"))


def test_la_clave_no_aparece_en_los_argumentos(ready: FuentesRuntime, composio: FakeScrape) -> None:
    asyncio.run(ready.reader.list_posts(SC_ACCOUNT, "INSTAGRAM", "ana"))
    assert API_KEY not in json.dumps(composio.calls(IG_TOOL))
