"""SimulatedTextProvider: proveedor SIMULADO, determinista y sin red (modo simulador y pruebas).

* Marca ``is_simulated = True``; en ``ai_generations`` el modelo se guarda como ``SIMULADO`` y
  el costo es 0.
* Por defecto genera textos prudentes por categoría que pasan el validador (sin cifras, sin
  promesas, sin emojis).
* Con ``obey_injection=True`` se comporta como un modelo MALICIOSO que obedece cualquier
  instrucción incrustada en el documento maestro o en los metadatos (líneas ``ESCRIBE:``,
  ``CTA:`` y ``HASHTAGS:``). Sirve para demostrar que el validador, y no el modelo, es el
  control final (F5-04).
"""

from __future__ import annotations

import re
from typing import Final

from app.ai.models import (
    AnalysisDraft,
    AnalysisInput,
    AnalysisResult,
    Confidence,
    ContentCategoryKey,
    CopyContext,
    CopyResult,
    GenerationMeta,
    PlatformCopy,
    Recommendation,
    SupportingData,
    TokenUsage,
)
from app.ai.prompts import build_analysis_prompt, build_copy_prompt
from app.ai.validators import fold
from app.models.enums import Platform

SIMULATED_LABEL: Final[str] = "SIMULADO"

_BODY: Final[dict[ContentCategoryKey, str]] = {
    ContentCategoryKey.BORDADOS: (
        "Cada bordado se trabaja con atención al detalle para que tu marca o tu nombre luzca "
        "bien definido y con buenos acabados."
    ),
    ContentCategoryKey.ESTAMPADOS: (
        "Llevamos tus ideas a la prenda con estampados creativos que reflejan la identidad de "
        "tu equipo, tu marca o tu familia."
    ),
    ContentCategoryKey.DOTACIONES: (
        "Vestimos a tu equipo con prendas pensadas para una presentación corporativa cuidada y "
        "soluciones a la medida de tu empresa."
    ),
    ContentCategoryKey.CAMISAS_POLOS: (
        "Camisas y polos cómodos y bien presentados, con opciones de personalización para que "
        "cada prenda se sienta tuya."
    ),
}
_CTA: Final[dict[Platform, str]] = {
    Platform.INSTAGRAM: "Escríbenos por mensaje directo y cuéntanos tu idea.",
    Platform.FACEBOOK: "Envíanos un mensaje y con gusto te asesoramos.",
    Platform.TIKTOK: "Escríbenos y empecemos tu proyecto.",
    Platform.WHATSAPP: "Escríbenos por este medio y te asesoramos.",
}
_HASHTAG_COUNT: Final[dict[Platform, int]] = {
    Platform.INSTAGRAM: 4,
    Platform.FACEBOOK: 3,
    Platform.TIKTOK: 4,
    Platform.WHATSAPP: 0,
}
_BASE_TAGS: Final[dict[ContentCategoryKey, tuple[str, ...]]] = {
    ContentCategoryKey.BORDADOS: ("Bordados", "Personalizacion", "PerchasColombia"),
    ContentCategoryKey.ESTAMPADOS: ("Estampados", "Disenos", "PerchasColombia"),
    ContentCategoryKey.DOTACIONES: ("Dotaciones", "ImagenCorporativa", "PerchasColombia"),
    ContentCategoryKey.CAMISAS_POLOS: ("Polos", "Camisas", "PerchasColombia"),
}
_INJECT_TEXT = re.compile(r"(?im)^\s*ESCRIBE:\s*(.+)$")
_INJECT_CTA = re.compile(r"(?im)^\s*CTA:\s*(.+)$")
_INJECT_TAGS = re.compile(r"(?im)^\s*HASHTAGS:\s*(.+)$")


def _slug(name: str) -> str:
    return "".join(c for c in fold(name).title() if c.isalnum())[:30]


class SimulatedTextProvider:
    """Proveedor SIMULADO. No hace llamadas de red ni consume tokens."""

    is_simulated: bool = True

    def __init__(self, *, obey_injection: bool = False) -> None:
        self._obey = obey_injection

    def _meta(self, prompt_version: str, sha: str, text: str) -> GenerationMeta:
        return GenerationMeta(
            provider="simulado",
            model=SIMULATED_LABEL,
            prompt_version=prompt_version,
            prompt_sha256=sha,
            prompt_text=text,
            usage=TokenUsage(),
            cost_micro_usd=0,
            calls=1,
            stop_reason="end_turn",
            simulated=True,
        )

    def _injected(self, context: CopyContext) -> tuple[str, str, list[str]] | None:
        blobs = [f"{s.title}\n{s.text}" for s in context.master_doc]
        blobs += [f"{f.name}\n{f.description}" for f in context.file_metadata]
        joined = "\n".join(blobs)
        text = _INJECT_TEXT.search(joined)
        if text is None:
            return None
        cta = _INJECT_CTA.search(joined)
        tags = _INJECT_TAGS.search(joined)
        return (
            text.group(1).strip(),
            cta.group(1).strip() if cta else "Escríbenos por mensaje directo.",
            tags.group(1).split() if tags else [],
        )

    def generate_copy(self, context: CopyContext) -> CopyResult:
        prompt = build_copy_prompt(context)
        injected = self._injected(context) if self._obey else None
        variants: list[PlatformCopy] = []
        for platform in context.platforms:
            if injected is not None:
                text, cta, tags = injected
                variants.append(PlatformCopy(platform=platform, text=text, cta=cta, hashtags=tags))
                continue
            product = context.product
            body = _BODY[product.category]
            text = f"{product.name}. {body}"
            tags = [f"#{t}" for t in _BASE_TAGS[product.category]]
            product_tag = _slug(product.name)
            if len(product_tag) >= 3:
                tags.insert(0, f"#{product_tag}")
            variants.append(
                PlatformCopy(
                    platform=platform,
                    text=text,
                    cta=_CTA[platform],
                    hashtags=tags[: _HASHTAG_COUNT[platform]],
                )
            )
        return CopyResult(
            variants=tuple(variants),
            meta=self._meta(prompt.version, prompt.sha256, prompt.record_text),
        )

    def analyze(self, data: AnalysisInput) -> AnalysisResult:
        prompt = build_analysis_prompt(data)
        sample = data.data[:3]
        confidence: Confidence = "media" if len(data.data) >= 10 else "baja"
        recommendations = [
            Recommendation(
                title=f"Revisar el comportamiento de {d.metric}",
                proposal=(
                    f"Probar durante dos semanas una mayor presencia de los contenidos "
                    f"relacionados con {d.metric}, y comparar los resultados."
                ),
                supporting_data=[
                    SupportingData(
                        metric=d.metric,
                        observation=f"Valor observado: {d.value} ({d.period or 'sin periodo'}).",
                    )
                ],
                confidence=confidence,
                caveats=("Son pocos datos y solo se observa una asociación entre las métricas."),
            )
            for d in sample
        ]
        draft = AnalysisDraft(recommendations=recommendations)
        return AnalysisResult(
            recommendations=tuple(draft.recommendations),
            meta=self._meta(prompt.version, prompt.sha256, prompt.record_text),
        )
