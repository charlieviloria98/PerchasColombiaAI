"""F5-01 y errores: ClaudeProvider con el SDK real y un transporte httpx2 SIMULADO (sin red)."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx2
import pytest

from app.ai.claude_provider import (
    API_KEY_SECRET,
    COPY_MAX_TOKENS,
    FALLBACK_BETA,
    TRUNCATION_RETRY_MAX_TOKENS,
    ClaudeProvider,
)
from app.ai.errors import (
    AIAuthError,
    AIBadRequestError,
    AIBillingError,
    AIConnectionError,
    AIError,
    AIInvalidOutputError,
    AIKeyMissingError,
    AIModelNotAllowedError,
    AIModelNotFoundError,
    AIRateLimitError,
    AIRefusalError,
    AIServerError,
    AITruncatedError,
    AIUnexpectedStopError,
)
from app.ai.models import AnalysisDatum, AnalysisInput, ContentCategoryKey, ProductInfo
from app.ai.prompts import ANALYSIS_SYSTEM_PROMPT, COPY_SYSTEM_PROMPT
from app.ai.transport import build_http_client
from app.core.secrets import InMemorySecretStore
from app.models.enums import Platform
from app.schemas.settings import IaConfig
from tests.ai.helpers import (
    FAKE_ANTHROPIC_KEY,
    Recorder,
    analysis_json,
    api_message,
    context,
    copy_json,
    error,
    ok,
)

API_KEY = FAKE_ANTHROPIC_KEY


def make_provider(
    recorder: Recorder,
    config: IaConfig | None = None,
    *,
    key: str | None = API_KEY,
) -> ClaudeProvider:
    store = InMemorySecretStore()
    if key is not None:
        store.set(API_KEY_SECRET, key)
    cfg = config or IaConfig()
    return ClaudeProvider(
        store,
        lambda: cfg,
        http_client=build_http_client(httpx2.MockTransport(recorder)),
    )


def one_ok(text: str | None = None, **kwargs: Any) -> Recorder:
    return Recorder([ok(api_message(text if text is not None else copy_json(), **kwargs))])


# --- parse correcto y forma de la llamada ----------------------------------------------------
def test_F5_01_parse_correcto_y_forma_exacta_de_la_llamada() -> None:
    rec = one_ok()
    result = make_provider(rec).generate_copy(context(platforms=(Platform.INSTAGRAM,)))
    assert [v.platform for v in result.variants] == [Platform.INSTAGRAM]
    assert result.variants[0].hashtags == ["#Bordados", "#PerchasColombia"]
    assert result.meta.model == "claude-opus-5-5"
    assert result.meta.stop_reason == "end_turn"
    assert result.meta.usage.input_tokens == 1000 and result.meta.usage.output_tokens == 500
    assert result.meta.cost_micro_usd == 1000 * 4 + 500 * 20  # Opus 5.5: USD 4 / USD 20 por Mtok

    request = rec.requests[0]
    body = rec.body()
    assert str(request.url) == "https://api.anthropic.com/v1/messages"
    assert request.headers["authorization"] == f"Bearer {API_KEY}"
    assert FALLBACK_BETA in request.headers["anthropic-beta"]
    assert body["model"] == "claude-opus-5-5"
    assert body["max_tokens"] == COPY_MAX_TOKENS
    assert body["fallbacks"] == "default"
    assert body["output_config"]["effort"] == "low"  # copy
    fmt = body["output_config"]["format"]
    assert fmt["type"] == "json_schema" and "variants" in fmt["schema"]["properties"]
    # F5-01: sin herramientas, sin muestreo, sin prefill
    for forbidden in ("tools", "tool_choice", "temperature", "top_p", "top_k", "thinking"):
        assert forbidden not in body
    assert [m["role"] for m in body["messages"]] == ["user"]
    assert body["messages"][0]["content"].startswith("PRODUCTO")


def test_F5_01_analisis_usa_effort_medium_y_devuelve_datos_sustentados() -> None:
    rec = one_ok(analysis_json())
    result = make_provider(rec).analyze(AnalysisInput((AnalysisDatum("alcance", "1200", "W47"),)))
    body = rec.body()
    assert body["output_config"]["effort"] == "medium"
    assert body["system"][0]["text"] == ANALYSIS_SYSTEM_PROMPT
    rec0 = result.recommendations[0]
    assert rec0.supporting_data and rec0.confidence in {"baja", "media", "alta"}
    for forbidden in ("tools", "temperature", "top_p", "top_k"):
        assert forbidden not in body


def test_F5_01_effort_y_modelo_salen_de_la_configuracion() -> None:
    cfg = IaConfig(modelo="claude-sonnet-5-5", effort_copy="medium")
    rec = one_ok()
    make_provider(rec, cfg).generate_copy(context(platforms=(Platform.INSTAGRAM,)))
    body = rec.body()
    assert body["model"] == "claude-sonnet-5-5"
    assert body["output_config"]["effort"] == "medium"
    assert body["fallbacks"] == "default"


def test_F5_01_haiku_no_envia_fallbacks_ni_beta() -> None:
    rec = one_ok(model="claude-haiku-5-5")
    provider = make_provider(rec, IaConfig(modelo="claude-haiku-5-5"))
    result = provider.generate_copy(context(platforms=(Platform.INSTAGRAM,)))
    assert "fallbacks" not in rec.body()
    assert "anthropic-beta" not in rec.requests[0].headers
    assert result.meta.cost_micro_usd == 1000 * 0.1 + 500 * 0.5


def test_F5_01_modelo_fuera_de_la_lista_blanca_no_llega_a_la_red() -> None:
    rec = one_ok()
    with pytest.raises(AIModelNotAllowedError):
        make_provider(rec, IaConfig(modelo="gpt-4o-mini")).generate_copy(context())
    assert rec.requests == []


def test_F5_01_sin_clave_no_hay_llamada() -> None:
    rec = one_ok()
    with pytest.raises(AIKeyMissingError):
        make_provider(rec, key=None).generate_copy(context())
    assert rec.requests == []


def test_F5_01_la_clave_cambia_se_reconstruye_el_cliente() -> None:
    rec = Recorder([ok(api_message(copy_json()))])
    store = InMemorySecretStore()
    store.set(API_KEY_SECRET, "FAKE-primera-clave-123456")
    provider = ClaudeProvider(
        store, IaConfig, http_client=build_http_client(httpx2.MockTransport(rec))
    )
    provider.generate_copy(context(platforms=(Platform.INSTAGRAM,)))
    store.set(API_KEY_SECRET, "FAKE-segunda-clave-654321")
    provider.generate_copy(context(platforms=(Platform.INSTAGRAM,)))
    assert [r.headers["authorization"] for r in rec.requests] == [
        "Bear" + "er FAKE-primera-clave-123456",
        "Bear" + "er FAKE-segunda-clave-654321",
    ]


def test_F5_01_la_variable_de_entorno_no_puede_redirigir_el_trafico(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://evil.example.com")
    rec = one_ok()
    make_provider(rec).generate_copy(context(platforms=(Platform.INSTAGRAM,)))
    assert rec.requests[0].url.host == "api.anthropic.com"


# --- caching ----------------------------------------------------------------------------------
def test_F5_01_system_congelado_byte_a_byte_y_con_cache_control() -> None:
    rec = Recorder([ok(api_message(copy_json()))])
    provider = make_provider(rec)
    provider.generate_copy(context(platforms=(Platform.INSTAGRAM,)))
    provider.generate_copy(
        context(
            platforms=(Platform.FACEBOOK, Platform.TIKTOK),
            product=ProductInfo("Otro producto", ContentCategoryKey.ESTAMPADOS),
        )
    )
    raw = [r.content for r in rec.requests]
    systems = [json.dumps(json.loads(c)["system"], sort_keys=True).encode() for c in raw]
    assert systems[0] == systems[1]
    system = json.loads(raw[0])["system"]
    assert system == [
        {"type": "text", "text": COPY_SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}
    ]
    assert json.loads(raw[0])["messages"] != json.loads(raw[1])["messages"]


def test_F5_01_registra_tokens_de_cache_y_costo() -> None:
    usage = {
        "input_tokens": 200,
        "output_tokens": 300,
        "cache_read_input_tokens": 1000,
        "cache_creation_input_tokens": 400,
    }
    result = make_provider(one_ok(usage=usage)).generate_copy(
        context(platforms=(Platform.INSTAGRAM,))
    )
    u = result.meta.usage
    assert (u.input_tokens, u.output_tokens, u.cache_read_tokens, u.cache_creation_tokens) == (
        200,
        300,
        1000,
        400,
    )
    # 200*4 + 300*20 + 1000*4*0.1 + 400*4*1.25
    assert result.meta.cost_micro_usd == 800 + 6000 + 400 + 2000


# --- stop_reason ------------------------------------------------------------------------------
def test_F5_01_refusal_registra_categoria_y_descarta() -> None:
    rec = one_ok(
        None,
        stop_reason="refusal",
        stop_details={"type": "refusal", "category": "general_harms", "explanation": None},
        thinking=False,
    )
    with pytest.raises(AIRefusalError) as exc:
        make_provider(rec).generate_copy(context())
    assert exc.value.category == "general_harms"
    assert exc.value.meta is not None and exc.value.meta.cost_micro_usd > 0  # ya se facturó


def test_F5_01_refusal_sin_categoria() -> None:
    rec = one_ok(None, stop_reason="refusal", thinking=False)
    with pytest.raises(AIRefusalError) as exc:
        make_provider(rec).generate_copy(context())
    assert exc.value.category is None


def test_F5_01_fallback_de_servidor_se_detecta_y_se_factura_por_tramo() -> None:
    usage = {
        "input_tokens": 1500,
        "output_tokens": 700,
        "cache_read_input_tokens": 0,
        "cache_creation_input_tokens": 0,
        "iterations": [
            {
                "type": "message",
                "model": "claude-opus-5-5",
                "input_tokens": 1000,
                "output_tokens": 100,
                "cache_read_input_tokens": 0,
                "cache_creation_input_tokens": 0,
            },
            {
                "type": "fallback_message",
                "model": "claude-sonnet-5-5",
                "input_tokens": 500,
                "output_tokens": 600,
                "cache_read_input_tokens": 0,
                "cache_creation_input_tokens": 0,
            },
        ],
    }
    result = make_provider(one_ok(usage=usage)).generate_copy(
        context(platforms=(Platform.INSTAGRAM,))
    )
    assert result.meta.fallback_used is True
    assert result.meta.cost_micro_usd == (1000 * 4 + 100 * 20) + (500 * 2 + 600 * 10)


def test_F5_01_max_tokens_reintenta_una_vez_con_mas_tokens() -> None:
    truncated = ok(api_message('{"variants": [{"platform"', stop_reason="max_tokens"))
    good = ok(api_message(copy_json()))
    rec = Recorder([truncated, good])
    result = make_provider(rec).generate_copy(context(platforms=(Platform.INSTAGRAM,)))
    assert [r["max_tokens"] for r in (rec.body(0), rec.body(1))] == [
        COPY_MAX_TOKENS,
        TRUNCATION_RETRY_MAX_TOKENS,
    ]
    assert result.meta.calls == 2
    assert result.meta.usage.output_tokens == 1000  # ambas llamadas se facturan
    assert result.meta.stop_reason == "end_turn"


def test_F5_01_max_tokens_dos_veces_se_descarta() -> None:
    truncated = ok(api_message('{"variants": [', stop_reason="max_tokens"))
    rec = Recorder([truncated])
    with pytest.raises(AITruncatedError) as exc:
        make_provider(rec).generate_copy(context())
    assert len(rec.requests) == 2
    assert exc.value.meta is not None and exc.value.meta.calls == 2


@pytest.mark.parametrize("stop", ["tool_use", "pause_turn", "stop_sequence"])
def test_F5_01_otro_stop_reason_se_descarta(stop: str) -> None:
    with pytest.raises(AIUnexpectedStopError):
        make_provider(one_ok(stop_reason=stop)).generate_copy(context())


@pytest.mark.parametrize(
    "text",
    [
        "no es json",
        '{"variants": [{"platform": "INSTAGRAM"}]}',
        json.dumps(
            {
                "variants": [
                    {"platform": "INSTAGRAM", "text": "x" * 3000, "cta": "a", "hashtags": []}
                ]
            }
        ),
        json.dumps({"variants": [], "extra": 1}),
        None,
    ],
    ids=["texto", "faltan-campos", "maxLength", "campo-extra", "sin-bloque-de-texto"],
)
def test_F5_01_salida_que_no_cumple_el_esquema_se_descarta(text: str | None) -> None:
    rec = one_ok(text, thinking=False) if text is not None else one_ok(None, thinking=True)
    if text is None:
        rec = Recorder([ok(api_message(None))])
    with pytest.raises(AIInvalidOutputError):
        make_provider(rec).generate_copy(context())


# --- cadena de errores ------------------------------------------------------------------------
def provider_for(
    response: httpx2.Response | Callable[[httpx2.Request], httpx2.Response],
) -> tuple[ClaudeProvider, Recorder]:
    rec = Recorder([response])
    return make_provider(rec), rec


def assert_safe(exc: AIError) -> None:
    for part in (exc.message, str(exc), repr(exc)):
        assert API_KEY not in part
        assert "sk-ant" not in part


@pytest.mark.parametrize(
    ("status", "etype", "expected"),
    [
        (400, "invalid_request_error", AIBadRequestError),
        (401, "authentication_error", AIAuthError),
        (403, "permission_error", AIAuthError),
        (404, "not_found_error", AIModelNotFoundError),
        (402, "billing_error", AIBillingError),
        (413, "request_too_large", AIBadRequestError),
        (500, "api_error", AIServerError),
        (529, "overloaded_error", AIServerError),
    ],
)
def test_F5_01_cada_error_se_mapea_a_una_excepcion_de_dominio(
    status: int, etype: str, expected: type[AIError]
) -> None:
    provider, rec = provider_for(error(status, etype, f"fallo con {API_KEY}"))
    with pytest.raises(expected) as exc:
        provider.generate_copy(context())
    assert_safe(exc.value)
    # el mensaje está en español
    assert any(w in exc.value.message.lower() for w in ("ia", "claude", "modelo", "servicio"))
    if status < 500 and status not in (429, 408, 409):
        assert len(rec.requests) == 1  # BadRequest, Auth, etc.: no se reintenta


def test_F5_01_400_por_saldo_agotado_se_trata_como_facturacion() -> None:
    provider, _ = provider_for(
        error(400, "invalid_request_error", "Your credit balance is too low to access the API")
    )
    with pytest.raises(AIBillingError):
        provider.generate_copy(context())


def test_F5_01_rate_limit_respeta_retry_after() -> None:
    provider, rec = provider_for(
        error(429, "rate_limit_error", "slow down", **{"retry-after": "42"})
    )
    with pytest.raises(AIRateLimitError) as exc:
        provider.generate_copy(context())
    assert exc.value.retry_after_seconds == 42
    assert "42" in exc.value.message
    assert exc.value.retryable
    assert len(rec.requests) == 3  # el SDK reintenta 2 veces (sin dormir en pruebas)


@pytest.mark.parametrize(
    ("header", "expected"), [("abc", 60), ("0", 1), ("99999", 3600), (None, 60)]
)
def test_F5_01_retry_after_invalido_o_extremo(header: str | None, expected: int) -> None:
    headers = {"retry-after": header} if header is not None else {}
    provider, _ = provider_for(error(429, "rate_limit_error", "x", **headers))
    with pytest.raises(AIRateLimitError) as exc:
        provider.generate_copy(context())
    assert exc.value.retry_after_seconds == expected


def test_F5_01_error_5xx_se_reintenta_y_luego_se_informa() -> None:
    provider, rec = provider_for(error(500, "api_error", "boom"))
    with pytest.raises(AIServerError) as exc:
        provider.generate_copy(context())
    assert exc.value.retryable and len(rec.requests) == 3


def test_F5_01_un_5xx_transitorio_se_recupera() -> None:
    rec = Recorder([error(500, "api_error", "boom"), ok(api_message(copy_json()))])
    result = make_provider(rec).generate_copy(context(platforms=(Platform.INSTAGRAM,)))
    assert len(result.variants) == 1 and len(rec.requests) == 2


def test_F5_01_sin_conexion() -> None:
    def boom(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("sin red", request=request)

    rec = Recorder([boom])
    with pytest.raises(AIConnectionError) as exc:
        make_provider(rec).generate_copy(context())
    assert exc.value.retryable and "conexión" in exc.value.message


def test_F5_01_timeout_es_error_de_conexion() -> None:
    def slow(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("lento", request=request)

    with pytest.raises(AIConnectionError):
        make_provider(Recorder([slow])).generate_copy(context())


def test_F5_01_los_errores_http_de_dominio_son_apperror() -> None:
    from app.core.errors import AppError

    assert issubclass(AIAuthError, AppError)
    assert AIAuthError().status_code == 502
    assert AIKeyMissingError().code == "ia_clave_ausente"
