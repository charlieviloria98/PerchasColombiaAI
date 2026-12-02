"""Texto propio para una pieza de fuente: contexto para la IA + ``NoCopyGuard``.

Al motor de IA solo viaja la categoría, las redes, los datos autorizados y, como REFERENCIA no
confiable («no copiar ni citar»), el texto original recortado y saneado. Nunca viajan el usuario
de la fuente, el nombre visible ni el de quien dio el permiso.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Final

from sqlalchemy.orm import Session

from app.ai.models import ContentCategoryKey, CopyContext, FileMetadata, PlatformCopy, ProductInfo
from app.fuentes.constants import SOURCE_TEXT_TO_AI_CHARS
from app.fuentes.no_copy import NoCopyGuard
from app.models.enums import Platform
from app.planning.adaptation import PLATFORM_LABELS
from app.planning.ports import CopyFactory, FactsProvider

_MENTION_OR_URL: Final[re.Pattern[str]] = re.compile(r"(@\w[\w.]*|https?://\S+|www\.\S+)")
_HASHTAG: Final[re.Pattern[str]] = re.compile(r"#\w+")
_SEPARATORS: Final[re.Pattern[str]] = re.compile(r"[._\-]+")
CATEGORY_LABELS: Final[dict[str, str]] = {
    "bordados": "bordados",
    "estampados": "estampados",
    "dotaciones": "dotaciones",
    "camisas_polos": "camisas y polos",
}


@dataclass(frozen=True)
class CopyResult:
    variants: dict[Platform, PlatformCopy] = field(default_factory=dict)
    reasons: dict[Platform, str] = field(default_factory=dict)


def _fold(text: str) -> str:
    """Minúsculas y sin tildes, carácter por carácter (misma longitud que ``text``)."""
    return "".join(unicodedata.normalize("NFD", ch)[0] for ch in text).lower()


def _variants(banned: Sequence[str]) -> list[str]:
    """Formas normalizadas de un identificador, etiqueta o nombre que hay que quitar."""
    found: set[str] = set()
    for raw in banned:
        base = _fold(raw.strip().lstrip("@"))
        if len(base) < 3:
            continue
        spaced = _SEPARATORS.sub(" ", base).strip()
        found.update({base, spaced, spaced.replace(" ", "")})
        found.update(part for part in spaced.split() if len(part) >= 3)
    return sorted((v for v in found if len(v) >= 3), key=len, reverse=True)


def reference_text(source_text: str, prohibited: Sequence[str] = ()) -> str:
    """Texto de referencia para la IA: sin menciones, enlaces, #hashtags ni el usuario, la
    etiqueta o el nombre de quien dio el permiso (con sus variantes), y recortado."""
    text = _HASHTAG.sub("", _MENTION_OR_URL.sub("", source_text))
    for variant in _variants(prohibited):
        pattern = re.compile(rf"(?<![a-z0-9]){re.escape(variant)}(?![a-z0-9])")
        chars = list(text)
        for match in pattern.finditer(_fold(text)):
            chars[match.start() : match.end()] = [" "] * (match.end() - match.start())
        text = "".join(chars)
    return " ".join(text.split())[:SOURCE_TEXT_TO_AI_CHARS]


def build_context(
    category: str,
    platforms: Sequence[Platform],
    source_text: str,
    facts: FactsProvider,
    prohibited: Sequence[str] = (),
) -> CopyContext:
    key = ContentCategoryKey(category)
    return CopyContext(
        product=ProductInfo(name=f"Línea de {CATEGORY_LABELS[category]}", category=key),
        platforms=tuple(platforms),
        file_metadata=(
            FileMetadata(
                "Referencia: no copiar ni citar",
                reference_text(source_text, prohibited),
                omit_in_record=True,
            ),
        ),
        facts=facts(),
    )


class CopyWriter:
    def __init__(
        self, copy_factory: CopyFactory, facts: FactsProvider, guard: NoCopyGuard | None = None
    ) -> None:
        self._copy_factory = copy_factory
        self._facts = facts
        self._guard = guard or NoCopyGuard()

    def write(
        self,
        session: Session,
        *,
        category: str,
        platforms: Sequence[Platform],
        source_text: str,
        prohibited: Sequence[str],
    ) -> CopyResult:
        """Variantes aprobadas por la IA y por el guardián; las rechazadas quedan con motivo.

        Los errores de la IA (``AIError``) se propagan: la pieza queda en ERROR y se reintenta.
        """
        context = build_context(category, platforms, source_text, self._facts, prohibited)
        outcome = self._copy_factory(session).generate(context)
        variants: dict[Platform, PlatformCopy] = {}
        reasons: dict[Platform, str] = {}
        for variant in outcome.approved:
            full = f"{variant.text}\n{variant.cta}\n{' '.join(variant.hashtags)}"
            problem = self._guard.check(full, source_text, prohibited)
            label = PLATFORM_LABELS[variant.platform]
            if problem is None:
                variants[variant.platform] = variant
            else:
                reasons[variant.platform] = f"{label}: texto descartado ({problem})"
        for discarded in outcome.discarded:
            label = PLATFORM_LABELS[discarded.platform]
            reasons[discarded.platform] = (
                f"{label}: texto descartado por el validador ({'; '.join(discarded.reasons)})"
            )
        return CopyResult(variants, reasons)
