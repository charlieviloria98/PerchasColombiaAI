"""Estilo de texto (``ContentCategoryKey``) para la categoría de un archivo de Drive.

El motor de textos tiene cuatro estilos fijos (Prompt maestro, sección 8): bordados, estampados,
dotaciones y camisas/polos. Las categorías salen de las carpetas de Drive del dueño y son más
finas («Gorras Bordadas», «Camisas polo bordadas», «Video Camisas Estampadas»...). Antes solo
se aceptaba un nombre idéntico a un estilo, así que ninguna carpeta real tenía texto y el
planificador descartaba todos los archivos.

``style_key_for`` NO cambia la categoría (las prioridades, la antirrepetición y las campañas la
siguen usando tal cual): solo elige con qué estilo se escribe el texto.

1. Si la categoría ya es un estilo, se usa ese (comportamiento anterior, sin cambios).
2. Si no, se busca por palabras del nombre, de la más específica a la más general:
   «polo» -> camisas/polos; «estampad…» -> estampados; «dotaci…» -> dotaciones;
   «bordad…» -> bordados.
3. Si nada coincide, ``None``: el planificador sigue diciendo que no hay estilo definido.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Final

from app.ai.models import ContentCategoryKey

#: Orden de búsqueda: la primera palabra que coincida decide (polo antes que bordado, porque
#: «camisas polo bordadas» es ante todo una polo).
_KEYWORD_PREFIXES: Final[tuple[tuple[str, ContentCategoryKey], ...]] = (
    ("polo", ContentCategoryKey.CAMISAS_POLOS),
    ("estampad", ContentCategoryKey.ESTAMPADOS),
    ("dotaci", ContentCategoryKey.DOTACIONES),
    ("bordad", ContentCategoryKey.BORDADOS),
)
_TOKEN_SPLIT: Final = re.compile(r"[^a-z0-9]+")


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


def exact_style_key(slug: str | None) -> ContentCategoryKey | None:
    """La categoría es, tal cual, uno de los estilos (``camisas-polos`` == ``camisas_polos``)."""
    if slug is None:
        return None
    try:
        return ContentCategoryKey(slug.replace("-", "_"))
    except ValueError:
        return None


def style_key_for(slug: str | None) -> ContentCategoryKey | None:
    """Estilo de texto para la categoría ``slug`` (``None`` si no se puede deducir)."""
    exact = exact_style_key(slug)
    if exact is not None or not slug:
        return exact
    tokens = [t for t in _TOKEN_SPLIT.split(_fold(slug)) if t]
    for prefix, key in _KEYWORD_PREFIXES:
        if any(token.startswith(prefix) for token in tokens):
            return key
    return None
