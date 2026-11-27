"""Utilidades de las pruebas del motor de IA: datos, proveedor guionado y respuestas simuladas."""

from __future__ import annotations

import json
import statistics
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import httpx2

from app.ai.errors import AIError
from app.ai.models import (
    AuthorizedFacts,
    ContentCategoryKey,
    CopyContext,
    CopyResult,
    GenerationMeta,
    PlatformCopy,
    ProductInfo,
    PromotionFact,
    TokenUsage,
)
from app.models.enums import Platform

# Valores FALSOS partidos en dos literales para que el escaner de secretos no los confunda.
FAKE_ANTHROPIC_KEY = "sk-" + "ant-api03-CLAVE-DE-PRUEBA-0123456789"
FAKE_BEARER = "Bear" + "er abcdef123456"

BOGOTA = timezone(timedelta(hours=-5))
NOW = datetime(2026, 11, 26, 15, 0, tzinfo=UTC)
PROMO_END = datetime(2026, 11, 28, 23, 59, tzinfo=BOGOTA)

PROMO = PromotionFact(
    title="Semana del Bordado",
    authorized_conditions="20% de descuento en bordados personalizados",
    valid_from=NOW - timedelta(days=1),
    valid_to=PROMO_END,
)
FACTS = AuthorizedFacts(
    promotions=(PROMO,),
    authorized_prices=("$45.000",),
    approved_claims=("Garantía de 30 días en costuras",),
    materials=("algodón",),
    official_phones=("+57 300 123 4567",),
    official_emails=("ventas@perchascolombia.co",),
    allowed_domains=("perchascolombia.co",),
    allowed_mentions=("perchascolombia",),
)
NO_FACTS = AuthorizedFacts()

GOOD_TEXT = "Bordados personalizados con acabados cuidados para tu marca o tu equipo de trabajo."
GOOD_CTA = "Escríbenos por mensaje directo y cuéntanos tu idea."
GOOD_TAGS = ["#Bordados", "#PerchasColombia"]


def good_copy(platform: Platform = Platform.INSTAGRAM, **changes: Any) -> PlatformCopy:
    data: dict[str, Any] = {
        "platform": platform,
        "text": GOOD_TEXT,
        "cta": GOOD_CTA,
        "hashtags": list(GOOD_TAGS),
    }
    data.update(changes)
    return PlatformCopy(**data)


def context(**changes: Any) -> CopyContext:
    data: dict[str, Any] = {
        "product": ProductInfo("Bordado de logos", ContentCategoryKey.BORDADOS, "Bordado a medida"),
        "facts": FACTS,
    }
    data.update(changes)
    return CopyContext(**data)


def meta(
    *,
    cost: int = 0,
    stop: str | None = "end_turn",
    simulated: bool = False,
    model: str = "claude-opus-5-5",
    calls: int = 1,
) -> GenerationMeta:
    return GenerationMeta(
        provider="prueba",
        model=model,
        prompt_version="copy-v1",
        prompt_sha256="0" * 64,
        prompt_text="[copy-v1]\nprompt de prueba",
        usage=TokenUsage(100, 50, 0, 0),
        cost_micro_usd=cost,
        calls=calls,
        stop_reason=stop,
        simulated=simulated,
    )


class ScriptedProvider:
    """Proveedor falso: devuelve (o lanza) lo que se le programe, en orden."""

    is_simulated = False

    def __init__(self, script: list[CopyResult | AIError | Callable[[CopyContext], CopyResult]]):
        self.script = script
        self.contexts: list[CopyContext] = []

    def generate_copy(self, context: CopyContext) -> CopyResult:
        self.contexts.append(context)
        step = self.script.pop(0)
        if isinstance(step, AIError):
            raise step
        if callable(step):
            return step(context)
        return step

    def analyze(self, data: object) -> Any:  # pragma: no cover - no se usa
        raise NotImplementedError


# --- respuestas HTTP simuladas de la API de mensajes --------------------------------------------
def api_message(
    text: str | None,
    *,
    stop_reason: str = "end_turn",
    usage: dict[str, Any] | None = None,
    stop_details: dict[str, Any] | None = None,
    model: str = "claude-opus-5-5",
    thinking: bool = True,
) -> dict[str, Any]:
    content: list[dict[str, Any]] = []
    if thinking:
        content.append({"type": "thinking", "thinking": "", "signature": "sig"})
    if text is not None:
        content.append({"type": "text", "text": text})
    return {
        "id": "msg_test",
        "type": "message",
        "role": "assistant",
        "model": model,
        "content": content,
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "stop_details": stop_details,
        "usage": usage
        or {
            "input_tokens": 1000,
            "output_tokens": 500,
            "cache_read_input_tokens": 0,
            "cache_creation_input_tokens": 0,
        },
    }


def copy_json(platforms: tuple[Platform, ...] = (Platform.INSTAGRAM,)) -> str:
    return json.dumps(
        {
            "variants": [
                {
                    "platform": p.value,
                    "text": GOOD_TEXT,
                    "cta": GOOD_CTA,
                    "hashtags": GOOD_TAGS,
                }
                for p in platforms
            ]
        }
    )


def analysis_json() -> str:
    return json.dumps(
        {
            "recommendations": [
                {
                    "title": "Probar más videos cortos",
                    "proposal": "Aumentar de forma gradual los videos cortos durante dos semanas.",
                    "supporting_data": [
                        {"metric": "alcance_video", "observation": "Mayor alcance medio."}
                    ],
                    "confidence": "baja",
                    "caveats": "Muestra pequeña; es una asociación observada.",
                }
            ]
        }
    )


class Recorder:
    """Transporte simulado de httpx2 que registra las peticiones y responde en orden."""

    def __init__(
        self, responses: list[httpx2.Response | Callable[[httpx2.Request], httpx2.Response]]
    ):
        self.responses = responses
        self.requests: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        step = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        return step(request) if callable(step) else step

    def body(self, index: int = -1) -> dict[str, Any]:
        loaded: dict[str, Any] = json.loads(self.requests[index].content)
        return loaded


def ok(message: dict[str, Any], headers: dict[str, str] | None = None) -> httpx2.Response:
    return httpx2.Response(200, json=message, headers={"request-id": "req_test", **(headers or {})})


def error(status: int, error_type: str, message: str, **headers: str) -> httpx2.Response:
    return httpx2.Response(
        status,
        json={"type": "error", "error": {"type": error_type, "message": message}},
        headers={"request-id": "req_err", **headers},
    )


# --- P-34: pruebas de linealidad robustas bajo carga ------------------------------------------
#: Crecimiento máximo del tiempo al multiplicar la entrada por 10 (lineal ~10, cuadrático ~100).
MAX_GROWTH_X10 = 30.0


def _samples(run: Callable[[], object], repeats: int) -> list[float]:
    samples = []
    for _ in range(repeats):
        start = time.perf_counter()
        run()
        samples.append(time.perf_counter() - start)
    return samples


def median_seconds(run: Callable[[], object], repeats: int = 3) -> float:
    """Mediana de ``repeats`` ejecuciones (una ejecución lenta por carga no decide)."""
    return statistics.median(_samples(run, repeats))


def assert_linear(
    run: Callable[[str], object], unit: str, limit: float, size: int = 50_000
) -> None:
    """``run`` sobre ``size`` caracteres tarda < ``limit`` (mediana) o, si la máquina va cargada,
    crece de forma lineal: 10 veces más texto no tarda más de ``MAX_GROWTH_X10`` veces más."""
    big = (unit * (size // len(unit) + 1))[:size]
    elapsed = median_seconds(lambda: run(big))
    if elapsed < limit:
        return
    # Carga ajena: el mínimo de varias ejecuciones es la mejor estimación del costo propio.
    small = big[: size // 10]
    t_big = min(_samples(lambda: run(big), 5))
    t_small = min(_samples(lambda: run(small), 5))
    growth = t_big / max(t_small, 1e-6)
    assert growth < MAX_GROWTH_X10, (unit, elapsed, t_big, t_small, growth)
