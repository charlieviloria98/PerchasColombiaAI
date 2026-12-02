"""``NoCopyGuard``: el texto nuevo no puede copiar el original ni dar crédito a la fuente.

Rechaza el texto si:

* coincide en 5 o más palabras seguidas con el original (normalizado: sin tildes, minúsculas);
* contiene el usuario de la fuente, su nombre visible o el de quien dio el permiso;
* trae ``@`` o frases de crédito: «vía», «créditos», «cortesía de», «repost», «regram»,
  «foto de».
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from typing import Final

SHINGLE_WORDS: Final[int] = 5
_WORD: Final[re.Pattern[str]] = re.compile(r"[a-z0-9]+")
_CREDIT: Final[re.Pattern[str]] = re.compile(
    r"\b(via|creditos?|cortesia de|repost|regram|foto de)\b"
)


def normalize(text: str) -> str:
    """Minúsculas, sin tildes y con las palabras separadas por un espacio."""
    base = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in base if not unicodedata.combining(ch)).lower()
    return " ".join(_WORD.findall(stripped))


def _shingles(words: list[str]) -> set[tuple[str, ...]]:
    return {tuple(words[i : i + SHINGLE_WORDS]) for i in range(len(words) - SHINGLE_WORDS + 1)}


class NoCopyGuard:
    def check(self, text: str, original: str, prohibidos: Iterable[str] = ()) -> str | None:
        """Motivo del rechazo (en español) o ``None`` si el texto es aceptable."""
        if "@" in text:
            return "El texto menciona una cuenta (@)."
        norm = normalize(text)
        if _CREDIT.search(norm):
            return "El texto da crédito a otra persona o cuenta."
        padded = f" {norm} "
        raw_lower = text.lower()
        for banned in prohibidos:
            clean = normalize(banned)
            if not clean:
                continue
            raw = banned.strip().lower().lstrip("@")
            if f" {clean} " in padded or (len(raw) >= 5 and raw in raw_lower):
                return "El texto nombra a la fuente o a quien dio el permiso."
        words = norm.split()
        original_words = normalize(original).split()
        if len(words) >= SHINGLE_WORDS and _shingles(words) & _shingles(original_words):
            return f"El texto copia {SHINGLE_WORDS} o más palabras seguidas del original."
        return None
