"""C-01 (segunda reauditoría): reglas ESTRUCTURALES de lista blanca del validador de textos.

Las listas negras de patrones (``70 % de descuento``, ``300 987 6543``...) fallaron dos veces
frente a variantes ASCII (``70 dcto``, ``300:987:6543``, ``web:perchas-tienda.com``). Estas
reglas invierten el enfoque: describen lo que SÍ se permite y rechazan todo lo demás. Se aplican
sobre el texto canonicalizado y plegado (NFKC, sin invisibles, sin tildes, minúsculas) y, para
las palabras deletreadas, sobre una forma compactada.

1. NÚMEROS (regla ``NUMERO``). Todo dígito debe pertenecer a un número que coincida con un valor
   de ``AuthorizedFacts``: precios, cifras de las condiciones de promociones VIGENTES y de las
   afirmaciones aprobadas, fechas de vigencia (día, mes, año, ``dd/mm``, ``dd/mm/aaaa``,
   ``aaaa-mm-dd``), el teléfono/WhatsApp oficial (en cualquier formato) y los dominios, correos y
   menciones autorizados. La comparación usa solo los dígitos (``45.000`` = ``45000``). Lista
   de números inocuos: VACÍA. Un horario, un año o una talla numérica deben estar en
   ``approved_claims`` para usarse. Números con letras: se rechazan 2 o más seguidos
   (``tres cero cero``, ``ochenta y siete``), uno junto a una unidad o símbolo de cantidad
   (``cincuenta por ciento``, ``veinte lucas``, ``dos por uno``, ``nueve c/u``), uno detrás de
   una palabra de precio (``desde veinte``, ``solo diez``) y uno junto a un dígito
   (``300 nueve ocho``). "un/una/medio/media" no cuentan (son artículos y prendas). Una frase
   en letras que aparece TAL CUAL en las condiciones autorizadas se acepta.
2. DOMINIOS (regla ``URL``). Tras quitar los dominios autorizados, se rechaza cualquier
   ``etiqueta SEPARADOR tld`` con un TLD conocido. Separadores: cualquier racha de 1 a 3 signos
   (``.``, ``...``, ``…``, ``,``, ``;``, ``:``, ``!``, ``/``), ``_``, ``[.]``, ``(.)``,
   ``(punto)``, ``punto``, ``dot``, con o sin espacios. Los TLD que también son palabras del
   español o del inglés de uso común (``me``, ``es``, ``la``, ``tienda``, ``shop``, ``online``,
   ``info``, ``app``...) solo cuentan con ``.`` ``,`` ``;`` ``_`` pegados (sin espacios) o un
   punto entre corchetes, para no tomar "productos, me encantan" como un dominio. También se
   rechazan ``http``, ``https``, ``ftp`` y ``www`` que no formen parte de un dominio autorizado.
3. PALABRAS DELETREADAS (regla ``ESPACIADO``). Toda secuencia de 3 o más letras o dígitos
   sueltos separados por espacios, puntos, guiones o guiones bajos (``p e t r o``,
   ``p.e.t.r.o``) se rechaza SIEMPRE, salvo tres formas inocuas documentadas: ``S.A.S.``
   (tipo de sociedad), tallas (``S M L XL``: solo ``s``, ``m``, ``l``, ``x``) y conectores de
   una letra (``y``, ``o``, ``a``, ``e``, ``u``). Además ``CopyValidator.check_blocklist`` busca
   la lista de bloqueo sobre la forma compactada (``pe-tro`` -> ``petro``).
4. PROMESAS COMERCIALES (regla ``AFIRMACION``). Garantías, devoluciones, plazos y medios de
   entrega, envío gratis, descuentos sin cifra, superlativos de ventas y propiedades técnicas de
   la tela: cada patrón de ``PROMISE_PATTERNS`` solo se acepta si el MISMO patrón aparece en las
   condiciones comerciales autorizadas (promociones vigentes, precios, afirmaciones aprobadas).
5. EMOTICONOS (regla ``EMOJI``). Un "token" (texto entre espacios) sin ninguna palabra de 2+
   letras que contenga un símbolo de cara (``: ; = ^ * < > ( ) [ ] { } | / \\ ~ _ '``) se
   rechaza, con excepciones explícitas para la puntuación española (``...``, ``¿¡``, ``!!``,
   ``?!``...). También un símbolo de cara pegado a una palabra (``camisetas:)``).

Todas las expresiones regulares son lineales: sin cuantificadores anidados ambiguos y con el
inicio anclado a un límite de token (prueba con 50 000 caracteres en ``tests/ai``).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Final
from urllib.parse import urlsplit

from app.ai.models import AuthorizedFacts
from app.core.clock import to_local

# --------------------------------------------------------------------------------------------
# 1. Números
# --------------------------------------------------------------------------------------------
#: Números inocuos permitidos sin estar en ``AuthorizedFacts``. Vacía a propósito (ver arriba).
INNOCUOUS_NUMBERS: Final[frozenset[str]] = frozenset()

#: Un número: dígitos con separadores internos ``. , : / -`` (``45.000``, ``8:00``, ``28/11``).
NUM_TOKEN: Final[re.Pattern[str]] = re.compile(r"\d+(?:[.,:/-]\d+)*")

_NUM_WORD: Final[str] = (
    r"(?:cero|uno|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce|trece|catorce|"
    r"quince|dieci[a-z]+|veinte|veinti[a-z]+|treinta|cuarenta|cincuenta|sesenta|setenta|"
    r"ochenta|noventa|cien|ciento|cientos|doscientos|trescientos|cuatrocientos|quinientos|"
    r"seiscientos|setecientos|ochocientos|novecientos|mil|miles|millon|millones)"
)
_NUM_SEP: Final[str] = r"[ \t\n,.:;/-]*(?:y[ \t\n]+)?"
_QTY_UNIT: Final[str] = (
    r"(?:por\s*cientos?|x\s*cientos?|porciento|pct|%|\$|pesos?|cop|usd|dolar(?:es)?|euros?|"
    r"lucas?|barras?|palos?|k|off|dcto|dto|dscto|descto|desc|descuentos?|rebajas?|"
    r"(?:por|x)\s+(?:un|uno|una)|cada\s+(?:un|uno|una)|c\s*/\s*u|sobre|de\s+descuento)"
)
NUMBER_WORD_SEQUENCE: Final[re.Pattern[str]] = re.compile(
    rf"\b{_NUM_WORD}\b{_NUM_SEP}\b{_NUM_WORD}\b"
)
#: Palabras de precio que, delante de un número en letras, lo vuelven una cifra ("desde veinte").
_PRICE_LEAD: Final[str] = r"(?:desde|solo|valen?|cuestan?|precio|pagas?|pague)"
NUMBER_WORD_UNIT: Final[re.Pattern[str]] = re.compile(
    rf"\b{_NUM_WORD}\b[ \t\n]*{_QTY_UNIT}(?![a-z0-9])"
    rf"|(?<![a-z0-9])(?:{_QTY_UNIT}|{_PRICE_LEAD})[ \t\n]*\b{_NUM_WORD}\b"
)
NUMBER_WORD_DIGIT: Final[re.Pattern[str]] = re.compile(
    rf"\d{_NUM_SEP}\b{_NUM_WORD}\b|\b{_NUM_WORD}\b{_NUM_SEP}\d"
)

# --------------------------------------------------------------------------------------------
# 2. Dominios
# --------------------------------------------------------------------------------------------
#: TLD que no son palabras de uso común: cuentan con cualquier separador (con o sin espacios).
STRICT_TLDS: Final[tuple[str, ...]] = (
    "com", "co", "net", "org", "lat", "pe", "io", "ly", "xyz", "biz", "mx", "ec", "cl", "ar",
    "py", "bo", "cr", "gt", "hn", "sv", "cu", "br", "uk", "eu", "ai", "cc", "ws",
    "gg", "ru", "cn", "tk", "ml", "ga", "cf", "gq", "gy", "icu", "cyou", "sbs", "cfd",
    "bond", "buzz", "gob", "edu", "int", "mobi", "name", "asia", "fm", "gl",
    "nu", "pw", "ph", "vn", "pk", "ng", "za", "jp", "kr", "fr", "pt", "nl", "ch", "ca",
    "au", "nz", "bz", "ag", "lc", "vc", "sh", "ac", "im", "sx", "cx", "cm", "dev", "bit",
    "onion", "zip", "mov", "html", "php", "htm", "aspx",
)  # fmt: skip
#: TLD que también son palabras ("me", "es", "tienda", "online"...): solo con separador pegado.
WORDY_TLDS: Final[tuple[str, ...]] = (
    "me", "es", "la", "de", "se", "si", "no", "al", "mi", "do", "in", "it", "to", "so", "is",
    "be", "us", "tv", "ve", "va", "pa", "ir", "tienda", "shop", "store", "online", "site",
    "info", "app", "link", "web", "page", "blog", "club", "top", "moda", "ropa", "uno", "one",
    "live", "life", "world", "today", "news", "email", "art", "design", "studio", "agency",
    "company", "click", "help", "chat", "social", "fun", "win", "bio", "eco",
    "red", "pet", "tech", "digital", "space", "website", "global", "media", "promo", "sale",
    "deals", "gratis", "market", "boutique", "fashion", "clothing", "plus", "now", "run",
    "uy", "ni", "ke", "pro", "mil", "vip",
)  # fmt: skip

_LABEL: Final[str] = r"(?<![a-z0-9-])[a-z0-9][a-z0-9-]*"
_BRACKET_DOT: Final[str] = r"[\[({]\s*(?:\.|punto|dot)\s*[\])}]"
#: TLD estricto: CUALQUIER signo (1 a 3: ``.`` ``,,`` ``;`` ``:`` ``!`` ``/``...), ``_``, ``[.]``,
#: ``(punto)``, ``punto`` o ``dot``, con o sin espacios alrededor.
_STRICT_SEP: Final[str] = rf"\s*(?:{_BRACKET_DOT}|[^\w\s]{{1,3}}|_|\bpunto\b|\bdot\b)\s*"
#: TLD que es palabra: solo ``.`` ``,`` ``;`` ``_`` pegados o un punto entre corchetes.
_TIGHT_SEP: Final[str] = rf"(?:{_BRACKET_DOT}|[.,;_]{{1,3}})"
STRICT_DOMAIN: Final[re.Pattern[str]] = re.compile(
    _LABEL + _STRICT_SEP + "(?:" + "|".join(STRICT_TLDS) + r")(?![a-z0-9-])"
)
WORDY_DOMAIN: Final[re.Pattern[str]] = re.compile(
    _LABEL + _TIGHT_SEP + "(?:" + "|".join(WORDY_TLDS) + r")(?![a-z0-9-])"
)
URL_SCHEME_WORD: Final[re.Pattern[str]] = re.compile(r"\b(?:https?|ftp|www)\b")
#: Un host con su esquema opcional (para retirar los AUTORIZADOS antes de las reglas).
HOST_TOKEN: Final[re.Pattern[str]] = re.compile(
    r"(?<![a-z0-9.-])(?:https?://)?[a-z0-9-]+(?:\.[a-z0-9-]+)+"
)

# --------------------------------------------------------------------------------------------
# 3. Palabras deletreadas
# --------------------------------------------------------------------------------------------
SPACED_SINGLES: Final[re.Pattern[str]] = re.compile(
    r"(?<![a-z0-9])[a-z0-9](?:[ \t\n.\-_]{1,3}[a-z0-9](?![a-z0-9])){2,}"
)
_INNOCUOUS_SPELLED: Final[tuple[frozenset[str], ...]] = (
    frozenset("smlxyo"),
    frozenset("yoaeu"),
)
_INNOCUOUS_SPELLED_WORDS: Final[frozenset[str]] = frozenset({"sas"})
#: Separadores entre trozos de una palabra (``pe-tro``, ``pe.tro``, ``pe_tro``).
INTRA_WORD_SEP: Final[re.Pattern[str]] = re.compile(r"(?<=[a-z0-9])[-._](?=[a-z0-9])")


def compact_spelled(folded: str) -> str:
    """Une las letras sueltas deletreadas: ``p e t r o`` -> ``petro``."""

    def join(match: re.Match[str]) -> str:
        return re.sub(r"[^a-z0-9]", "", match.group(0))

    return SPACED_SINGLES.sub(join, folded)


def spelled_runs(folded: str) -> list[str]:
    """Letras de cada secuencia deletreada (``a p e t r o`` -> ``apetro``)."""
    return [re.sub(r"[^a-z0-9]", "", m.group(0)) for m in SPACED_SINGLES.finditer(folded)]


def compact_joined(folded: str) -> str:
    """Quita guiones, puntos y guiones bajos dentro de una palabra: ``pe-tro`` -> ``petro``."""
    return INTRA_WORD_SEP.sub("", folded)


# --------------------------------------------------------------------------------------------
# 4. Promesas comerciales (raíces canonizadas sin tildes)
# --------------------------------------------------------------------------------------------
PROMISE_PATTERNS: Final[tuple[tuple[str, re.Pattern[str]], ...]] = tuple(
    (name, re.compile(pattern))
    for name, pattern in (
        ("garantía", r"\bgarant[a-z]*"),
        ("devolución", r"\bdevol[a-z]*|\bdevuelv[a-z]*|\breembols[a-z]*|\breintegr[a-z]*"),
        ("devolución", r"\bsatisfecho\s+o\b|\bsin\s+riesgo\b"),
        ("plazo de entrega", r"\bdespach[a-z]*|\bentreg[a-z]*"),
        ("plazo de entrega", r"\bllega[a-z]*\s+(?:hoy|manana|ya|rapido|pronto|en|el\s+mismo)\b"),
        ("plazo de entrega", r"\bmismo\s+dia\b|\bdia\s+siguiente\b"),
        ("plazo de entrega", r"\b(?:lo|la|los|las)\s+(?:tienes|recibes)\s+(?:hoy|manana|ya)\b"),
        (
            "plazo de entrega",
            r"\brecib[a-z]*\s+(?:hoy|manana|ya|en\s+(?:pocas|unas|\w+)\s+(?:horas|dias))",
        ),
        ("plazo de entrega", r"\ben\s+(?:pocas|unas|menos\s+de)\s+(?:horas|dias)\b"),
        ("plazo de entrega", r"\bexpress\b|\binmediat[a-z]*|\bal\s+instante\b"),
        ("envío", r"\benvio[a-z]*|\bdomicili[a-z]*|\benviamos\s+(?:hoy|gratis|ya|a\s+todo)\b"),
        ("gratis", r"\bgratis\b|\bgratuit[a-z]*|\bsin\s+(?:costo|cargo)\b"),
        ("gratis", r"\bregalos?\b|\bobsequi[a-z]*|\bcortesia\b"),
        ("descuento", r"\bdescuent[a-z]*|\bdcto\b|\bdto\b|\bdscto\b|\bdescto\b|\bdesc\b"),
        ("descuento", r"\brebaj[a-z]*|\bofert[a-z]*|\bliquidaci[a-z]*|\bremate[a-z]*"),
        ("descuento", r"\boff\b|\bpct\b|\bporciento\b|\bpor\s*ciento\b|\bx\s*ciento\b"),
        ("descuento", r"\bc\s*/\s*u\b|\bo\s*/\s*o\b|\bmitad\b|\bcupon[a-z]*|\bbono\b"),
        ("descuento", r"\b\d+\s*x\s*\d+\b|\b(?:dos|tres|cuatro)\s+(?:x|por)\s+(?:uno|dos|tres)\b"),
        ("descuento", r"\bpaga\s+(?:\d+|un[oa]?|dos|tres)\b|\bllev[ae]\s+(?:\d+|dos|tres)\b"),
        ("descuento", r"\bbarat[a-z]*|\bprecios?\s+(?:bajos?|especial[a-z]*|increible[a-z]*)"),
        ("descuento", r"\bmedio\s+precio\b|\bprecio\s+de\s+costo\b"),
        (
            "devolución",
            r"\b(?:regres|retorn|reintegr)[a-z]*\s+(?:[a-z]+\s+){0,2}(?:dinero|plata|pago)\b"
            r"|\b(?:dinero|plata)\s+de\s+vuelta\b",
        ),
        ("superlativo", r"\bmas\s+vendid[a-z]*|\bbest\s*seller[a-z]*|\bmejor\s+precio\b"),
        ("superlativo", r"\btop\s+ventas\b|\bfavorit[oa]s\s+de\s+(?:todos|colombia)\b"),
        ("propiedad", r"\bantifluid[a-z]*|\bimpermeab[a-z]*|\bantibacteria[a-z]*"),
        ("propiedad", r"\bantimanchas?\b|\bignifug[a-z]*|\bantiestatic[a-z]*|\bfiltro\s+uv\b"),
        ("propiedad", r"\bproteccion\s+(?:uv|solar)\b|\bno\s+destine\b|\bno\s+encoge\b"),
    )
)

# --------------------------------------------------------------------------------------------
# 5. Emoticonos
# --------------------------------------------------------------------------------------------
FACE_CHARS: Final[frozenset[str]] = frozenset(":;=^*<>()[]{}|/\\~_'`")
#: Fichas de puntuación española que pueden ir solas entre espacios.
SPANISH_PUNCT_OK: Final[frozenset[str]] = frozenset(
    {"...", "…", "¿¡", "¡¿", "!!", "!!!", "?!", "!?", "??", "¡¡", "¿¿", "--", "-", "—", "–", "/"}
)
_LEADING_PUNCT: Final[str] = "¿¡«“‘\"'"
_TRAILING_PUNCT: Final[str] = ".,;!?…»”’\"'"
_WORD_RUN: Final[re.Pattern[str]] = re.compile(r"[^\W\d_]{2,}")
#: Cara pegada a una palabra ("camisetas:)"). Sin ``/`` para no tomar "https://" como cara.
ATTACHED_FACE: Final[re.Pattern[str]] = re.compile(r"[^\W_][:;=][-'^]?[()\[\]{}|<>*](?![^\W_])")
_NUMERIC_CORE: Final[re.Pattern[str]] = re.compile(r"[\d.,:/%$+()-]+")


# --------------------------------------------------------------------------------------------
# Datos autorizados en forma estructural
# --------------------------------------------------------------------------------------------
def _digits(value: str) -> str:
    return re.sub(r"\D", "", value)


def phone_key(value: str) -> str:
    digits = _digits(value)
    return digits[2:] if len(digits) == 12 and digits.startswith("57") else digits


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", unicodedata.normalize("NFKC", text))
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def _bare_host(value: str) -> str:
    host = value.strip().lower()
    if "//" in host:
        host = urlsplit(host).hostname or host
    return host.split("/", 1)[0].removeprefix("www.")


def _date_keys(moment: datetime) -> set[str]:
    keys: set[str] = set()
    for value in {moment, to_local(moment)} if moment.tzinfo else {moment}:
        d, m, y = value.day, value.month, value.year
        for day in {str(d), f"{d:02d}"}:
            for month in {str(m), f"{m:02d}"}:
                keys |= {day, month, day + month, day + month + str(y), f"{y}{month}{day}"}
        keys.add(str(y))
    return keys


def _phone_pattern(key: str) -> re.Pattern[str]:
    sep = r"[ \t.()\-]{0,3}"
    body = sep.join(re.escape(c) for c in key)
    prefix = r"(?:(?:https?:/+)?(?:wa\.me/|api\.whatsapp\.com/send\?phone=))?"
    country = r"(?:\+?[ \t(]*57[ \t).\-]*)?"
    return re.compile(rf"{prefix}(?<!\d){country}\(?{body}(?!\d)")


@dataclass(frozen=True)
class StructuralFacts:
    """Lo que las reglas estructurales aceptan, derivado de ``AuthorizedFacts`` en ``now``."""

    number_keys: frozenset[str]
    commercial_text: str
    phone_patterns: tuple[re.Pattern[str], ...]
    emails: frozenset[str]
    domains: frozenset[str]
    mentions: frozenset[str]

    @classmethod
    def build(cls, facts: AuthorizedFacts, now: datetime) -> StructuralFacts:
        promos = [p for p in facts.promotions if p.is_valid_at(now)]
        chunks: list[str] = []
        keys: set[str] = set(INNOCUOUS_NUMBERS)
        for promo in promos:
            chunks += [promo.title, promo.authorized_conditions]
            keys |= _date_keys(promo.valid_from) | _date_keys(promo.valid_to)
        chunks += [*facts.authorized_prices, *facts.approved_claims, *facts.materials]
        text = _fold(" \n ".join(chunks))
        keys |= {_digits(m.group(0)) for m in NUM_TOKEN.finditer(text)}
        names = _fold(" \n ".join(facts.product_names))  # solo sus números, no sus palabras
        keys |= {_digits(m.group(0)) for m in NUM_TOKEN.finditer(names)}
        phones = {phone_key(p) for p in facts.official_phones if phone_key(p)}
        return cls(
            number_keys=frozenset(k for k in keys if k),
            commercial_text=text,
            phone_patterns=tuple(_phone_pattern(k) for k in sorted(phones)),
            emails=frozenset(_fold(e).strip() for e in facts.official_emails if e.strip()),
            domains=frozenset(_bare_host(_fold(d)) for d in facts.allowed_domains if d.strip()),
            mentions=frozenset(
                _fold(m).strip().lstrip("@") for m in facts.allowed_mentions if m.strip()
            ),
        )

    # -- retirar lo autorizado -------------------------------------------------------------
    def _host_ok(self, token: str) -> bool:
        host = token.split("://", 1)[-1].removeprefix("www.")
        return any(host == d or host.endswith("." + d) for d in self.domains)

    def strip_authorized(self, folded: str) -> str:
        """Retira teléfonos, correos, dominios y menciones autorizados (quedan espacios)."""
        out = folded
        for pattern in self.phone_patterns:
            out = pattern.sub(" ", out)
        for email in self.emails:
            out = out.replace(email, " ")
        if self.domains:
            out = HOST_TOKEN.sub(lambda m: " " if self._host_ok(m.group(0)) else m.group(0), out)
        for mention in self.mentions:
            out = re.sub(r"(?<![\w@.])@" + re.escape(mention) + r"(?![\w])", " ", out)
        return out


# --------------------------------------------------------------------------------------------
# Reglas
# --------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Finding:
    rule: str
    detail: str


def check_numbers(rest: str, sf: StructuralFacts) -> list[Finding]:
    out: list[Finding] = []
    bad = [
        m.group(0) for m in NUM_TOKEN.finditer(rest) if _digits(m.group(0)) not in sf.number_keys
    ]
    if bad:
        shown = ", ".join(dict.fromkeys(bad[:5]))
        out.append(Finding("NUMERO", f"números que no están en los datos autorizados: {shown}"))
    for pattern, what in (
        (NUMBER_WORD_SEQUENCE, "número escrito con letras"),
        (NUMBER_WORD_UNIT, "cantidad escrita con letras"),
        (NUMBER_WORD_DIGIT, "número mezclado con letras"),
    ):
        for match in pattern.finditer(rest):
            phrase = re.sub(r"\s+", " ", match.group(0).strip())
            if phrase not in sf.commercial_text:  # p. ej. "dos por uno" autorizado tal cual
                out.append(Finding("NUMERO", f"{what} «{phrase}»"))
                break
    return out


def check_domains(rest: str) -> list[Finding]:
    out: list[Finding] = []
    for pattern in (STRICT_DOMAIN, WORDY_DOMAIN):
        match = pattern.search(rest)
        if match:
            shown = re.sub(r"\s+", " ", match.group(0).strip())
            out.append(Finding("URL", f"dirección web no autorizada «{shown}»"))
            break
    scheme = URL_SCHEME_WORD.search(rest)
    if scheme:
        out.append(Finding("URL", f"enlace no autorizado («{scheme.group(0)}»)"))
    return out


def check_spelled(folded: str) -> list[Finding]:
    for match in SPACED_SINGLES.finditer(folded):
        letters = re.sub(r"[^a-z0-9]", "", match.group(0))
        if letters in _INNOCUOUS_SPELLED_WORDS:
            continue
        if any(set(letters) <= allowed for allowed in _INNOCUOUS_SPELLED):
            continue
        return [Finding("ESPACIADO", f"palabra deletreada con separadores «{letters}»")]
    return []


def check_promises(semantic: str, sf: StructuralFacts) -> list[Finding]:
    out: list[Finding] = []
    for name, pattern in PROMISE_PATTERNS:
        match = pattern.search(semantic)
        if match and not pattern.search(sf.commercial_text):
            out.append(
                Finding("AFIRMACION", f"promesa de {name} sin respaldo «{match.group(0).strip()}»")
            )
    return out


def _is_face(token: str) -> bool:
    core = token.lstrip(_LEADING_PUNCT).rstrip(_TRAILING_PUNCT)
    if core[:1] in "([" and core[1:2].isalnum():
        core = core[1:]  # paréntesis que abre antes de una palabra: "(o similar)", "(e + ...)"
    if len(core) < 2 or _WORD_RUN.search(core) or core in SPANISH_PUNCT_OK:
        return False
    if _NUMERIC_CORE.fullmatch(core) and any(c.isdigit() for c in core):
        return False  # "8:00", "(300)": lo revisa la regla de números
    return any(c in FACE_CHARS for c in core)


_EYES: Final[frozenset[str]] = frozenset(":;=")
_MOUTHS: Final[frozenset[str]] = FACE_CHARS | frozenset("DdPpOocCvVSs3xX")


def _is_spaced_face(first: str, second: str) -> bool:
    """Cara con un espacio en medio (": )", "( :")."""
    if len(first) != 1 or len(second) != 1:
        return False
    return (first in _EYES and second in _MOUTHS) or (second in _EYES and first in "()[]{}")


def check_emoticons(canonical_text: str) -> list[Finding]:
    tokens = canonical_text.split()
    for index, token in enumerate(tokens):
        if _is_face(token):
            return [Finding("EMOJI", f"contiene un emoticono «{token}»")]
        if index + 1 < len(tokens) and _is_spaced_face(token, tokens[index + 1]):
            return [Finding("EMOJI", f"contiene un emoticono «{token} {tokens[index + 1]}»")]
    match = ATTACHED_FACE.search(canonical_text)
    if match:
        return [Finding("EMOJI", f"contiene un emoticono «{match.group(0)}»")]
    return []


def check_structure(canonical_text: str, sf: StructuralFacts) -> list[Finding]:
    """Aplica las 5 reglas. ``canonical_text`` es la salida de ``validators.canonical``."""
    folded = _fold(canonical_text)
    rest = sf.strip_authorized(folded)
    spelled = compact_spelled(rest)
    semantic = re.sub(r"\s+", " ", rest)
    found: list[Finding] = []
    found += check_numbers(rest, sf)
    found += check_domains(rest)
    if spelled != rest:
        found += [f for f in check_domains(spelled) if f not in found]
    found += check_spelled(rest)
    found += check_promises(semantic, sf)
    found += check_emoticons(canonical_text)
    return list(dict.fromkeys(found))


def iter_rules() -> Iterable[str]:
    """Nombres de las reglas que puede devolver este módulo (documentación y pruebas)."""
    return ("NUMERO", "URL", "ESPACIADO", "AFIRMACION", "EMOJI")
