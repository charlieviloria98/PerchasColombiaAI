"""Parser y validador del documento maestro comercial (texto plano exportado de Google Docs).

El documento es contenido NO CONFIABLE (T-34, T-36): este módulo solo lo convierte en datos.
Nada de lo que diga el texto se interpreta como instrucción. Los datos verificables (precios,
promociones, teléfonos, correos, sitios) salen SOLO de líneas con formato estricto; una línea
que no cumple el formato produce un error de validación (y se conserva la última versión
válida), nunca se "adivina".

Plantilla documentada en ``docs/integracion-google.md``.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Final
from urllib.parse import urlsplit

SECTION_TITLES: Final[dict[str, str]] = {
    "identidad": "Identidad",
    "servicios_bordado": "Servicios de bordado",
    "estampados_tecnicas": "Estampados y técnicas",
    "dotaciones": "Dotaciones",
    "camisas_polos": "Camisas y polos",
    "otros_productos": "Otros productos",
    "fabricacion": "Características de fabricación",
    "contacto": "Contacto",
    "precios": "Precios autorizados",
    "condiciones": "Condiciones comerciales",
    "promociones": "Promociones activas",
    "restricciones": "Restricciones y mensajes de marca",
}

#: Secciones cuyo cambio exige la aprobación del dueño (T-36, C-03). Constante fácil de ajustar.
SENSITIVE_SECTIONS: Final[frozenset[str]] = frozenset(
    {"precios", "promociones", "condiciones", "contacto", "restricciones", "fabricacion"}
)
REQUIRED_SECTIONS: Final[frozenset[str]] = frozenset({"identidad"})

_ALIASES: Final[dict[str, str]] = {
    "identidad": "identidad",
    "identidad y descripcion del negocio": "identidad",
    "identidad y descripcion": "identidad",
    "servicios de bordado": "servicios_bordado",
    "bordados": "servicios_bordado",
    "estampados y tecnicas": "estampados_tecnicas",
    "estampados y tecnicas disponibles": "estampados_tecnicas",
    "estampados": "estampados_tecnicas",
    "dotaciones": "dotaciones",
    "dotaciones empresariales": "dotaciones",
    "camisas y polos": "camisas_polos",
    "otros productos": "otros_productos",
    "caracteristicas de fabricacion": "fabricacion",
    "fabricacion": "fabricacion",
    "contacto": "contacto",
    "informacion de contacto": "contacto",
    "precios autorizados": "precios",
    "precios": "precios",
    "condiciones comerciales": "condiciones",
    "promociones activas": "promociones",
    "promociones": "promociones",
    "vigencia de campanas": "promociones",
    "restricciones y mensajes de marca": "restricciones",
    "restricciones": "restricciones",
}

_MONTHS: Final[dict[str, int]] = {
    "enero": 1,
    "febrero": 2,
    "marzo": 3,
    "abril": 4,
    "mayo": 5,
    "junio": 6,
    "julio": 7,
    "agosto": 8,
    "septiembre": 9,
    "setiembre": 9,
    "octubre": 10,
    "noviembre": 11,
    "diciembre": 12,
}

_CONTROL_AND_BIDI = re.compile(
    "[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f-\u009f"
    "\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]"
)
_BULLET = re.compile(r"^\s*(?:[-*•·●▪]|\d+[.)])\s+")
_HEADING_PREFIX = re.compile(r"^\s*(?:#+\s*|\d+[.)]\s+)")
_NONE_TEXT = re.compile(r"^(?:ninguno|ninguna|no hay|sin\s+\w+|no aplica|n/?a)\b")
_EMAIL = re.compile(r"^[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9.\-]{1,190}\.[A-Za-z]{2,24}$")
_DOMAIN = re.compile(r"^(?:[a-z0-9](?:[a-z0-9\-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$")
_MENTION = re.compile(r"^@[A-Za-z0-9._]{2,30}$")
_AMOUNT = re.compile(
    r"""^(?P<desde>desde\s+)?\$?\s*
        (?P<num>\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+(?:,\d{1,2})?)
        \s*(?:cop|pesos(?:\s+colombianos)?)?\s*
        (?P<suf>c/u|por\s+unidad|por\s+prenda|la\s+unidad|cada\s+una|cada\s+uno)?\s*$""",
    re.IGNORECASE | re.VERBOSE,
)
_DATE_TOKEN = re.compile(
    r"(?P<iso>\d{4}-\d{2}-\d{2})|(?P<dmy>\d{1,2}/\d{1,2}/\d{4})"
    r"|(?P<long>\d{1,2}\s+de\s+[a-z]+\s+de\s+\d{4})"
)

MIN_PRICE_COP: Final[int] = 100
MAX_PRICE_COP: Final[int] = 500_000_000
MAX_PROMO_DAYS: Final[int] = 366


def fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


def normalize_text(raw: str) -> str:
    """NFC, sin BOM/control/bidi, saltos normalizados, espacios finales fuera."""
    text = unicodedata.normalize("NFC", raw)
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace(" ", " ")
    text = text.replace("\t", " ")
    text = _CONTROL_AND_BIDI.sub("", text)
    lines = [line.rstrip() for line in text.split("\n")]
    out: list[str] = []
    blank = 0
    for line in lines:
        if line.strip():
            blank = 0
            out.append(line)
        else:
            blank += 1
            if blank <= 1:
                out.append("")
    return "\n".join(out).strip()


def format_cop(amount: int) -> str:
    return f"${amount:,}".replace(",", ".") + " COP"


@dataclass
class ParsedDoc:
    sections: dict[str, str] = field(default_factory=dict)
    prices: list[dict[str, Any]] = field(default_factory=list)
    promotions: list[dict[str, Any]] = field(default_factory=list)
    contact: dict[str, Any] = field(
        default_factory=lambda: {
            "telefonos": [],
            "correos": [],
            "sitios": [],
            "menciones": [],
            "otros": [],
        }
    )
    conditions: list[str] = field(default_factory=list)
    materials: list[str] = field(default_factory=list)
    restrictions: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        return not self.errors

    def to_json(self) -> dict[str, Any]:
        return {
            "schema": 1,
            "sections": self.sections,
            "prices": self.prices,
            "promotions": self.promotions,
            "contact": self.contact,
            "conditions": self.conditions,
            "materials": self.materials,
            "restrictions": self.restrictions,
            "warnings": self.warnings,
        }

    @classmethod
    def from_json(cls, data: dict[str, Any] | None) -> ParsedDoc:
        data = data or {}
        doc = cls()
        doc.sections = {str(k): str(v) for k, v in (data.get("sections") or {}).items()}
        doc.prices = list(data.get("prices") or [])
        doc.promotions = list(data.get("promotions") or [])
        doc.contact = data.get("contact") or doc.contact
        doc.conditions = [str(x) for x in data.get("conditions") or []]
        doc.materials = [str(x) for x in data.get("materials") or []]
        doc.restrictions = [str(x) for x in data.get("restrictions") or []]
        doc.warnings = [str(x) for x in data.get("warnings") or []]
        return doc


# ===================================================================================== secciones
def _heading_key(line: str) -> str | None:
    stripped = line.strip()
    if not stripped or len(stripped) > 80:
        return None
    candidate = _HEADING_PREFIX.sub("", stripped).strip().rstrip(":").strip()
    return _ALIASES.get(fold(candidate))


def split_sections(text: str, errors: list[str]) -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in text.split("\n"):
        key = _heading_key(line)
        if key is not None:
            if key in sections:
                errors.append(
                    f"La sección «{SECTION_TITLES[key]}» aparece más de una vez en el documento."
                )
                current = None
                continue
            sections[key] = []
            current = key
            continue
        if current is not None:
            sections[current].append(line)
    return sections


def _clean_lines(lines: list[str]) -> list[str]:
    return [_BULLET.sub("", ln).strip() for ln in lines if ln.strip()]


def _is_none_marker(lines: list[str]) -> bool:
    return len(lines) == 1 and _NONE_TEXT.match(fold(lines[0])) is not None


# ======================================================================================= precios
def parse_amount(raw: str) -> tuple[int, str, str] | None:
    """``(monto_cop, prefijo, sufijo)`` o ``None`` si el formato no es válido."""
    match = _AMOUNT.match(raw.strip())
    if match is None:
        return None
    num = match.group("num")
    integer, _, decimals = num.partition(",")
    if decimals.strip("0"):
        return None  # los precios deben ser en pesos enteros
    amount = int(integer.replace(".", ""))
    prefix = "desde " if match.group("desde") else ""
    suffix = match.group("suf")
    return amount, prefix, (" " + re.sub(r"\s+", " ", suffix.lower())) if suffix else ""


def parse_prices(lines: list[str], doc: ParsedDoc) -> None:
    items = _clean_lines(lines)
    if not items or _is_none_marker(items):
        return
    seen: dict[str, int] = {}
    for line in items:
        item, sep, amount_text = line.partition(":")
        if not sep:
            item, sep, amount_text = line.partition("|")
        item = item.strip()
        parsed = parse_amount(amount_text) if sep and item else None
        if parsed is None:
            doc.errors.append(
                f"Precio no reconocido: «{line[:80]}». Use «Producto: $12.500 COP» "
                "(pesos enteros, con punto para los miles)."
            )
            continue
        amount, prefix, suffix = parsed
        if not MIN_PRICE_COP <= amount <= MAX_PRICE_COP:
            doc.errors.append(f"Precio fuera de rango para «{item[:60]}»: {format_cop(amount)}.")
            continue
        key = fold(item)
        if key in seen and seen[key] != amount:
            doc.errors.append(f"El producto «{item[:60]}» tiene dos precios distintos.")
            continue
        seen[key] = amount
        doc.prices.append(
            {
                "producto": item[:120],
                "monto_cop": amount,
                "texto": f"{item[:120]}: {prefix}{format_cop(amount)}{suffix}",
            }
        )


# ==================================================================================== promociones
def _parse_date(token: re.Match[str]) -> date | None:
    try:
        if token.group("iso"):
            y, m, d = (int(p) for p in token.group("iso").split("-"))
        elif token.group("dmy"):
            d, m, y = (int(p) for p in token.group("dmy").split("/"))
        else:
            parts = token.group("long").split()
            d, month_name, y = int(parts[0]), parts[2], int(parts[4])
            m = _MONTHS.get(month_name, 0)
        return date(y, m, d)
    except (ValueError, KeyError):
        return None


_PROMO_KEYS: Final[dict[str, str]] = {
    "promocion": "titulo",
    "nombre": "titulo",
    "titulo": "titulo",
    "condiciones": "condiciones",
    "condicion": "condiciones",
    "vigencia": "vigencia",
    "vigente": "vigencia",
    "validez": "vigencia",
    "valida": "vigencia",
}


def _split_blocks(lines: list[str]) -> list[list[str]]:
    blocks: list[list[str]] = [[]]
    for line in lines:
        if line.strip():
            blocks[-1].append(line.strip())
        elif blocks[-1]:
            blocks.append([])
    return [b for b in blocks if b]


def parse_promotions(lines: list[str], doc: ParsedDoc, today: date) -> None:
    if not any(ln.strip() for ln in lines) or _is_none_marker(_clean_lines(lines)):
        return
    for block in _split_blocks(lines):
        fields: dict[str, str] = {}
        last: str | None = None
        for raw in block:
            line = _BULLET.sub("", raw)
            key_text, sep, value = line.partition(":")
            key = _PROMO_KEYS.get(fold(key_text.strip())) if sep else None
            if key is not None:
                if key in fields:
                    doc.errors.append(f"Una promoción repite el campo «{key_text.strip()}».")
                fields[key] = value.strip()
                last = key
            elif last is not None and not sep:
                fields[last] = f"{fields[last]} {line.strip()}".strip()  # línea de continuación
            else:
                doc.errors.append(
                    f"Línea de promoción no reconocida: «{line[:80]}». Use Promoción:, "
                    "Condiciones: y Vigencia:."
                )
        if not fields:
            continue
        title = fields.get("titulo", "")
        conditions = fields.get("condiciones", "")
        vigencia = fields.get("vigencia", "")
        label = title[:60] or "(sin nombre)"
        if not title or not conditions or not vigencia:
            doc.errors.append(
                f"La promoción «{label}» debe tener Promoción, Condiciones y Vigencia."
            )
            continue
        dates = [d for d in (_parse_date(m) for m in _DATE_TOKEN.finditer(fold(vigencia))) if d]
        raw_count = len(list(_DATE_TOKEN.finditer(fold(vigencia))))
        if raw_count != 2 or len(dates) != 2:
            doc.errors.append(
                f"La vigencia de «{label}» debe tener dos fechas válidas "
                "(por ejemplo 2026-12-01 a 2026-12-24)."
            )
            continue
        start, end = dates
        if end < start:
            doc.errors.append(f"La vigencia de «{label}» termina antes de empezar.")
            continue
        if (end - start) > timedelta(days=MAX_PROMO_DAYS):
            doc.warnings.append(f"La vigencia de «{label}» dura más de un año; revísela.")
        expired = end < today
        if expired:
            doc.warnings.append(f"La promoción «{label}» ya venció y no se usará.")
        doc.promotions.append(
            {
                "titulo": title[:200],
                "condiciones": conditions[:1000],
                "desde": start.isoformat(),
                "hasta": end.isoformat(),
                "vencida": expired,
            }
        )


# ======================================================================================= contacto
_CONTACT_KEYS: Final[dict[str, str]] = {
    "telefono": "telefonos",
    "tel": "telefonos",
    "celular": "telefonos",
    "whatsapp": "telefonos",
    "correo": "correos",
    "email": "correos",
    "correo electronico": "correos",
    "sitio web": "sitios",
    "sitio": "sitios",
    "web": "sitios",
    "pagina web": "sitios",
    "instagram": "menciones",
    "facebook": "menciones",
    "tiktok": "menciones",
}


def _valid_phone(value: str) -> bool:
    digits = re.sub(r"\D", "", value)
    if len(digits) == 12 and digits.startswith("57"):
        return True
    return len(digits) in (7, 10) and not digits.startswith("0")


def _host_of(value: str) -> str | None:
    text = value.strip()
    if "//" not in text:
        text = "https://" + text
    try:
        host = (urlsplit(text).hostname or "").lower().removeprefix("www.")
    except ValueError:
        return None
    return host if _DOMAIN.match(host) else None


def parse_contact(lines: list[str], doc: ParsedDoc) -> None:
    for line in _clean_lines(lines):
        key_text, sep, value = line.partition(":")
        value = value.strip()
        if not sep or not value:
            doc.errors.append(
                f"Línea de contacto no reconocida: «{line[:80]}». Use «Clave: valor»."
            )
            continue
        kind = _CONTACT_KEYS.get(fold(key_text.strip()))
        contact = doc.contact
        if kind == "telefonos":
            for phone in (p.strip() for p in re.split(r"[;,/]", value) if p.strip()):
                if _valid_phone(phone):
                    contact["telefonos"].append(phone)
                else:
                    doc.errors.append(f"Teléfono no válido: «{phone[:40]}».")
        elif kind == "correos":
            for mail in (m.strip() for m in re.split(r"[;, ]", value) if m.strip()):
                if _EMAIL.match(mail):
                    contact["correos"].append(mail.lower())
                else:
                    doc.errors.append(f"Correo no válido: «{mail[:60]}».")
        elif kind == "sitios":
            host = _host_of(value)
            if host:
                contact["sitios"].append(host)
            else:
                doc.errors.append(f"Sitio web no válido: «{value[:60]}».")
        elif kind == "menciones":
            handle = (
                value
                if value.startswith("@")
                else "@" + value.removeprefix("https://").split("/")[-1]
            )
            if _MENTION.match(handle):
                contact["menciones"].append(handle)
            else:
                doc.errors.append(f"Usuario de red social no válido: «{value[:40]}».")
        else:
            contact["otros"].append({"clave": key_text.strip()[:40], "valor": value[:200]})


# ===================================================================================== principal
def parse_master_document(raw_text: str, *, today: date) -> ParsedDoc:
    """Convierte el texto exportado en datos estructurados y los valida."""
    text = normalize_text(raw_text)
    doc = ParsedDoc()
    sections = split_sections(text, doc.errors)
    if not sections:
        doc.errors.append(
            "No se reconoció ninguna sección. Use los títulos de la plantilla "
            "(Identidad, Contacto, Precios autorizados...)."
        )
        return doc
    for key in SECTION_TITLES:
        lines = sections.get(key)
        if lines is None:
            if key in REQUIRED_SECTIONS:
                doc.errors.append(f"Falta la sección obligatoria «{SECTION_TITLES[key]}».")
            else:
                doc.warnings.append(
                    f"Falta la sección «{SECTION_TITLES[key]}»; la IA omitirá esa información."
                )
            continue
        body = "\n".join(lines).strip()
        doc.sections[key] = body
        if not body:
            doc.warnings.append(f"La sección «{SECTION_TITLES[key]}» está vacía.")
    parse_prices(sections.get("precios", []), doc)
    parse_promotions(sections.get("promociones", []), doc, today)
    parse_contact(sections.get("contacto", []), doc)
    doc.conditions = [ln[:300] for ln in _clean_lines(sections.get("condiciones", []))]
    doc.restrictions = [ln[:300] for ln in _clean_lines(sections.get("restricciones", []))]
    for line in _clean_lines(sections.get("fabricacion", [])):
        key_text, sep, value = line.partition(":")
        if sep and fold(key_text.strip()) in ("materiales", "material"):
            parts = re.split(r"[,;]|\sy\s", value)
            doc.materials.extend(p.strip()[:60] for p in parts if p.strip())
    return doc
