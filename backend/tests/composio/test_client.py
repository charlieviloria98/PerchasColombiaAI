"""``ComposioClient``: ejecución, errores, reintentos solo de lectura y la clave nunca expuesta."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import httpx
import pytest

from app.integrations.composio import constants as c
from app.integrations.composio.client import classify_tool_error
from app.integrations.composio.errors import (
    ComposioAccountError,
    ComposioAmbiguousError,
    ComposioBalanceError,
    ComposioNotConfiguredError,
    ComposioNotSentError,
    ComposioRateLimitedError,
    ComposioRejectedError,
    ComposioToolObsoleteError,
    ComposioUnavailableError,
    UnsafeArgumentsError,
)
from app.integrations.composio.runtime import ComposioRuntime
from tests.composio.fake_composio import API_KEY, FB_ACCOUNT, PAGE_ID, FakeComposio

WRITE = "FACEBOOK_CREATE_PHOTO_POST"
READ = "FACEBOOK_GET_POST"
ARGS_WRITE = {
    "page_id": PAGE_ID,
    "message": "hola",
    "photo": {"name": "a", "mimetype": "image/jpeg", "s3key": "k"},
}


def run(rt: ComposioRuntime, slug: str, args: dict[str, Any]) -> Any:
    async def go() -> Any:
        async with rt.open_client() as client:
            return await client.execute(slug, args, connected_account_id=FB_ACCOUNT)

    return asyncio.run(go())


def test_execute_envia_clave_version_y_cuenta_explicita(
    rt: ComposioRuntime, fake: FakeComposio
) -> None:
    result = run(rt, WRITE, ARGS_WRITE)
    assert result.log_id and result.data["post_id"]
    request = _execute_requests(fake)[0]
    assert request.url.path == f"/api/v3.1/tools/execute/{WRITE}"
    assert request.headers["x-api-key"] == API_KEY
    body = json.loads(request.content)
    assert body["connected_account_id"] == FB_ACCOUNT
    # Versión FIJADA por toolkit (2026-11-28), nunca "latest".
    assert body["version"] == c.TOOLKIT_VERSIONS["FACEBOOK_"]
    assert body["version"] != "latest"
    # Composio exige el user_id de la conexión (error 1811 sin él).
    assert body["user_id"] == "perchas-user"


def _execute_requests(fake: FakeComposio) -> list[httpx.Request]:
    return [r for r in fake.composio_requests() if "/tools/execute/" in r.url.path]


def test_version_fijada_por_toolkit() -> None:
    assert (
        c.pinned_version_for("INSTAGRAM_GET_IG_MEDIA", c.DEFAULT_TOOLKIT_VERSION)
        == (c.TOOLKIT_VERSIONS["INSTAGRAM_"])
    )
    assert (
        c.pinned_version_for("FACEBOOK_GET_POST", c.DEFAULT_TOOLKIT_VERSION)
        == (c.TOOLKIT_VERSIONS["FACEBOOK_"])
    )
    assert c.pinned_version_for("FACEBOOK_GET_POST", "20260101_01") == "20260101_01"


def test_version_del_toolkit_configurable(rt: ComposioRuntime, fake: FakeComposio) -> None:
    rt.settings.set_toolkit_version("20260101_01")
    run(rt, WRITE, ARGS_WRITE)
    assert json.loads(_execute_requests(fake)[0].content)["version"] == "20260101_01"
    with pytest.raises(ValueError):
        rt.settings.set_toolkit_version("latest")


def test_http_200_con_successful_false_no_es_exito(rt: ComposioRuntime, fake: FakeComposio) -> None:
    fake.fault(WRITE, "fail200", error="Invalid parameter: message")
    with pytest.raises(ComposioRejectedError):
        run(rt, WRITE, ARGS_WRITE)
    assert fake.count(WRITE) == 0


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("OAuthException (#190) Error validating access token", ComposioAccountError),
        ("User request limit reached (#4)", ComposioRateLimitedError),
        ("Service temporarily unavailable, try again", ComposioAmbiguousError),
        ("Invalid parameter", ComposioRejectedError),
    ],
)
def test_clasificacion_de_errores_con_200(text: str, expected: type[Exception]) -> None:
    assert isinstance(classify_tool_error(text), expected)


@pytest.mark.parametrize("status", [401, 403, 422])
def test_cuenta_desconectada(rt: ComposioRuntime, fake: FakeComposio, status: int) -> None:
    fake.fault(WRITE, "status_before", status=status)
    with pytest.raises(ComposioAccountError):
        run(rt, WRITE, ARGS_WRITE)


def test_402_saldo_y_410_obsoleta(rt: ComposioRuntime, fake: FakeComposio) -> None:
    fake.fault(WRITE, "status_before", status=402)
    with pytest.raises(ComposioBalanceError):
        run(rt, WRITE, ARGS_WRITE)
    fake.fault(WRITE, "status_before", status=410)
    with pytest.raises(ComposioToolObsoleteError):
        run(rt, WRITE, ARGS_WRITE)


def test_429_respeta_retry_after(rt: ComposioRuntime, fake: FakeComposio) -> None:
    fake.fault(WRITE, "status_before", status=429, headers={"Retry-After": "37"})
    with pytest.raises(ComposioRateLimitedError) as info:
        run(rt, WRITE, ARGS_WRITE)
    assert info.value.retry_after_seconds == 37
    assert len(_execute_requests(fake)) == 1  # una escritura NUNCA se reintenta


@pytest.mark.parametrize("status", [408, 500, 502, 503])
def test_408_y_5xx_en_escritura_son_ambiguos_sin_reintento(
    rt: ComposioRuntime, fake: FakeComposio, status: int
) -> None:
    fake.fault(WRITE, "status_after", status=status)
    with pytest.raises(ComposioAmbiguousError):
        run(rt, WRITE, ARGS_WRITE)
    assert len(_execute_requests(fake)) == 1
    assert fake.count(WRITE) == 1


def test_timeout_en_escritura_es_ambiguo_y_conexion_fallida_no_enviada(
    rt: ComposioRuntime, fake: FakeComposio
) -> None:
    fake.fault(WRITE, "timeout_after")
    with pytest.raises(ComposioAmbiguousError):
        run(rt, WRITE, ARGS_WRITE)
    fake.fault(WRITE, "connect_error")
    with pytest.raises(ComposioNotSentError):
        run(rt, WRITE, ARGS_WRITE)


def test_respuesta_ilegible_en_escritura_es_ambigua(
    rt: ComposioRuntime, fake: FakeComposio
) -> None:
    fake.fault(WRITE, "garbled_after")
    with pytest.raises(ComposioAmbiguousError):
        run(rt, WRITE, ARGS_WRITE)


def test_lecturas_si_se_reintentan_con_espera(
    rt: ComposioRuntime, fake: FakeComposio, sleeps: list[float]
) -> None:
    result = run(rt, WRITE, ARGS_WRITE)
    post_id = result.data["post_id"]
    fake.fault(READ, "status_before", status=503, times=2)
    got = run(rt, READ, {"post_id": post_id, "fields": "id,permalink_url"})
    assert got.data["permalink_url"]
    assert len([r for r in fake.composio_requests() if READ in str(r.url)]) == 3
    assert len(sleeps) == 2


def test_lectura_agotada_es_no_disponible(rt: ComposioRuntime, fake: FakeComposio) -> None:
    fake.fault(READ, "status_before", status=503, times=10)
    with pytest.raises(ComposioUnavailableError):
        run(rt, READ, {"post_id": "x_y"})


def test_argumentos_no_permitidos_y_herramientas_obsoletas(
    rt: ComposioRuntime, fake: FakeComposio
) -> None:
    with pytest.raises(UnsafeArgumentsError):
        run(rt, WRITE, {**ARGS_WRITE, "telefono_cliente": "3001234567"})
    with pytest.raises(UnsafeArgumentsError):
        run(rt, "INSTAGRAM_CREATE_POST", {"caption": "x"})
    with pytest.raises(UnsafeArgumentsError):
        run(
            rt,
            WRITE,
            {**ARGS_WRITE, "photo": {"name": "a", "mimetype": "x", "s3key": "k", "extra": "y"}},
        )
    assert fake.composio_requests() == []  # nada salió


def test_sin_clave_no_se_hace_ninguna_peticion(
    fake: FakeComposio, clock: Any, session_factory: Any, sleeps: list[float], paused: list[Any]
) -> None:
    from tests.composio.conftest import make_runtime

    runtime = make_runtime(
        fake, clock, session_factory, sleeps=sleeps, paused=paused, media=None, key=None
    )
    with pytest.raises(ComposioNotConfiguredError):
        run(runtime, WRITE, ARGS_WRITE)
    assert fake.requests == []


def test_la_clave_nunca_aparece_en_errores_ni_logs(
    rt: ComposioRuntime, fake: FakeComposio, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    texts: list[str] = []
    for kind, status in (("status_before", 401), ("status_after", 502), ("timeout_after", 0)):
        fake.fault(WRITE, kind, status=status)  # type: ignore[arg-type]
        try:
            run(rt, WRITE, ARGS_WRITE)
        except Exception as exc:
            texts += [str(exc), repr(exc), str(exc.__cause__), repr(exc.__cause__)]
    fake.fault(WRITE, "fail200", error=f"token {API_KEY} invalido")
    with pytest.raises(ComposioRejectedError) as info:
        run(rt, WRITE, ARGS_WRITE)
    texts += [str(info.value), str(info.value.detail)]
    assert all(API_KEY not in text for text in texts)
    assert API_KEY not in caplog.text


def test_lectura_de_cuentas_conectadas(rt: ComposioRuntime) -> None:
    async def go() -> Any:
        async with rt.open_client() as client:
            return await client.list_connected_accounts()

    accounts = asyncio.run(go())
    assert {a.toolkit for a in accounts} == {"facebook", "instagram", "tiktok"}
    assert all(a.active for a in accounts)


def test_subida_de_archivo_sin_la_clave_y_con_objeto_de_archivo(
    rt: ComposioRuntime, fake: FakeComposio
) -> None:
    async def go() -> dict[str, str]:
        async with rt.open_client() as client:
            return await client.upload_file(
                toolkit_slug="instagram",
                tool_slug="INSTAGRAM_POST_IG_USER_MEDIA",
                filename="perchas-abc.jpg",
                mimetype="image/jpeg",
                content=b"\xff\xd8\xff\xe0imagen",
            )

    file_obj = asyncio.run(go())
    assert set(file_obj) == {"name", "mimetype", "s3key"}
    assert len(fake.uploads) == 1
    put = fake.uploads[0]
    assert put.method == "PUT" and put.url.host == "perchas-bucket.s3.amazonaws.com"
    assert "x-api-key" not in put.headers  # la clave NUNCA va al almacenamiento
    assert API_KEY not in str(put.url) and API_KEY.encode() not in put.content


def test_httpx_error_generico_es_ambiguo(
    rt: ComposioRuntime, fake: FakeComposio, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(_: httpx.Request) -> httpx.Response:
        raise httpx.RemoteProtocolError("corte a mitad")

    monkeypatch.setattr(fake, "handle", boom)
    with pytest.raises(ComposioAmbiguousError):
        run(rt, WRITE, ARGS_WRITE)


def test_topes_opcionales_del_cliente_por_defecto_conservan_lo_actual(
    rt: ComposioRuntime, fake: FakeComposio, sleeps: list[float]
) -> None:
    """Sin argumentos nuevos, una lectura con fallo transitorio se reintenta 3 veces."""
    fake.fault(READ, "status_before", status=503, times=2)
    fake.posts["1_2"] = {"id": "1_2", "permalink_url": "https://www.facebook.com/1_2"}

    async def go() -> Any:
        async with rt.open_client() as client:
            return await client.execute(READ, {"post_id": "1_2"}, connected_account_id=FB_ACCOUNT)

    assert asyncio.run(go()).data["id"] == "1_2"
    assert len(sleeps) == 2


def test_read_attempts_uno_no_reintenta_la_lectura(
    rt: ComposioRuntime, fake: FakeComposio, sleeps: list[float]
) -> None:
    fake.fault(READ, "status_before", status=503, times=2)

    async def go() -> Any:
        async with rt.open_client(read_attempts=1) as client:
            return await client.execute(READ, {"post_id": "1_2"}, connected_account_id=FB_ACCOUNT)

    with pytest.raises(ComposioUnavailableError):
        asyncio.run(go())
    assert sleeps == []
    assert len(_execute_requests(fake)) == 1
