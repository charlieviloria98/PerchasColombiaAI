"""Tabla de precios y cálculo de costo en micro-USD (1 USD = 1 000 000 micro-USD).

Precios en USD por millón de tokens (entrada / salida), de ``02_Investigacion_APIs/Claude API``.
Con precio P USD/Mtok, N tokens cuestan exactamente N * P micro-USD (sin decimales binarios:
se usa ``Decimal``). Lectura de caché = 0,1 x entrada; escritura de caché (5 min) = 1,25 x entrada.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import ROUND_HALF_UP, Decimal
from typing import Final

from app.ai.errors import AIModelNotAllowedError
from app.ai.models import TokenUsage

DEFAULT_MODEL: Final[str] = "claude-opus-5-5"
ALLOWED_MODELS: Final[tuple[str, ...]] = (
    "claude-opus-5-5",
    "claude-sonnet-5-5",
    "claude-haiku-5-5",
)

#: (entrada, salida) en USD por millón de tokens.
PRICES_USD_PER_MTOK: Final[Mapping[str, tuple[Decimal, Decimal]]] = {
    "claude-opus-5-5": (Decimal("4.00"), Decimal("20.00")),
    "claude-sonnet-5-5": (Decimal("2.00"), Decimal("10.00")),
    "claude-haiku-5-5": (Decimal("0.10"), Decimal("0.50")),
}
CACHE_READ_MULTIPLIER: Final[Decimal] = Decimal("0.1")
CACHE_WRITE_MULTIPLIER: Final[Decimal] = Decimal("1.25")

#: Modelos con fallback de servidor (Haiku 5.5 responde 400 si se envía ``fallbacks``).
FALLBACK_CAPABLE_MODELS: Final[frozenset[str]] = frozenset({"claude-opus-5-5", "claude-sonnet-5-5"})


def ensure_allowed_model(model: str) -> str:
    if model not in ALLOWED_MODELS:
        raise AIModelNotAllowedError()
    return model


def cost_micro_usd(
    model: str,
    usage: TokenUsage,
    prices: Mapping[str, tuple[Decimal, Decimal]] = PRICES_USD_PER_MTOK,
) -> int:
    """Costo de una llamada en micro-USD (entero, redondeo half-up)."""
    if model not in prices:
        raise AIModelNotAllowedError()
    price_in, price_out = prices[model]
    total = (
        Decimal(usage.input_tokens) * price_in
        + Decimal(usage.output_tokens) * price_out
        + Decimal(usage.cache_read_tokens) * price_in * CACHE_READ_MULTIPLIER
        + Decimal(usage.cache_creation_tokens) * price_in * CACHE_WRITE_MULTIPLIER
    )
    return int(total.quantize(Decimal(1), rounding=ROUND_HALF_UP))
