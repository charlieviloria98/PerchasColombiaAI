"""ClaudeProvider: adaptador del puerto ``TextProvider`` sobre el SDK oficial ``anthropic``.

Llamada (una por intento, SIN herramientas, SIN temperature/top_p/top_k, SIN prefill)::

    client.beta.messages.create(
        model=<ia.modelo>,                      # claude-opus-5-5 por defecto
        max_tokens=<fijo por tarea>,
        system=[{"type": "text", "text": <SYSTEM congelado>,
                 "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": <prompt variable>}],
        output_config={"effort": <low|medium|high>,
                       "format": {"type": "json_schema", "schema": transform_schema(Modelo)}},
        betas=["server-side-fallback-2026-07-01"],   # solo Opus 5.5 y Sonnet 5.5
        fallbacks="default",
    )

Por qué ``create`` + ``output_config.format`` y no ``messages.parse``: ``parse`` valida el JSON
dentro del propio SDK y lanza ``ValidationError`` ANTES de que el código pueda leer
``stop_reason`` (respuesta truncada por ``max_tokens``) ni ``usage`` (los tokens ya se
facturaron). Aquí se revisa primero ``stop_reason`` y ``usage`` y después se valida con Pydantic
(que además aplica los ``maxLength`` que el esquema del servidor no admite). El resultado es el
mismo contrato que ``parse``: un modelo Pydantic validado.

``anthropic.messages.parse`` tampoco acepta ``fallbacks``/``betas`` (solo ``beta.messages``).
"""

from __future__ import annotations

import dataclasses
import logging
import time
from collections.abc import Callable
from decimal import Decimal
from typing import Any, Final, Literal, TypeVar, cast

import anthropic
import httpx2
from pydantic import BaseModel, ValidationError

from app.ai.budget import current_gate
from app.ai.errors import (
    AIAuthError,
    AIBadRequestError,
    AIBillingError,
    AIConnectionError,
    AIError,
    AIInvalidOutputError,
    AIKeyMissingError,
    AIModelNotFoundError,
    AIRateLimitError,
    AIRefusalError,
    AIServerError,
    AITruncatedError,
    AIUnexpectedStopError,
)
from app.ai.models import (
    AnalysisDraft,
    AnalysisInput,
    AnalysisResult,
    CopyContext,
    CopyDraft,
    CopyResult,
    GenerationMeta,
    TokenUsage,
)
from app.ai.pricing import (
    DEFAULT_MODEL,
    FALLBACK_CAPABLE_MODELS,
    PRICES_USD_PER_MTOK,
    cost_micro_usd,
    ensure_allowed_model,
)
from app.ai.prompts import BuiltPrompt, build_analysis_prompt, build_copy_prompt
from app.ai.transport import ANTHROPIC_BASE_URL, build_http_client
from app.core.http import BlockedRequestError, Resolver, default_resolver
from app.core.logging import redact_text
from app.core.secrets import SecretStore
from app.schemas.settings import IaConfig

logger = logging.getLogger(__name__)

API_KEY_SECRET: Final[str] = "anthropic_api_key"  # noqa: S105 - nombre de la referencia, no el valor
FALLBACK_BETA: Final[str] = "server-side-fallback-2026-07-01"

#: ``max_tokens`` fijo (T-39). Con Opus 5.5 el thinking siempre está activo y cuenta aquí.
COPY_MAX_TOKENS: Final[int] = 6_000
ANALYSIS_MAX_TOKENS: Final[int] = 10_000
#: Segundo (y último) intento si la respuesta se trunca. Debe ser <= 21 333 en no streaming.
TRUNCATION_RETRY_MAX_TOKENS: Final[int] = 16_000
DEFAULT_RETRY_AFTER_SECONDS: Final[int] = 60
MAX_RETRY_AFTER_SECONDS: Final[int] = 3_600
#: Reintentos propios (el SDK va con ``max_retries=0``): cada petición HTTP reserva presupuesto.
MAX_HTTP_ATTEMPTS_PER_ROUND: Final[int] = 3
_RETRY_BACKOFF_SECONDS: Final[float] = 0.5
#: Estimación conservadora de tokens de entrada (1 token por 2 caracteres + holgura).
_CHARS_PER_TOKEN: Final[int] = 2
_INPUT_MARGIN_TOKENS: Final[int] = 1_000

Effort = Literal["low", "medium", "high"]
DraftT = TypeVar("DraftT", bound=BaseModel)


def _retry_after(exc: anthropic.RateLimitError) -> int:
    raw = exc.response.headers.get("retry-after", "")
    try:
        seconds = int(float(raw))
    except ValueError:
        return DEFAULT_RETRY_AFTER_SECONDS
    return max(1, min(seconds, MAX_RETRY_AFTER_SECONDS))


def _is_transient(exc: anthropic.APIError) -> bool:
    """Errores que el SDK reintentaba por su cuenta: conexión, 408, 409, 429 y 5xx."""
    if isinstance(exc, anthropic.APIConnectionError):
        return True
    status = getattr(exc, "status_code", None)
    return isinstance(status, int) and (status in (408, 409, 429) or status >= 500)


#: R-02: fallos de transporte ocurridos ANTES de enviar el cuerpo (la API no pudo procesarlo).
_PRE_SEND_ERRORS: Final[tuple[type[BaseException], ...]] = (
    httpx2.ConnectError,
    httpx2.ConnectTimeout,
    httpx2.PoolTimeout,
    httpx2.UnsupportedProtocol,
    BlockedRequestError,
)


def _possibly_billed(exc: BaseException) -> bool:
    """R-02: ¿pudo Anthropic procesar (y facturar) la petición aunque no hubo respuesta útil?

    * 4xx (validación, autenticación, permisos, 404, 413, 422, 429...): la API rechaza antes
      de generar -> NO facturada.
    * Fallo de transporte ANTES de enviar (conexión rechazada, DNS, destino bloqueado, timeout
      de conexión o del pool) -> NO facturada.
    * Todo lo demás (timeout de LECTURA, conexión cortada tras enviar, 5xx, cancelación,
      excepciones inesperadas) -> POSIBLEMENTE facturada: se liquida con el costo máximo.
    """
    if isinstance(exc, anthropic.APIStatusError):
        return exc.status_code >= 500
    if isinstance(exc, anthropic.APIConnectionError):
        cause: BaseException | None = exc.__cause__
        while cause is not None:
            if isinstance(cause, _PRE_SEND_ERRORS):
                return False
            cause = cause.__cause__ or cause.__context__
        return True
    return True


def map_api_error(exc: anthropic.APIError) -> AIError:
    """Cadena específica -> excepción de dominio en español (sin clave ni cuerpo de respuesta)."""
    request_id = getattr(exc, "request_id", None)
    status = getattr(exc, "status_code", None)
    logger.warning(
        "Error del proveedor de IA",
        extra={"tipo": type(exc).__name__, "estado": status, "request_id": request_id},
    )
    detail = redact_text(str(getattr(exc, "message", ""))).lower()
    mapped: AIError
    if isinstance(exc, anthropic.BadRequestError):
        mapped = AIBillingError() if "credit balance" in detail else AIBadRequestError()
    elif isinstance(exc, anthropic.AuthenticationError | anthropic.PermissionDeniedError):
        mapped = AIAuthError()
    elif isinstance(exc, anthropic.NotFoundError):
        mapped = AIModelNotFoundError()
    elif isinstance(exc, anthropic.RateLimitError):
        mapped = AIRateLimitError(_retry_after(exc))
    elif isinstance(exc, anthropic.APIStatusError):
        if exc.status_code == 402:
            mapped = AIBillingError()
        elif exc.status_code >= 500:
            mapped = AIServerError()
        else:
            mapped = AIBadRequestError()
    elif isinstance(exc, anthropic.APIConnectionError):  # incluye APITimeoutError
        mapped = AIConnectionError()
    else:
        mapped = AIError()
    return mapped


class ClaudeProvider:
    """Proveedor de texto basado en Claude. Sin herramientas: solo devuelve JSON validado."""

    is_simulated: bool = False

    def __init__(
        self,
        secrets: SecretStore,
        settings: Callable[[], IaConfig],
        *,
        http_client: httpx2.Client | None = None,
        resolver: Resolver = default_resolver,
        prices: dict[str, tuple[Decimal, Decimal]] | None = None,
    ) -> None:
        self._secrets = secrets
        self._settings = settings
        self._http_client = http_client or build_http_client(resolver=resolver)
        self._prices = prices or dict(PRICES_USD_PER_MTOK)
        self._client: anthropic.Anthropic | None = None
        self._client_key: str | None = None

    # -- cliente ---------------------------------------------------------------------------
    def _get_client(self) -> anthropic.Anthropic:
        key = self._secrets.get(API_KEY_SECRET)
        if not key:
            raise AIKeyMissingError()
        if self._client is None or key != self._client_key:
            # ``base_url`` explícita: ANTHROPIC_BASE_URL del entorno no puede redirigir el tráfico.
            self._client = anthropic.Anthropic(
                api_key=key,
                base_url=ANTHROPIC_BASE_URL,
                http_client=self._http_client,
                max_retries=0,  # los reintentos son propios y cada uno reserva presupuesto (M-02)
            )
            self._client_key = key
        return self._client

    # -- puerto ----------------------------------------------------------------------------
    def generate_copy(self, context: CopyContext) -> CopyResult:
        config = self._settings()
        prompt = build_copy_prompt(context)
        draft, meta = self._run(
            prompt, CopyDraft, config.modelo, config.effort_copy, COPY_MAX_TOKENS
        )
        return CopyResult(variants=tuple(draft.variants), meta=meta)

    def analyze(self, data: AnalysisInput) -> AnalysisResult:
        config = self._settings()
        prompt = build_analysis_prompt(data)
        draft, meta = self._run(
            prompt, AnalysisDraft, config.modelo, config.effort_analisis, ANALYSIS_MAX_TOKENS
        )
        return AnalysisResult(recommendations=tuple(draft.recommendations), meta=meta)

    # -- núcleo ----------------------------------------------------------------------------
    def _run(
        self,
        prompt: BuiltPrompt,
        schema: type[DraftT],
        model: str,
        effort: Effort,
        max_tokens: int,
    ) -> tuple[DraftT, GenerationMeta]:
        ensure_allowed_model(model)
        client = self._get_client()
        usage = TokenUsage()
        cost = 0
        calls = 0
        fallback_used = False
        tokens = max_tokens
        unconfirmed_total = 0
        for attempt in range(2):
            unconfirmed: list[int] = []  # R-02: costo máximo de peticiones posiblemente cobradas
            try:
                response = self._call_with_retries(
                    client, prompt, schema, model, effort, tokens, unconfirmed
                )
            except AIError as error:
                cost += sum(unconfirmed)
                unconfirmed_total += sum(unconfirmed)
                error.meta = self._meta(
                    prompt, model, usage, cost, calls + len(unconfirmed), "error", False
                )
                error.meta = dataclasses.replace(
                    error.meta, unconfirmed_cost_micro_usd=unconfirmed_total
                )
                raise
            calls += response[1]
            call_usage, call_cost, used_fallback = self._usage(response[0], model)
            usage, cost = usage + call_usage, cost + call_cost + sum(unconfirmed)
            unconfirmed_total += sum(unconfirmed)
            fallback_used = fallback_used or used_fallback
            stop = cast("str | None", response[0].stop_reason)
            meta = self._meta(
                prompt, model, usage, cost, calls, stop, fallback_used, response[0]._request_id
            )
            meta = dataclasses.replace(meta, unconfirmed_cost_micro_usd=unconfirmed_total)
            if stop == "max_tokens" and attempt == 0:
                logger.warning("Respuesta de IA truncada; se reintenta con más tokens")
                tokens = TRUNCATION_RETRY_MAX_TOKENS
                continue
            return self._finish(response[0], stop, schema, meta)
        raise AssertionError("inalcanzable")  # pragma: no cover

    def _estimate_micro(self, prompt: BuiltPrompt, model: str, max_tokens: int) -> int:
        """Costo máximo posible de una petición (entrada estimada + ``max_tokens`` de salida)."""
        input_tokens = (len(prompt.system) + len(prompt.user)) // _CHARS_PER_TOKEN
        usage = TokenUsage(0, max_tokens, 0, input_tokens + _INPUT_MARGIN_TOKENS)  # escritura 1,25x
        models = {model, DEFAULT_MODEL} if model in FALLBACK_CAPABLE_MODELS else {model}
        return max(cost_micro_usd(m, usage, self._prices) for m in models if m in self._prices)

    def _call_with_retries(
        self,
        client: anthropic.Anthropic,
        prompt: BuiltPrompt,
        schema: type[BaseModel],
        model: str,
        effort: Effort,
        max_tokens: int,
        unconfirmed: list[int] | None = None,
    ) -> tuple[Any, int]:
        """Una ronda: hasta 3 peticiones (reintentos transitorios), cada una con su reserva.

        R-02: si la petición pudo haberse procesado sin que llegara la respuesta (timeout de
        lectura, conexión cortada tras enviar, 5xx), la reserva se liquida con el costo MÁXIMO
        estimado y se anota en ``unconfirmed`` (el llamador lo suma al costo registrado en
        ``ai_usage_daily``). Tras un timeout o corte de lectura no se reintenta en la ronda.
        Ante una cancelación u otra excepción la reserva queda retenida tal cual y
        ``CostGuard.budget_scope`` la registra como gasto no confirmado.
        """
        gate = current_gate()
        pending = unconfirmed if unconfirmed is not None else []
        estimate = self._estimate_micro(prompt, model, max_tokens)
        for attempt in range(1, MAX_HTTP_ATTEMPTS_PER_ROUND + 1):
            reserved = gate.reserve(estimate) if gate is not None else 0
            try:
                response = self._call(client, prompt, schema, model, effort, max_tokens)
            except anthropic.APIError as exc:
                billed = _possibly_billed(exc)
                if gate is not None:
                    gate.settle(reserved, reserved if billed else 0)
                if billed:
                    pending.append(estimate)
                    logger.warning(
                        "Petición de IA posiblemente cobrada sin respuesta; se cuenta el máximo",
                        extra={"tipo": type(exc).__name__, "costo_micro_usd": estimate},
                    )
                read_failure = billed and isinstance(exc, anthropic.APIConnectionError)
                if (
                    attempt < MAX_HTTP_ATTEMPTS_PER_ROUND
                    and _is_transient(exc)
                    and not read_failure
                ):
                    time.sleep(_RETRY_BACKOFF_SECONDS * attempt)
                    continue
                raise map_api_error(exc) from exc
            if gate is not None:
                gate.settle(reserved, self._usage(response, model)[1])
            return response, attempt
        raise AssertionError("inalcanzable")  # pragma: no cover

    def _call(
        self,
        client: anthropic.Anthropic,
        prompt: BuiltPrompt,
        schema: type[BaseModel],
        model: str,
        effort: Effort,
        max_tokens: int,
    ) -> Any:
        use_fallback = model in FALLBACK_CAPABLE_MODELS
        return client.beta.messages.create(
            model=model,
            max_tokens=max_tokens,
            system=[
                {
                    "type": "text",
                    "text": prompt.system,
                    "cache_control": {"type": "ephemeral"},
                }
            ],
            messages=[{"role": "user", "content": prompt.user}],
            output_config={
                "effort": effort,
                "format": {"type": "json_schema", "schema": anthropic.transform_schema(schema)},
            },
            betas=[FALLBACK_BETA] if use_fallback else anthropic.omit,
            fallbacks="default" if use_fallback else anthropic.omit,
        )

    def _finish(
        self, response: Any, stop: str | None, schema: type[DraftT], meta: GenerationMeta
    ) -> tuple[DraftT, GenerationMeta]:
        failure: AIError | None = None
        if stop == "refusal":
            details = getattr(response, "stop_details", None)
            category = getattr(details, "category", None)
            logger.warning("El modelo rechazó la solicitud", extra={"categoria": category})
            failure = AIRefusalError(category)
        elif stop == "max_tokens":
            failure = AITruncatedError()
        elif stop != "end_turn":
            failure = AIUnexpectedStopError()
        if failure is not None:
            failure.meta = meta
            raise failure
        text = next((b.text for b in response.content if b.type == "text"), None)
        try:
            if text is None:
                raise ValueError("sin bloque de texto")
            draft = schema.model_validate_json(text)
        except (ValidationError, ValueError) as exc:
            invalid = AIInvalidOutputError()
            invalid.meta = meta
            raise invalid from exc
        return draft, meta

    # -- contabilidad ----------------------------------------------------------------------
    def _usage(self, response: Any, model: str) -> tuple[TokenUsage, int, bool]:
        """Tokens y costo de una respuesta; con fallback factura cada tramo con su modelo."""
        iterations = getattr(response.usage, "iterations", None)
        if iterations:
            total, cost, fallback = TokenUsage(), 0, False
            for entry in iterations:
                kind = getattr(entry, "type", "message")
                if kind not in ("message", "fallback_message"):
                    continue
                part = TokenUsage(
                    int(getattr(entry, "input_tokens", 0) or 0),
                    int(getattr(entry, "output_tokens", 0) or 0),
                    int(getattr(entry, "cache_read_input_tokens", 0) or 0),
                    int(getattr(entry, "cache_creation_input_tokens", 0) or 0),
                )
                entry_model = str(getattr(entry, "model", None) or model)
                if entry_model not in self._prices:
                    entry_model = DEFAULT_MODEL  # el más caro: nunca se subestima el gasto
                cost += cost_micro_usd(entry_model, part, self._prices)
                total += part
                fallback = fallback or kind == "fallback_message"
            return total, cost, fallback
        raw = response.usage
        part = TokenUsage(
            int(raw.input_tokens or 0),
            int(raw.output_tokens or 0),
            int(getattr(raw, "cache_read_input_tokens", 0) or 0),
            int(getattr(raw, "cache_creation_input_tokens", 0) or 0),
        )
        return part, cost_micro_usd(model, part, self._prices), False

    def _meta(
        self,
        prompt: BuiltPrompt,
        model: str,
        usage: TokenUsage,
        cost: int,
        calls: int,
        stop: str | None,
        fallback_used: bool,
        request_id: str | None = None,
    ) -> GenerationMeta:
        return GenerationMeta(
            provider="claude",
            model=model,
            prompt_version=prompt.version,
            prompt_sha256=prompt.sha256,
            prompt_text=prompt.record_text,
            usage=usage,
            cost_micro_usd=cost,
            calls=calls,
            stop_reason=stop,
            fallback_used=fallback_used,
            simulated=False,
            request_id=request_id,
        )
