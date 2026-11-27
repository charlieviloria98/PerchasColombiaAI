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
   R-05 (reauditoría final): además, cada número debe usarse con el MISMO ROL con el que está
   autorizado (descuento de una promoción vigente con su tipo y alcance, precio, fecha de
   vigencia, horario, composición o cantidad con su unidad; ver ``number_uses``). Los números
   de ``product_names`` solo valen dentro del nombre exacto. R-06: romanos, números en letras
   pegados o con ``x`` y unidades de dinero coloquiales (``check_quantity_words``).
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

import dataclasses
import re
import unicodedata
from collections.abc import Iterable, Iterator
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

#: F-05: decenas compuestas pegadas con "i" o "y" ("treintaicinco", "cuarentaydos").
_TENS_COMPOUND: Final[str] = (
    r"(?:treinta|cuarenta|cincuenta|sesenta|setenta|ochenta|noventa)[iy]"
    r"(?:un[oa]?|dos|tres|cuatro|cinco|seis|siete|ocho|nueve)"
)
_NUM_WORD: Final[str] = (
    rf"(?:{_TENS_COMPOUND}|cero|uno|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce|"
    r"trece|catorce|"
    r"quince|dieci[a-z]+|veinte|veinti[a-z]+|treinta|cuarenta|cincuenta|sesenta|setenta|"
    r"ochenta|noventa|cien|ciento|cientos|doscientos|trescientos|cuatrocientos|quinientos|"
    r"seiscientos|setecientos|ochocientos|novecientos|mil|miles|millon|millones)"
)
_NUM_SEP: Final[str] = r"[ \t\n,.:;/-]*(?:y[ \t\n]+)?"
_QTY_UNIT: Final[str] = (
    r"(?:por\s*cientos?|x\s*cientos?|porciento|pct|%|\$|pesos?|cop|usd|dolar(?:es)?|euros?|"
    r"lucas?|luk[a-z]*|luqu[a-z]*|barras?|palos?|k|off|dcto|dto|dscto|descto|desc|descuentos?|"
    r"rebajas?|"
    r"(?:por|x)\s+(?:un|uno|una)|cada\s+(?:un|uno|una)|c\s*/\s*u|sobre|de\s+descuento)"
)
NUMBER_WORD_SEQUENCE: Final[re.Pattern[str]] = re.compile(
    rf"\b{_NUM_WORD}\b{_NUM_SEP}\b{_NUM_WORD}\b"
)
#: Palabras de precio que, delante de un número en letras, lo vuelven una cifra ("desde veinte").
_PRICE_LEAD: Final[str] = (
    r"(?:desde|solo|valen?|cuestan?|salen?|cobramos|precio|pagas?|pague|apenas)"
)
#: F-05: pista de descuento o precio, un conector y el número ("descuento de treinta").
_LEAD_CONNECTOR: Final[str] = r"(?:de|del|a|en|por)"
NUMBER_WORD_UNIT: Final[re.Pattern[str]] = re.compile(
    rf"\b{_NUM_WORD}\b[ \t\n]*{_QTY_UNIT}(?![a-z0-9])"
    rf"|(?<![a-z0-9])(?:{_QTY_UNIT}|{_PRICE_LEAD})[ \t\n]*\b{_NUM_WORD}\b"
    rf"|(?<![a-z0-9])(?:descuentos?|dcto|dto|dscto|rebajas?|{_PRICE_LEAD})[ \t\n]+"
    rf"{_LEAD_CONNECTOR}[ \t\n]+\b{_NUM_WORD}\b"
)
NUMBER_WORD_DIGIT: Final[re.Pattern[str]] = re.compile(
    rf"\d{_NUM_SEP}\b{_NUM_WORD}\b|\b{_NUM_WORD}\b{_NUM_SEP}\d"
)

# --- R-05: números ligados a su ROL ------------------------------------------------------------
#: Fichas de contexto: números, palabras, ``%`` ``$`` y cortes de frase (``. ! ? ; : \n``).
CTX_TOKEN: Final[re.Pattern[str]] = re.compile(r"\d+(?:[.,:/-]\d+)*|[a-z]+|[%$]|[.!?;:\n]")
_PERCENT_GLYPH: Final[re.Pattern[str]] = re.compile(r"(?<![a-z0-9])[o0°]\s*/\s*[o0](?![a-z0-9])")
_CU_GLYPH: Final[re.Pattern[str]] = re.compile(r"(?<![a-z0-9])c\s*/\s*u(?![a-z0-9])")
_BREAKS: Final[frozenset[str]] = frozenset(".!?;:\n")
#: Pistas de DESCUENTO detrás del número (hasta 3 fichas): ``20 %``, ``20 de descuento``...
DISCOUNT_AFTER: Final[frozenset[str]] = frozenset(
    {"%", "dcto", "dto", "dscto", "descto", "desc", "descuento", "descuentos", "off", "rebaja",
     "rebajas", "pct", "porciento", "ciento", "sobre", "menos", "adicional"}
)  # fmt: skip
#: Pistas de DESCUENTO delante del número (hasta 2 fichas): ``ahorra 20``, ``menos 20``.
DISCOUNT_BEFORE: Final[frozenset[str]] = frozenset(
    {"ahorra", "ahorras", "ahorre", "ahorren", "ahorro", "ahorrar", "ahorrate", "rebaja",
     "rebajas", "rebajamos", "descuento", "descuentos", "dcto", "dto", "dscto", "descto",
     "menos", "off"}
)  # fmt: skip
#: Pistas de PRECIO delante del número: ``$``, ``desde``, ``vale``, ``cuesta``, ``a solo``...
PRICE_BEFORE: Final[frozenset[str]] = frozenset(
    {"$", "desde", "vale", "valen", "cuesta", "cuestan", "precio", "precios", "solo", "pagas",
     "paga", "pague", "pagar", "pagan", "cop", "usd", "valor", "costo", "sale", "salen",
     "cobramos", "apenas"}
)  # fmt: skip
#: Pistas de PRECIO detrás del número: ``pesos``, ``mil``, ``lucas``, ``k``, ``c/u``, ``cada``...
PRICE_AFTER: Final[frozenset[str]] = frozenset(
    {"pesos", "peso", "cop", "usd", "mil", "miles", "millon", "millones", "k", "lucas", "luca",
     "lukas", "luka", "luks", "luquitas", "luquita", "lukitas", "lukita", "barras", "barra",
     "palos", "palo", "dolares", "dolar", "euros", "euro", "cu", "cada"}
)  # fmt: skip
#: Fichas que dejan ver una pista situada 2 posiciones antes (``desde $ 20``, ``ahorra hasta 20``).
_BRIDGES: Final[frozenset[str]] = frozenset({"$", "a", "de", "hasta", "un", "solo", "apenas"})
_MONTHS: Final[frozenset[str]] = frozenset(
    {"enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
     "setiembre", "octubre", "noviembre", "diciembre", "ene", "feb", "mar", "abr", "jun", "jul",
     "ago", "sep", "sept", "oct", "nov", "dic"}
)  # fmt: skip
_DATE_LEAD: Final[frozenset[str]] = frozenset(
    {"hasta", "desde", "vence", "partir", "antes", "del", "al", "termina", "este", "hoy"}
)
#: Conectores que no dan rol a una cifra "OTRO" (``30 de ...``).
_CONNECTORS: Final[frozenset[str]] = frozenset(
    {"de", "del", "a", "al", "y", "o", "e", "u", "en", "el", "la", "los", "las", "por", "para",
     "con", "un", "una"}
)  # fmt: skip
#: Palabras que amplían el alcance de un descuento ("en todo", "adicional").
SCOPE_EXTENDERS: Final[frozenset[str]] = frozenset(
    {"todo", "toda", "todos", "todas", "adicional", "adicionales", "extra", "acumulable",
     "acumulables", "almacen", "tienda", "catalogo"}
)  # fmt: skip
#: Materiales base: ``100 % algodón`` es una composición, no un descuento.
_BASE_MATERIALS: Final[frozenset[str]] = frozenset(
    {"algodon", "poliester", "polyester", "lino", "licra", "lycra", "spandex", "elastano",
     "nailon", "nylon", "seda", "lana", "viscosa", "rayon", "microfibra"}
)  # fmt: skip
_HOUR: Final[re.Pattern[str]] = re.compile(r"\d{1,2}:\d{2}")
_DATE_FORMAT: Final[re.Pattern[str]] = re.compile(r"\d{1,4}[/-]\d{1,2}(?:[/-]\d{1,4})?")
_THOUSANDS: Final[re.Pattern[str]] = re.compile(r"\d{1,3}(?:[.,]\d{3})+")
_YEAR: Final[re.Pattern[str]] = re.compile(r"(?:19|20)\d{2}")
#: Longitud máxima de la "cola" de un descuento autorizado que se exige tal cual.
DISCOUNT_TAIL: Final[int] = 6
#: Números rechazados que se citan en el motivo (después de 5 se deja de analizar).
MAX_REPORTED_NUMBERS: Final[int] = 5
#: Fichas a cada lado que cuentan como "la frase" de un descuento (cota para ser lineal).
SENTENCE_SPAN: Final[int] = 40

# --- R-06: cifras sin dígitos (romanos, letras pegadas, jerga monetaria) ------------------------
_ROMAN: Final[re.Pattern[str]] = re.compile(
    r"m{0,3}(?:cm|cd|d?c{0,3})(?:xc|xl|l?x{0,3})(?:ix|iv|v?i{0,3})"
)
_ROMAN_CHARS: Final[re.Pattern[str]] = re.compile(r"[ivxlcdm]+")
#: Palabras del español (o unidades) que también son números romanos válidos.
ROMAN_WORDS_EXCLUDED: Final[frozenset[str]] = frozenset(
    {"mi", "di", "vi", "li", "ci", "cm", "mm", "ml", "cc", "dl", "cd", "cv", "dc", "mix"}
)
#: Tallas: solo cuentan como romanos junto a una unidad de dinero ("XL lucas").
_SIZE_TOKENS: Final[frozenset[str]] = frozenset({"m", "l", "xl", "x"})
#: Contexto de cantidad o precio para un romano de 2+ letras ("a XXV", "solo XXV").
_ROMAN_CONTEXT: Final[frozenset[str]] = (
    PRICE_BEFORE | PRICE_AFTER | DISCOUNT_BEFORE | DISCOUNT_AFTER
    | frozenset({"a", "en", "por", "x", "cada", "quedan", "queda", "solo"})
)  # fmt: skip
#: Unidades monetarias coloquiales (R-06): DINERO junto a cualquier cantidad.
SLANG_MONEY: Final[frozenset[str]] = frozenset(
    {"lucas", "luca", "lukas", "luka", "luks", "luquitas", "luquita", "lukitas", "lukita",
     "barras", "barra", "palos", "palo", "k", "mil"}
)  # fmt: skip
_QTY_WORDS: Final[frozenset[str]] = frozenset(
    {"un", "una", "unos", "unas", "medio", "media", "par", "mil", "pocas", "pocos"}
)
_NUM_PART: Final[str] = (
    r"(?:cero|uno|una|un|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce|trece|"
    r"catorce|quince|dieci(?:seis|siete|ocho|nueve)|veinte|"
    r"veinti(?:un|uno|una|dos|tres|cuatro|cinco|seis|siete|ocho|nueve)|treinta|cuarenta|"
    r"cincuenta|sesenta|setenta|ochenta|noventa|cien|doscientos|trescientos|cuatrocientos|"
    r"quinientos|seiscientos|setecientos|ochocientos|novecientos)"
)
#: Número en letras PEGADO a otro, a ``mil``/``millones`` o a una unidad ("cincuentamil",
#: "veinticincomil", "dosmil", "dosxuno", "dosporuno", "veintelucas").
NUMBER_WORD_GLUED: Final[re.Pattern[str]] = re.compile(
    rf"{_NUM_PART}(?:(?:y|i|x|por)?(?:{_NUM_PART}|mil|millon|millones|pesos?|lucas?|luk[a-z]*|"
    r"luqu[a-z]*|barras?|palos?|k))+"
)
#: Dígito con ``x`` y número en letras ("2xuno", "2 x uno", "dos x 1", "dos x uno").
NUMBER_X_WORD: Final[re.Pattern[str]] = re.compile(
    rf"\d[ \t]*x[ \t]*{_NUM_PART}(?![a-z])"
    rf"|(?<![a-z])(?=[cdnoqstuv]){_NUM_PART}[ \t]*x[ \t]*(?:\d|{_NUM_PART}(?![a-z]))"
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
        # R-08 (reauditoría final): familias semánticas. Es una lista negra: con ADR-021 (el
        # dueño aprueba cada publicación) es defensa en profundidad, no el control principal.
        (
            "gratis",
            r"\bregal(?:o|os|amos|aremos|ado|ados|ada|adas|ito|itos|on)\b"
            r"|\b(?:te|le|les|se)\s+(?:lo|la|los|las)\s+regal[a-z]*|\bde\s+cortesia\b"
            r"|\bpremio[s]?\b|\bpremiamos\b|\bsin\s+(?:pagar|valor)\b|\bcero\s+pesos\b",
        ),
        (
            "envío",
            r"\bflete[a-z]*|\btransporte\s+(?:incluid|gratis|sin)[a-z]*"
            r"|\b(?:mand|llev)(?:amos|o|a|an)\s+(?:hoy|ya|manana|enseguida|gratis)\b"
            r"|\b(?:lo|la|los|las)\s+(?:mand|llev)[a-z]*\s+(?:hoy|ya|manana|enseguida|gratis)\b"
            r"|\bincluid[oa]s?\s+(?:el|la)?\s*(?:envio|flete|domicilio|transporte)\b",
        ),
        (
            "plazo de entrega",
            r"\bvolando\b|\ben\s+(?:un|1|un\s+solo|dos|2|24|48|72)\s+(?:dia|dias|hora|horas|h|hrs)\b"
            r"|\ben\s+\d+\s*(?:h|hrs?|horas?)\b|\benseguida\b|\brapidisim[a-z]*|\bsuper\s*rapid[a-z]*"
            r"|\ben\s+tiempo\s+record\b|\bexpres\b",
        ),
        (
            "propiedad",
            r"\bresistentes?\s+(?:al?|a\s+la|a\s+los)\s+(?:agua|lluvia|liquidos?|manchas?|fuego"
            r"|cloro|sol|lavad[a-z]*|desgaste|roturas?)\b|\ba\s+prueba\s+de\b|\brepel[a-z]*"
            r"|\bno\s+(?:se\s+)?destin[a-z]*|\bno\s+(?:se\s+)?encog[a-z]*|\bno\s+(?:se\s+)?decolor"
            r"[a-z]*|\bno\s+pierde[n]?\s+(?:el\s+)?color\b|\bantimanch[a-z]*|\bde\s+por\s+vida\b"
            r"|\bindestructible[s]?\b|\bimpermeab[a-z]*",
        ),
        (
            "garantía",
            r"\bcero\s+riesgos?\b|\briesgo\s+cero\b|\bsin\s+riesgos?\b|\b100\s*%\s*segur[a-z]*"
            r"|\bcien\s+por\s+ciento\s+segur[a-z]*|\b(?:totalmente|completamente)\s+segur[a-z]*"
            r"|\bsatisfaccion\s+(?:garantizad|asegurad|total)[a-z]*|\bcompra\s+segura\b",
        ),
        (
            "alcance de la promoción",
            r"(?:\b(?:descuent[a-z]*|dcto|dto|dscto|descto|off|rebaj[a-z]*)|%)"
            r"(?:\s+[a-z0-9$.,]+){0,3}?\s+(?:en\s+tod[oa]s?|adicional(?:es)?|acumulables?|extra)\b",
        ),
        # F-05 (auditoría final): más familias de la misma lista negra (defensa en profundidad).
        (
            "plazo de entrega",
            r"\ben\s+(?:(?:una|un|unas|unos|pocas|pocos|par\s+de|cuestion\s+de|menos\s+de|\d+)"
            r"\s+)?(?:horas?|hrs?|minutos?|mins?|segundos?)\b"
            r"|\bhoy\s+mismo\b|\bya\s+mismo\b|\bal\s+toque\b|\blist[oa]s?\s+(?:hoy|ya|manana|en)\b",
        ),
        (
            "cambio o devolución",
            r"\b(?:lo|la|los|las)\s+cambi(?:amos|aremos|o)\b|\bsi\s+no\s+te\s+(?:gusta|gustan"
            r"|convence|convencen|queda|quedan|sirve|sirven|encanta)\b"
            r"|\bcambios?\s+(?:gratis|sin\s+costo|garantizad[a-z]*)",
        ),
        (
            "durabilidad",
            r"\bpara\s+siempre\b|\betern[oa]s?\b|\beternamente\b|\beternidad\b"
            r"|\bdura\s+(?:toda\s+la\s+vida|anos|una\s+vida)\b"
            r"|\b(?:nunca|no|jamas)\s+se\s+(?:rompe|rompen|dana|danan|desgasta|desgastan|descose"
            r"|descosen|rasga|rasgan|despega|despegan|acaba|acaban)\b|\bhidrof[a-z]*",
        ),
        (
            "sorteo o concurso (exige autorización de Coljuegos)",
            r"\bsorte[a-z]*|\brifa[a-z]*|\bconcurs[a-z]*"
            r"|\bgan(?:a|ate|ese|e|en|aste|ador|adora|adores|adoras)\b"
            r"|\bparticip(?:a|as|e|en|ar|ando|antes?)\b",
        ),
        (
            "gratis",
            r"\b(?:de\s+)?yap(?:a|as|ita|itas)\b|\bnapita[s]?\b|\bde\s+napa\b"
            r"|\bencima\s+(?:te|le|les)\s+(?:damos|regalamos|llevas|dejamos|ponemos|incluimos"
            r"|mandamos|va|van)\b",
        ),
    )
)
#: F-05: "ñapa" se pliega a "napa" (también un cuero): se busca ANTES de quitar la tilde.
NAPA_WITH_TILDE: Final[re.Pattern[str]] = re.compile(r"(?<![^\W\d_])ñap(?:a|as|ita|itas)\b")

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
#: R-09: ojos de letra separados por ``.`` o ``_`` ("o.O", "O.o", "o_O", "T_T", "u.u", "x_x").
DOTTED_FACE: Final[re.Pattern[str]] = re.compile(r"[oOuUtTxX@][._]+[oOuUtTxX@]")
#: R-09: caras de letras ("xD", "XD", "xd", "xP", "xDDD").
LETTER_FACE: Final[re.Pattern[str]] = re.compile(r"[xX]{1,3}[dDpP]{1,6}")


# --------------------------------------------------------------------------------------------
# Datos autorizados en forma estructural
# --------------------------------------------------------------------------------------------
_NON_DIGIT: Final[re.Pattern[str]] = re.compile(r"\D")


def _digits(value: str) -> str:
    return _NON_DIGIT.sub("", value)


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


# --------------------------------------------------------------------------------------------
# R-05: rol de cada número según su contexto
# --------------------------------------------------------------------------------------------
#: Roles principales. Si un número no tiene ninguno, su rol es ``OTRO:<unidad>`` (la palabra que
#: lo acompaña: ``30 días`` -> ``OTRO:dia``).
DISCOUNT: Final[str] = "DESCUENTO"
PRICE: Final[str] = "PRECIO"
DATE: Final[str] = "FECHA"
PHONE: Final[str] = "TELEFONO"
HOUR: Final[str] = "HORA"
COMPOSITION: Final[str] = "COMPOSICION"
ROLE_NAMES: Final[dict[str, str]] = {
    DISCOUNT: "descuento", PRICE: "precio", DATE: "fecha", PHONE: "teléfono", HOUR: "horario",
    COMPOSITION: "composición",
}  # fmt: skip


def _stem(word: str) -> str:
    return word[:-1] if len(word) > 3 and word.endswith("s") else word


def _is_num(token: str) -> bool:
    return token[:1].isdigit()


def is_roman(token: str) -> bool:
    return (
        bool(token)
        and _ROMAN_CHARS.fullmatch(token) is not None
        and _ROMAN.fullmatch(token) is not None
    )


def _quantity_like(token: str) -> bool:
    """Dígitos, número en letras (suelto o pegado) o romano: cualquier cantidad."""
    return (
        _is_num(token)
        or token in _QTY_WORDS
        or re.fullmatch(_NUM_PART, token) is not None
        or (len(token) <= 40 and NUMBER_WORD_GLUED.fullmatch(token) is not None)
        or (token not in ROMAN_WORDS_EXCLUDED and is_roman(token))
    )


def context_tokens(folded: str) -> list[str]:
    """Fichas de contexto del texto plegado (``o/o`` y ``°/o`` -> ``%``; ``c/u`` -> ``cu``)."""
    text = _CU_GLYPH.sub(" cu ", _PERCENT_GLYPH.sub(" % ", folded))
    return CTX_TOKEN.findall(text)


@dataclass(frozen=True)
class NumberUse:
    """Un número del texto con el rol que le da su contexto."""

    raw: str
    digits: str
    roles: frozenset[str]
    key: str  # unidad de un número sin rol principal ("dia", "<talla"...)
    tail: tuple[str, ...]  # fichas que lo siguen hasta el fin de la frase
    sentence: frozenset[str]  # palabras de su frase

    @property
    def signature(self) -> str:
        return ",".join(sorted(self.roles)) if self.roles else f"OTRO:{self.key}"

    def describe(self) -> str:
        if self.roles:
            return "/".join(ROLE_NAMES[r] for r in sorted(self.roles))
        return f"cantidad: {self.key.lstrip('<') or 'sin unidad'}"


def _window(tokens: list[str], index: int, step: int, size: int) -> list[str]:
    """Hasta ``size`` fichas vecinas en la dirección ``step``, sin cruzar un corte de frase."""
    out: list[str] = []
    j = index + step
    while 0 <= j < len(tokens) and len(out) < size and tokens[j] not in _BREAKS:
        out.append(tokens[j])
        j += step
    return out


def _until_number(tokens: list[str]) -> list[str]:
    out: list[str] = []
    for token in tokens:
        if _is_num(token):
            break
        out.append(token)
    return out


def _is_composition(near_after: list[str], materials: frozenset[str]) -> bool:
    if near_after[:1] != ["%"]:
        return False
    if near_after[1:2] and near_after[1] in materials:
        return True
    return near_after[1:2] == ["de"] and bool(near_after[2:3]) and near_after[2] in materials


def _cut(window: list[str]) -> list[str]:
    for position, token in enumerate(window):
        if token in _BREAKS:
            return window[:position]
    return window


#: Pistas que cuentan solo justo después o justo antes del número ("2 x 1", "2 por 1").
_BETWEEN: Final[frozenset[str]] = frozenset({"x", "por"})


def _classify(
    tokens: list[str], index: int, digits: str, materials: frozenset[str]
) -> tuple[set[str], str]:
    token = tokens[index]
    prev = _cut(tokens[max(0, index - 2) : index][::-1])
    after = _cut(tokens[index + 1 : index + 4])
    near_after = _until_number(after)
    roles: set[str] = set()
    if ":" in token and _HOUR.fullmatch(token):
        roles.add(HOUR)
    if ("/" in token or "-" in token) and _DATE_FORMAT.fullmatch(token):
        roles.add(DATE)
    if ("." in token or "," in token) and _THOUSANDS.fullmatch(token):
        roles.add(PRICE)
    if near_after:
        if _is_composition(near_after, materials):
            roles.add(COMPOSITION)
        elif not DISCOUNT_AFTER.isdisjoint(near_after) or (
            "en" in near_after[:2] and not SCOPE_EXTENDERS.isdisjoint(near_after)
        ):
            roles.add(DISCOUNT)
        if not PRICE_AFTER.isdisjoint(near_after[:2]):
            roles.add(PRICE)
        if not _MONTHS.isdisjoint(near_after[:2]):
            roles.add(DATE)
    # "2 x 1", "2 por 1", "2xuno": la x o el "por" entre dos cantidades es una promoción.
    if len(after) > 1 and after[0] in _BETWEEN and _quantity_like(after[1]):
        roles.add(DISCOUNT)
    if prev:
        if len(prev) > 1 and prev[0] in _BETWEEN and _quantity_like(prev[1]):
            roles.add(DISCOUNT)
        before = prev if prev[0] in _BRIDGES else prev[:1]
        before = [w for w in before if not w[:1].isdigit()]
        if not DISCOUNT_BEFORE.isdisjoint(before):
            roles.add(DISCOUNT)
        if not PRICE_BEFORE.isdisjoint(before):
            roles.add(PRICE)
        if prev[0] == "el" and len(prev) > 1 and prev[1] in _DATE_LEAD:
            roles.add(DATE)
    if len(digits) >= 7 and PRICE not in roles:
        roles.add(PHONE)
    key = ""
    if not roles:
        words = [w for w in near_after[:2] if w not in _CONNECTORS and w not in {"%", "$"}]
        if words:
            key = _stem(words[0])  # "30 días", "2026 cuotas": cantidad con su unidad
        elif len(token) == 4 and _YEAR.fullmatch(token):
            roles.add(DATE)  # un año suelto ("en 2026")
        else:
            back = [w for w in _until_number(prev) if w not in _CONNECTORS]
            key = "<" + _stem(back[0]) if back else ""
    return roles, key


def number_uses(folded: str, materials: frozenset[str] = _BASE_MATERIALS) -> Iterator[NumberUse]:
    """Cada número del texto con su rol (lineal: ventanas de tamaño fijo).

    La cola y las palabras de la frase solo se calculan para los descuentos (las únicas cifras
    que se comparan con su alcance).
    """
    tokens = context_tokens(folded)
    # El rol solo depende de la ventana (2 fichas antes, 3 después): se calcula una vez por
    # ventana distinta (los textos repetitivos no cuestan más).
    seen: dict[tuple[str, ...], tuple[str, frozenset[str], str]] = {}
    for index in [i for i, t in enumerate(tokens) if t[:1].isdigit()]:
        token = tokens[index]
        window = tuple(tokens[max(0, index - 2) : index + 4])
        cached = seen.get(window)
        if cached is None:
            digits = _digits(token)
            found, key = _classify(tokens, index, digits, materials)
            cached = seen[window] = (digits, frozenset(found), key)
        digits, roles, key = cached
        tail: tuple[str, ...] = ()
        sentence: frozenset[str] = frozenset()
        if DISCOUNT in roles:
            tail = tuple(
                _digits(t) if _is_num(t) else t
                for t in _window(tokens, index, 1, DISCOUNT_TAIL + 3)
            )
            around = _window(tokens, index, -1, SENTENCE_SPAN) + _window(
                tokens, index, 1, SENTENCE_SPAN
            )
            sentence = frozenset(t for t in around if not _is_num(t))
        yield NumberUse(token, digits, roles, key, tail, sentence)


def _type_length(tail: tuple[str, ...]) -> int:
    """Fichas del "tipo" de un descuento autorizado (``% de descuento`` -> 3; ``dcto`` -> 1)."""
    length = 0
    for position, token in enumerate(tail[:3]):
        if token in DISCOUNT_AFTER or token in {"x", "por"}:
            length = position + 1
    if length and tail[length : length + 1] and _is_num(tail[length]):
        length += 1  # "2 x 1": el segundo número forma parte del tipo
    return length


def discount_matches(use: NumberUse, authorized: NumberUse) -> bool:
    """¿Se usa la cifra con el MISMO tipo y alcance que en la promoción vigente?"""
    if use.digits != authorized.digits or use.roles != authorized.roles:
        return False
    auth_tail = authorized.tail[:DISCOUNT_TAIL]
    size = _type_length(auth_tail)
    if use.tail[:size] != auth_tail[:size]:
        return False
    scope = auth_tail[size:]
    if use.tail[size : size + len(scope)] == scope:
        matched = size + len(scope)
    elif len(use.tail) == size and all(
        w in use.sentence for w in scope if w not in _CONNECTORS and not _is_num(w)
    ):
        matched = size  # "Bordados personalizados con 20% de descuento." (alcance antes)
    else:
        return False
    extra = use.tail[matched : matched + 3]
    return not any(w in SCOPE_EXTENDERS and w not in scope for w in extra)


_SUFFIX_CUES: Final[frozenset[str]] = (DISCOUNT_AFTER | PRICE_AFTER) - {"cada", "sobre", "menos"}
_PREFIX_CUES: Final[frozenset[str]] = PRICE_BEFORE | DISCOUNT_BEFORE


def _product_patterns(names: Iterable[str]) -> tuple[re.Pattern[str], ...]:
    patterns: list[re.Pattern[str]] = []
    for name in names:
        words = re.findall(r"[a-z0-9]+", _fold(name))
        if not any(c.isdigit() for w in words for c in w):
            continue  # sin números no hay nada que autorizar
        literal = r"[^a-z0-9\n]{1,3}".join(re.escape(w) for w in words)
        # Forma de hashtag (``poloref105``) y la misma descompuesta en letras y cifras
        # (``poloref 105``, F-05: los hashtags se separan antes de las reglas).
        pieces = re.findall(r"[a-z]+|\d+", "".join(words))
        compact = " ?".join(re.escape(piece) for piece in pieces)
        patterns.append(re.compile(rf"(?<![a-z0-9])(?:{literal}|{compact})(?![a-z0-9])"))
    return tuple(patterns)


def _mask_if_safe(match: re.Match[str]) -> str:
    span = match.group(0)
    text = match.string
    if span[-1:].isdigit():
        tail = context_tokens(text[match.end() : match.end() + 24])[:2]
        first = tail[0] if tail else ""
        if first in _SUFFIX_CUES or (
            first in _BETWEEN and len(tail) > 1 and _quantity_like(tail[1])
        ):
            return span  # "Camiseta 50 % off": el número se queda y lo juzga su rol
    if span[:1].isdigit():
        before = context_tokens(text[max(0, match.start() - 24) : match.start()])
        if before and before[-1] in _PREFIX_CUES:
            return span
    return " producto "


@dataclass(frozen=True)
class StructuralFacts:
    """Lo que las reglas estructurales aceptan, derivado de ``AuthorizedFacts`` en ``now``.

    R-05: cada cifra autorizada conserva su ROL. ``discounts`` son las cifras de descuento de las
    promociones VIGENTES (con su tipo y alcance); ``date_keys``, las fechas de vigencia (y las
    fechas de las afirmaciones aprobadas); ``number_roles``, los pares (dígitos, rol) de precios,
    afirmaciones aprobadas y promociones: precio, horario, composición y ``OTRO:<unidad>`` (por
    ejemplo ``30`` + ``días`` de la garantía). ``product_patterns``: nombres de producto con
    números, que solo valen como nombre exacto.
    """

    commercial_text: str
    phone_patterns: tuple[re.Pattern[str], ...]
    emails: frozenset[str]
    domains: frozenset[str]
    mentions: frozenset[str]
    discounts: tuple[NumberUse, ...] = ()
    date_keys: frozenset[str] = frozenset()
    number_roles: frozenset[tuple[str, str]] = frozenset()
    materials: frozenset[str] = _BASE_MATERIALS
    product_patterns: tuple[re.Pattern[str], ...] = ()
    commercial_raw: str = ""  # F-05: condiciones en minúsculas CON tildes ("ñapa")

    @classmethod
    def build(cls, facts: AuthorizedFacts, now: datetime) -> StructuralFacts:
        promos = [p for p in facts.promotions if p.is_valid_at(now)]
        materials = frozenset(_BASE_MATERIALS | {_fold(m).strip() for m in facts.materials})
        dates: set[str] = set(INNOCUOUS_NUMBERS)
        roles: set[tuple[str, str]] = set()
        discounts: list[NumberUse] = []
        sources: list[tuple[str, str]] = []
        for promo in promos:
            sources += [("promo", promo.title), ("promo", promo.authorized_conditions)]
            dates |= _date_keys(promo.valid_from) | _date_keys(promo.valid_to)
        sources += [("price", p) for p in facts.authorized_prices]
        sources += [("claim", c) for c in (*facts.approved_claims, *facts.materials)]
        for source, chunk in sources:
            for use in number_uses(_fold(chunk), materials):
                if DISCOUNT in use.roles:
                    if source == "promo":  # solo las promociones vigentes autorizan descuentos
                        discounts.append(use)
                    continue
                if source == "price":  # un precio autorizado es un precio, se escriba como sea
                    use = dataclasses.replace(
                        use, roles=frozenset((use.roles - {PHONE, DATE, HOUR}) | {PRICE})
                    )
                if use.roles == {DATE}:
                    if source == "claim":
                        dates.add(use.digits)  # "desde 2015" aprobado como afirmación
                    continue  # las fechas de las condiciones no amplían la vigencia
                roles.add((use.digits, use.signature))
        text = _fold(" \n ".join(chunk for _, chunk in sources))
        phones = {phone_key(p) for p in facts.official_phones if phone_key(p)}
        return cls(
            commercial_text=text,
            phone_patterns=tuple(_phone_pattern(k) for k in sorted(phones)),
            emails=frozenset(_fold(e).strip() for e in facts.official_emails if e.strip()),
            domains=frozenset(_bare_host(_fold(d)) for d in facts.allowed_domains if d.strip()),
            mentions=frozenset(
                _fold(m).strip().lstrip("@") for m in facts.allowed_mentions if m.strip()
            ),
            discounts=tuple(discounts),
            date_keys=frozenset(k for k in dates if k),
            number_roles=frozenset(roles),
            materials=materials,
            product_patterns=_product_patterns(facts.product_names),
            commercial_raw=unicodedata.normalize(
                "NFKC", " \n ".join(chunk for _, chunk in sources)
            ).lower(),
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

    def mask_products(self, rest: str) -> str:
        """R-05: los números de un nombre de producto solo valen DENTRO del nombre exacto.

        Se tapa el nombre literal (o su forma compacta de hashtag, ``#poloref105``) salvo que su
        número quede pegado a una pista de precio o descuento (``Camiseta 50 % off``): entonces
        el número se queda y lo juzga su rol (y se rechaza).
        """
        out = rest
        for pattern in self.product_patterns:
            out = pattern.sub(_mask_if_safe, out)
        return out

    def number_ok(self, use: NumberUse) -> bool:
        if PHONE in use.roles:
            return False  # el oficial ya se retiró: cualquier otro es un teléfono no autorizado
        if DISCOUNT in use.roles:
            return any(discount_matches(use, auth) for auth in self.discounts)
        if use.roles == {DATE}:
            return use.digits in self.date_keys
        return (use.digits, use.signature) in self.number_roles


# --------------------------------------------------------------------------------------------
# Reglas
# --------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Finding:
    rule: str
    detail: str


def check_numbers(rest: str, sf: StructuralFacts) -> list[Finding]:
    out: list[Finding] = []
    masked = sf.mask_products(rest)
    bad: list[NumberUse] = []
    verdicts: dict[NumberUse, bool] = {}
    for use in number_uses(masked, sf.materials):
        verdict = verdicts.get(use)
        if verdict is None:
            verdict = verdicts[use] = sf.number_ok(use)
        if not verdict:
            bad.append(use)
            if len(bad) >= MAX_REPORTED_NUMBERS:
                break  # basta para rechazar; no se analiza el resto
    if bad:
        shown = ", ".join(dict.fromkeys(f"{u.raw} ({u.describe()})" for u in bad))
        out.append(Finding("NUMERO", f"números no autorizados con ese uso: {shown}"))
    for pattern, what in (
        (NUMBER_WORD_SEQUENCE, "número escrito con letras"),
        (NUMBER_WORD_UNIT, "cantidad escrita con letras"),
        (NUMBER_WORD_DIGIT, "número mezclado con letras"),
        (NUMBER_X_WORD, "promoción escrita con letras"),
    ):
        if pattern is NUMBER_X_WORD and "x" not in masked:
            continue
        for match in pattern.finditer(masked):
            phrase = re.sub(r"\s+", " ", match.group(0).strip())
            if phrase not in sf.commercial_text:  # p. ej. "dos por uno" autorizado tal cual
                out.append(Finding("NUMERO", f"{what} «{phrase}»"))
                break
    out += check_quantity_words(masked)
    return out


#: Prefiltros (C, lineales) de las reglas de R-06: solo se mira en Python lo que coincide.
_ROMAN_CANDIDATE: Final[re.Pattern[str]] = re.compile(
    r"(?<![a-z0-9])[ivxlcdm]{1,12}(?:[^a-z0-9.!?;:\n]{1,3}[ivxlcdm]{1,12}){0,5}(?![a-z0-9])"
)
_ROMAN_GLUED: Final[re.Pattern[str]] = re.compile(
    r"(?<![a-z])([ivxlcdm]{1,12})(?:mil|k|lucas?|lukas?|luquitas?|pesos|barras|palos)(?![a-z])"
)
_GLUED_CANDIDATE: Final[re.Pattern[str]] = re.compile(
    rf"(?<![a-z])(?=[cdnoqstuv]){NUMBER_WORD_GLUED.pattern}(?![a-z])"
)
_SLANG_CANDIDATE: Final[re.Pattern[str]] = re.compile(
    r"(?<![a-z])(?:lucas?|lukas?|luks|lu[kq]uitas?|barras?|palos?|k|mil)(?![a-z])"
)


def _roman_finding(rest: str) -> Finding | None:
    for match in _ROMAN_CANDIDATE.finditer(rest):
        parts = [t for t in re.findall(r"[a-z]+", match.group(0))]
        # Las palabras del español que son romanos válidos ("mi", "di", "cm") cortan la racha.
        runs: list[list[str]] = [[]]
        for part in parts:
            if part in ROMAN_WORDS_EXCLUDED:
                runs.append([])
            else:
                runs[-1].append(part)
        for run in (r for r in runs if r):
            joined = "".join(run)
            if not is_roman(joined):
                continue
            tokens = context_tokens(rest[max(0, match.start() - 40) : match.end() + 40])
            where = _run_index(tokens, run)
            if where < 0:
                continue
            end = where + len(run)
            nxt = tokens[end] if end < len(tokens) else ""
            if len(joined) == 1 or all(t in _SIZE_TOKENS for t in run):
                if nxt in _SUFFIX_CUES:  # "XL lucas", "V mil": la talla o la letra es una cifra
                    return Finding("NUMERO", f"número romano como cifra «{joined} {nxt}»")
                continue
            around = _window(tokens, where, -1, 2) + _window(tokens, end - 1, 1, 2)
            if any(t in _ROMAN_CONTEXT or (_quantity_like(t) and not is_roman(t)) for t in around):
                return Finding("NUMERO", f"número romano como cifra «{joined}»")
    return None


def _run_index(tokens: list[str], run: list[str]) -> int:
    size = len(run)
    for index in range(len(tokens) - size + 1):
        if tokens[index : index + size] == run:
            return index
    return -1


def check_quantity_words(rest: str) -> list[Finding]:
    """R-06: romanos, números en letras pegados y unidades de dinero coloquiales."""
    out: list[Finding] = []
    roman = _roman_finding(rest)
    if roman is not None:
        out.append(roman)
    glued = _GLUED_CANDIDATE.search(rest)
    if glued is not None:
        out.append(Finding("NUMERO", f"número escrito con letras pegadas «{glued.group(0)}»"))
    for match in _ROMAN_GLUED.finditer(rest):
        head = match.group(1)
        if head not in ROMAN_WORDS_EXCLUDED and is_roman(head):
            out.append(Finding("NUMERO", f"número romano pegado a una unidad «{match.group(0)}»"))
            break
    for match in _SLANG_CANDIDATE.finditer(rest):
        unit = match.group(0)
        tokens = context_tokens(rest[max(0, match.start() - 60) : match.start()])
        prev = _window(tokens, len(tokens), -1, 3)
        # "k": la cantidad solo cuenta pegada; tras un verbo de precio, aunque no haya cifra
        # (F-05: "vale lukas", "sale en k", "a solo mil").
        quantities = prev[:1] if unit == "k" else prev
        if any(_quantity_like(t) for t in quantities) or any(t in PRICE_BEFORE for t in prev):
            phrase = " ".join([*reversed(prev), unit])
            out.append(Finding("DINERO", f"cifra con unidad de dinero coloquial «{phrase}»"))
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


def check_promises(semantic: str, sf: StructuralFacts, canonical_text: str = "") -> list[Finding]:
    out: list[Finding] = []
    napa = NAPA_WITH_TILDE.search(canonical_text.lower())
    if napa and not NAPA_WITH_TILDE.search(sf.commercial_raw):
        out.append(Finding("AFIRMACION", f"promesa de gratis sin respaldo «{napa.group(0)}»"))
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
    if core[:1] in "xX" and LETTER_FACE.fullmatch(core):
        return True  # R-09: "xD", "XD"
    if len(core) >= 3 and core[1] in "._" and DOTTED_FACE.fullmatch(core):
        return True  # R-09: "o.O", "O.o", "u.u", "T.T" (letras de ojo separadas por . o _)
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
    for token in dict.fromkeys(tokens):  # cada ficha distinta una sola vez
        if _is_face(token):
            return [Finding("EMOJI", f"contiene un emoticono «{token}»")]
    for index, token in enumerate(tokens):
        if (
            len(token) == 1
            and index + 1 < len(tokens)
            and _is_spaced_face(token, tokens[index + 1])
        ):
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
    found += check_promises(semantic, sf, canonical_text)
    found += check_emoticons(canonical_text)
    return list(dict.fromkeys(found))


def iter_rules() -> Iterable[str]:
    """Nombres de las reglas que puede devolver este módulo (documentación y pruebas)."""
    return ("NUMERO", "URL", "ESPACIADO", "AFIRMACION", "EMOJI")
