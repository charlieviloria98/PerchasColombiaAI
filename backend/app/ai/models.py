"""Tipos del motor de IA: contexto de entrada (lista blanca, T-37) y resultados.

El constructor del prompt solo acepta los tipos de este módulo: ``ProductInfo``,
``MasterDocSection``, ``FileMetadata`` y ``CampaignInfo``. Ninguno contiene datos de clientes,
contactos, tokens ni rutas locales (F5-06).
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import Platform

# Límites de la salida estructurada (``maxLength`` validado del lado cliente con Pydantic).
MAX_TEXT_CHARS = 2_500
MAX_CTA_CHARS = 200
MAX_HASHTAGS = 15
MAX_ITEM_CHARS = 600
MAX_RECOMMENDATIONS = 8


class ContentCategoryKey(enum.StrEnum):
    """Categorías de producto con estilo propio (Prompt maestro, sección 8)."""

    BORDADOS = "bordados"
    ESTAMPADOS = "estampados"
    DOTACIONES = "dotaciones"
    CAMISAS_POLOS = "camisas_polos"


# --- Contexto de entrada (lista blanca) -------------------------------------------------------
@dataclass(frozen=True)
class ProductInfo:
    """Datos del producto (verificables, de configuración)."""

    name: str
    category: ContentCategoryKey
    description: str = ""


@dataclass(frozen=True)
class MasterDocSection:
    """Fragmento del documento maestro. NO CONFIABLE: va delimitado como dato."""

    title: str
    text: str


@dataclass(frozen=True)
class FileMetadata:
    """Nombre y descripción de un archivo de Drive. NO CONFIABLE: va delimitado como dato."""

    name: str
    description: str = ""
    #: ADR-025: la descripción viaja al modelo pero NO se guarda en ``ai_generations.prompt``.
    omit_in_record: bool = False


@dataclass(frozen=True)
class CampaignInfo:
    """Campaña vigente (solo nombre y objetivo; las condiciones salen de ``AuthorizedFacts``)."""

    name: str
    objective: str = ""


@dataclass(frozen=True)
class PromotionFact:
    """Promoción estructurada y autorizada (tabla ``promotions``)."""

    title: str
    authorized_conditions: str
    valid_from: datetime
    valid_to: datetime
    active: bool = True

    def is_valid_at(self, now: datetime) -> bool:
        return self.active and self.valid_from <= now <= self.valid_to


@dataclass(frozen=True)
class AuthorizedFacts:
    """Datos comerciales AUTORIZADOS: la única fuente de cifras y datos de contacto aceptables.

    Salen de campos estructurados validados (promociones, configuración, versión aprobada del
    documento), nunca del texto libre del modelo ni del documento sin aprobar (F5-05).
    """

    promotions: tuple[PromotionFact, ...] = ()
    authorized_prices: tuple[str, ...] = ()
    approved_claims: tuple[str, ...] = ()
    materials: tuple[str, ...] = ()
    official_phones: tuple[str, ...] = ()
    official_emails: tuple[str, ...] = ()
    allowed_domains: tuple[str, ...] = ()
    allowed_mentions: tuple[str, ...] = ()
    #: C-01: nombres de producto configurados (catálogo o campaña). SOLO autorizan sus números
    #: ("Polo Ref 105"); no autorizan promesas ni cifras comerciales.
    product_names: tuple[str, ...] = ()


ALL_PLATFORMS: tuple[Platform, ...] = (
    Platform.INSTAGRAM,
    Platform.FACEBOOK,
    Platform.TIKTOK,
    Platform.WHATSAPP,
)


@dataclass(frozen=True)
class CopyContext:
    """Todo lo que el prompt de copy puede contener."""

    product: ProductInfo
    platforms: tuple[Platform, ...] = ALL_PLATFORMS
    master_doc: tuple[MasterDocSection, ...] = ()
    file_metadata: tuple[FileMetadata, ...] = ()
    campaign: CampaignInfo | None = None
    facts: AuthorizedFacts = field(default_factory=AuthorizedFacts)
    post_id: int | None = None


@dataclass(frozen=True)
class AnalysisDatum:
    """Dato agregado de analítica (sin datos de clientes)."""

    metric: str
    value: str
    period: str = ""
    source: str = ""


@dataclass(frozen=True)
class AnalysisInput:
    data: tuple[AnalysisDatum, ...]
    question: str = "Propón mejoras para la distribución de publicaciones."


# --- Salida estructurada que se pide al modelo ------------------------------------------------
class PlatformCopy(BaseModel):
    """Variante de texto para una red."""

    model_config = ConfigDict(extra="forbid")

    platform: Platform
    text: str = Field(max_length=MAX_TEXT_CHARS)
    cta: str = Field(max_length=MAX_CTA_CHARS)
    hashtags: list[str] = Field(max_length=MAX_HASHTAGS)


class CopyDraft(BaseModel):
    """Esquema que recibe ``output_config.format`` (solo las variantes)."""

    model_config = ConfigDict(extra="forbid")

    variants: list[PlatformCopy] = Field(max_length=4)


class SupportingData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    metric: str = Field(max_length=120)
    observation: str = Field(max_length=MAX_ITEM_CHARS)


Confidence = Literal["baja", "media", "alta"]


class Recommendation(BaseModel):
    """Recomendación con los datos que la sustentan y su nivel de confianza."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(max_length=160)
    proposal: str = Field(max_length=MAX_ITEM_CHARS)
    supporting_data: list[SupportingData] = Field(min_length=1, max_length=8)
    confidence: Confidence
    caveats: str = Field(max_length=MAX_ITEM_CHARS)


class AnalysisDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recommendations: list[Recommendation] = Field(max_length=MAX_RECOMMENDATIONS)


# --- Resultados del puerto --------------------------------------------------------------------
@dataclass(frozen=True)
class TokenUsage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_creation_tokens: int = 0

    def __add__(self, other: TokenUsage) -> TokenUsage:
        return TokenUsage(
            self.input_tokens + other.input_tokens,
            self.output_tokens + other.output_tokens,
            self.cache_read_tokens + other.cache_read_tokens,
            self.cache_creation_tokens + other.cache_creation_tokens,
        )


@dataclass(frozen=True)
class GenerationMeta:
    """Trazabilidad de una generación (se guarda en ``ai_generations``)."""

    provider: str
    model: str
    prompt_version: str
    prompt_sha256: str
    prompt_text: str
    usage: TokenUsage
    cost_micro_usd: int
    calls: int = 1
    stop_reason: str | None = "end_turn"
    fallback_used: bool = False
    simulated: bool = False
    request_id: str | None = None
    #: R-02: parte de ``cost_micro_usd`` que es el MÁXIMO reservado de peticiones posiblemente
    #: cobradas sin respuesta (timeout de lectura, 5xx, corte tras enviar). Ya va incluida.
    unconfirmed_cost_micro_usd: int = 0


@dataclass(frozen=True)
class CopyResult:
    variants: tuple[PlatformCopy, ...]
    meta: GenerationMeta


@dataclass(frozen=True)
class AnalysisResult:
    recommendations: tuple[Recommendation, ...]
    meta: GenerationMeta
