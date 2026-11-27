"""Exportación CSV segura: sin inyección de fórmulas (CSV injection / OWASP)."""

from __future__ import annotations

import csv
import io
import unicodedata
from collections.abc import Iterable, Sequence
from typing import Any, Final

_DANGEROUS_PREFIXES: Final[tuple[str, ...]] = ("=", "+", "-", "@", "\t", "\r", "\n", "|", "%")
NOT_AVAILABLE: Final[str] = "no disponible"


def safe_cell(value: Any) -> str | int | float:
    """Neutraliza fórmulas: un texto que empiece por = + - @ (o control) lleva una comilla delante.

    Se normaliza (NFKC) antes de revisar para cubrir variantes de ancho completo y se ignoran
    los espacios iniciales, que Excel también descarta. Los números no se tocan.
    """
    if value is None:
        return NOT_AVAILABLE
    if isinstance(value, bool):
        return "sí" if value else "no"
    if isinstance(value, int | float):
        return value
    text = str(value)
    probe = unicodedata.normalize("NFKC", text).lstrip("  ")
    if probe[:1] in _DANGEROUS_PREFIXES or text[:1] in _DANGEROUS_PREFIXES:
        return "'" + text
    return text


def to_csv(header: Sequence[str], rows: Iterable[Sequence[Any]]) -> str:
    """CSV con BOM UTF-8 (Excel) y todos los textos pasados por ``safe_cell``."""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, quoting=csv.QUOTE_NONNUMERIC, lineterminator="\r\n")
    writer.writerow([safe_cell(h) for h in header])
    for row in rows:
        writer.writerow([safe_cell(c) for c in row])
    return "﻿" + buffer.getvalue()
