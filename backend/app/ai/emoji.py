"""Detección de emojis y símbolos pictográficos sin dependencias externas (T-35 a).

No hay módulo ``regex`` con ``\\p{Extended_Pictographic}`` en el entorno, así que se combinan tres
capas, de modo que ninguna ruta de Unicode razonable escape:

1. Rangos explícitos de ``Extended_Pictographic`` / ``Emoji_Presentation`` / indicadores
   regionales (banderas) / modificadores de tono / etiquetas de banderas regionales.
2. Selectores de variación (U+FE00-FE0F), unión de ancho cero (U+200D) y el combinador de
   teclas (U+20E3), que forman secuencias emoji con caracteres normales (``1`` + FE0F + 20E3).
3. Cualquier carácter de la categoría Unicode ``So`` (símbolo otro) salvo una lista corta
   de símbolos tipográficos inofensivos. Esto cubre pictogramas que lleguen en versiones
   futuras de Unicode dentro de bloques ya asignados.

Se aplica sobre el texto original y sobre su normalización NFKC (para variantes de ancho
completo o compatibilidad).
"""

from __future__ import annotations

import unicodedata
from typing import Final

# (inicio, fin) inclusivos.
EMOJI_RANGES: Final[tuple[tuple[int, int], ...]] = (
    (0x00A9, 0x00A9),  # (c)
    (0x00AE, 0x00AE),  # (r)
    (0x203C, 0x203C),
    (0x2049, 0x2049),
    (0x2122, 0x2122),  # tm
    (0x2139, 0x2139),
    (0x2194, 0x2199),
    (0x21A9, 0x21AA),
    (0x2300, 0x23FF),  # técnicos varios (reloj, play, etc.)
    (0x24C2, 0x24C2),
    (0x25AA, 0x25AB),
    (0x25B6, 0x25B6),
    (0x25C0, 0x25C0),
    (0x25FB, 0x25FE),
    (0x2600, 0x27BF),  # símbolos varios y dingbats
    (0x2934, 0x2935),
    (0x2B00, 0x2BFF),  # flechas y símbolos varios (estrella, círculos)
    (0x3030, 0x3030),
    (0x303D, 0x303D),
    (0x3297, 0x3297),
    (0x3299, 0x3299),
    (0xFE00, 0xFE0F),  # selectores de variación
    (0x200D, 0x200D),  # unión de ancho cero (secuencias ZWJ)
    (0x20E3, 0x20E3),  # combinador de tecla
    (0x1F000, 0x1FAFF),  # todos los bloques de emoji, banderas (1F1E6-1F1FF), tonos (1F3FB-1F3FF)
    (0x1FB00, 0x1FBFF),
    (0xE0020, 0xE007F),  # etiquetas (banderas de subregión)
)

# Símbolos "So" permitidos en un texto comercial normal.
ALLOWED_SYMBOLS: Final[frozenset[str]] = frozenset({"°", "№"})  # grado, numero


def _in_ranges(code: int) -> bool:
    return any(lo <= code <= hi for lo, hi in EMOJI_RANGES)


def is_emoji_char(ch: str) -> bool:
    """True si el carácter es (o forma parte de) un emoji o pictograma."""
    if ch in ALLOWED_SYMBOLS:
        return False
    return _in_ranges(ord(ch)) or unicodedata.category(ch) == "So"


def find_emojis(text: str) -> list[str]:
    """Caracteres emoji/pictográficos presentes (sin duplicados, en orden de aparición)."""
    found: dict[str, None] = {}
    for candidate in (text, unicodedata.normalize("NFKC", text)):
        for ch in dict.fromkeys(candidate):  # únicos, en orden: lineal y rápido
            if is_emoji_char(ch):
                found.setdefault(ch)
    return list(found)


def has_emoji(text: str) -> bool:
    return bool(find_emojis(text))
