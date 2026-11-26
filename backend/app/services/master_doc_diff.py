"""Diferencias por sección entre versiones del documento maestro (T-36).

Solo las secciones SENSIBLES (precios, promociones, condiciones, contacto, restricciones,
fabricación) exigen aprobación del dueño. Los cambios descriptivos se aplican solos.
"""

from __future__ import annotations

import difflib
from dataclasses import dataclass

from app.services.master_doc_parser import SECTION_TITLES, SENSITIVE_SECTIONS, ParsedDoc


@dataclass(frozen=True)
class SectionDiff:
    section: str
    title: str
    before: list[str]
    after: list[str]
    lines: list[str]

    def to_json(self) -> dict[str, object]:
        return {
            "seccion": self.section,
            "titulo": self.title,
            "antes": self.before,
            "despues": self.after,
            "diferencias": self.lines,
        }


def _lines(text: str) -> list[str]:
    return [ln.strip() for ln in text.split("\n") if ln.strip()]


def sensitive_diff(old: ParsedDoc | None, new: ParsedDoc) -> list[SectionDiff]:
    """Cambios sensibles de ``new`` respecto de ``old`` (``None`` = sin versión aprobada previa)."""
    before_sections = old.sections if old is not None else {}
    diffs: list[SectionDiff] = []
    for key in SECTION_TITLES:
        if key not in SENSITIVE_SECTIONS:
            continue
        before = _lines(before_sections.get(key, ""))
        after = _lines(new.sections.get(key, ""))
        if before == after:
            continue
        raw = difflib.unified_diff(before, after, lineterm="", n=0)
        lines = [ln for ln in raw if not ln.startswith(("---", "+++", "@@"))]
        diffs.append(SectionDiff(key, SECTION_TITLES[key], before, after, lines))
    return diffs
