"""Validador determinista de textos de IA (T-35, F5-03). La IA NUNCA es el control final.

Reglas (a)-(k) del modelo de amenazas. No existe ningún parámetro para desactivar una regla:
la lista de bloqueo y los emoticonos solo se pueden AMPLIAR (``extra_*``), nunca reducir.

Todo dato verificable (cifras, descuentos, garantías, plazos, materiales, teléfonos, URLs,
correos, menciones) solo se acepta si coincide literalmente con ``AuthorizedFacts``: promociones
vigentes según el ``Clock`` inyectado y datos estructurados aprobados (F5-05). El texto libre
del modelo o del documento maestro nunca amplía lo permitido.

Valores conservadores por red (por debajo de los límites reales de cada plataforma):

=========  ==============  =========
Red        Caracteres      Hashtags
=========  ==============  =========
INSTAGRAM  2 000 (real 2 200)  10
FACEBOOK   2 000 (real 63 206) 5
TIKTOK     2 000 (real 2 200)  8
WHATSAPP   650 (Estado 700)    3
=========  ==============  =========
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Final
from urllib.parse import urlsplit

from app.ai.emoji import find_emojis
from app.ai.models import AuthorizedFacts, PlatformCopy, Recommendation
from app.ai.structural import (
    StructuralFacts,
    check_structure,
    compact_joined,
    compact_spelled,
    spelled_runs,
)
from app.core.clock import Clock, SystemClock
from app.models.enums import Platform

# --------------------------------------------------------------------------------------------
# Límites por red
# --------------------------------------------------------------------------------------------
MAX_CHARS: Final[dict[Platform, int]] = {
    Platform.INSTAGRAM: 2_000,
    Platform.FACEBOOK: 2_000,
    Platform.TIKTOK: 2_000,
    Platform.WHATSAPP: 650,
}
MAX_HASHTAGS_BY_PLATFORM: Final[dict[Platform, int]] = {
    Platform.INSTAGRAM: 10,
    Platform.FACEBOOK: 5,
    Platform.TIKTOK: 8,
    Platform.WHATSAPP: 3,
}
#: C-01: lista blanca de caracteres (tras NFC). ASCII imprimible, salto de línea y letras y
#: puntuación del español. Todo lo demás (invisibles, homoglifos, dígitos no ASCII, símbolos
#: raros) se rechaza.
ALLOWED_EXTRA_CHARS: Final[frozenset[str]] = frozenset("áéíóúüñÁÉÍÓÚÜÑ¿¡«»“”‘’–—…°№\n")
#: Margen sobre el máximo de la red a partir del cual no se ejecutan más reglas (B-01).
LENGTH_SHORT_CIRCUIT_MARGIN: Final[int] = 500
MAX_CTA_CHARS: Final[int] = 200
MIN_TEXT_CHARS: Final[int] = 20
MIN_HASHTAG_BODY: Final[int] = 2
MAX_HASHTAG_BODY: Final[int] = 40

# --------------------------------------------------------------------------------------------
# Listas configurables (solo se amplían)
# --------------------------------------------------------------------------------------------
DEFAULT_BLOCKLIST: Final[tuple[str, ...]] = (
    # groserías
    "mierda", "puta", "puto", "hijueputa", "hijoeputa", "gonorrea", "malparido", "carajo",
    "verga", "pendejo", "pendeja", "marica", "cabron", "chimba",
    # política
    "politica", "politico", "politicos", "uribe", "petro", "duque", "santos", "elecciones",
    "gobierno", "farc", "eln", "presidente", "guerrilla", "partido",
    # salud
    "covid", "coronavirus", "vacuna", "cancer", "diabetes", "curar", "cura", "medicina",
    "adelgazar",
    # armas y violencia
    "arma", "armas", "pistola", "fusil", "bomba", "explosivo", "asesinato",
    # otros temas ajenos
    "casino", "apuestas", "porno", "sexo", "droga", "drogas", "religion",
)  # fmt: skip

#: F-05 (auditoría final): RAÍCES bloqueadas. Cuentan al comienzo de una palabra con cualquier
#: terminación (``petris`` -> petrista, petrismo; ``vot`` -> vota, votar, votemos, votación). Se
#: eligen para no tocar palabras del oficio: ``elector``/``elecci`` y no ``elect`` (electricista),
#: ``izquierdist`` y no ``izquierd`` (el lado izquierdo), ni ``alcald``/``gobernaci`` (clientes).
DEFAULT_BLOCK_ROOTS: Final[tuple[str, ...]] = (
    "petris", "petric", "petrist", "uribis", "uribist", "duquis", "santist", "politic",
    "politiq", "elecci", "elector", "vot", "candidat", "comici", "sufragi", "president",
    "senador", "senado", "congresist", "concejal", "izquierdist", "derechist", "comunist",
    "socialist", "fascist", "guerriller", "paramilitar", "paraco", "paz total",
    "pacto historico", "centro democratico", "colombia humana",
)  # fmt: skip

#: R-07: fichas cortas que se unen para buscar términos partidos ("pet ro" -> "petro").
SHORT_TOKEN_MAX_LEN: Final[int] = 4
SHORT_JOIN_MAX_TOKENS: Final[int] = 4
SHORT_SUBSTRING_MIN_TERM: Final[int] = 5
#: Palabras cortas frecuentes del español: una ventana formada SOLO por ellas no se une
#: ("casi no" no es "casino"; "por no" no es "porno"; "el n.º" no es "eln").
COMMON_SHORT_WORDS: Final[frozenset[str]] = frozenset(
    {"a", "al", "ante", "con", "de", "del", "el", "en", "es", "la", "las", "le", "les", "lo",
     "los", "mas", "me", "mi", "mis", "muy", "ni", "no", "nos", "o", "os", "para", "pero", "por",
     "que", "se", "si", "sin", "su", "sus", "te", "tu", "tus", "un", "una", "uno", "unos", "y",
     "ya", "e", "u", "n", "ha", "han", "hay", "he", "hoy", "va", "van", "voy", "ver", "vez",
     "ves", "eso", "esa", "ese", "esta", "este", "esto", "era", "fue", "ser", "son", "sea",
     "soy", "asi", "aqui", "alli", "alla", "aca", "cada", "casi", "como", "cual", "dar", "da",
     "dan", "das", "doy", "dos", "tres", "mes", "dia", "ano", "bien", "mal", "solo", "sola",
     "tan", "todo", "toda", "otro", "otra", "hace", "haz", "pide", "mira", "usa", "pon", "ten",
     "ven", "tal", "tela", "hilo", "logo", "gran", "kit", "polo", "s", "m", "l", "xl", "xs",
     "xxl", "hora", "ojo", "fin", "vas", "ve", "ah", "eh", "oh", "uy", "sal", "mar",
     "san", "sur", "nada", "algo", "ropa", "seda", "lana", "lino", "jean", "azul", "rojo",
     "rosa", "gris", "oro", "ella", "ello", "ellos", "elle", "nuevo", "vida", "cosa", "tipo",
     "tono", "modo", "uso", "usos", "pie", "mano", "cara", "taza", "gorra", "bata", "saco"}
)  # fmt: skip

DEFAULT_EMOTICONS: Final[tuple[str, ...]] = (
    ":)", ":-)", ":(", ":-(", ":D", ":-D", ";)", ";-)", ":P", ":-P", ":p", "<3", ":'(", ":O",
    ":o", "^^", "^_^", "xD", "XD", "(:", ":3", "T_T", "-_-", ":*", "o_o", "O_O", ">:(", "=)",
    "8)", "8-)", ":v", ":V", ";D", ";-D", "XP", "xP", ">_<",
    ">.<", "^.^", "T.T", ";_;", ";-;", "o.o", "O.O", "-.-", "u_u", "U_U", "uwu", "UwU", "owo",
    "OwO", "(y)", "(Y)", "(n)", "</3", "=D", "=P", ":S", ":s", "(^_^)", "(*_*)",
    "(-_-)", "(>_<)", "\\o/", "\\(^o^)/",
)  # fmt: skip

MATERIALS: Final[tuple[str, ...]] = (
    "algodon", "poliester", "polyester", "lino", "licra", "lycra", "spandex", "elastano",
    "nailon", "nylon", "seda", "lana", "viscosa", "rayon", "denim", "jean", "drill", "pique",
    "dacron", "microfibra", "satin", "terciopelo", "cuero", "fibra", "fibras", "gabardina",
    "popelina", "franela", "jersey", "pima", "organico", "reciclado", "dry fit", "dryfit",
)  # fmt: skip

CAUSAL_PATTERNS: Final[tuple[str, ...]] = (
    r"\bporque\b", r"\bdebido a\b", r"\bgracias a\b", r"\bprovoc\w*", r"\bcausa\b",
    r"\bcausas\b", r"\bcausad\w*", r"\bcausan\b", r"\bpor culpa\b", r"\bse debe a\b",
    r"\bdemuestra\w*", r"\bprueba que\b", r"\bla razon es\b", r"\bconsecuencia\b",
    r"\bya que\b", r"\bpor eso\b", r"\bgenera(n)? (mas|un aumento|un incremento)\b",
    r"\bresultado de\b", r"\bocasion\w*", r"\bdetermina\w*",
)  # fmt: skip

# Negaciones explícitas de causalidad ("no demuestra una causa"): no son afirmaciones causales.
_CAUSAL_NEGATION: Final[re.Pattern[str]] = re.compile(
    r"\b(?:no|ni|sin|nunca)\s+(?:se\s+|llega\s+a\s+)?(?:\w+\s+){0,2}?"
    r"(?:demuestr\w*|prueb\w*|impli\w*|establec\w*|indic\w*|signific\w*|afirm\w*|es|son)\s+"
    r"(?:que\s+hay\s+)?(?:una\s+|la\s+|las\s+|unas\s+)?(?:relacion\s+(?:de\s+)?)?"
    r"(?:causa\w*|causalidad)\b"
)

_LEET: Final[dict[int, str]] = str.maketrans(
    {"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s"}
)

# --------------------------------------------------------------------------------------------
# Patrones (sobre texto plegado: NFKD sin tildes, minúsculas)
# --------------------------------------------------------------------------------------------
_NUM_WORDS: Final[str] = (
    r"(?:cero|uno|una|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce|trece|catorce|"
    r"quince|veinte|veinti\w+|treinta|cuarenta|cincuenta|sesenta|setenta|ochenta|noventa|cien|"
    r"ciento|doscientos|trescientos|cuatrocientos|quinientos|seiscientos|setecientos|"
    r"ochocientos|novecientos|millon|millones|medio|media)"
)
_UNIT_WORDS: Final[str] = (
    r"(?:por\s*ciento|pesos?|lucas?|lukas?|luquitas?|barras?|palos?|dolares|euros|mil|off|k)"
)
_MONEY_PATTERNS: Final[tuple[re.Pattern[str], ...]] = tuple(
    re.compile(p)
    for p in (
        r"(?<!\d)\d+(?:[.,]\d+)?\s*(?:%|por\s*ciento)",
        r"(?<!\d)(?<!\d\s)%",
        r"\bpor\s*ciento\b",
        r"\b(?:cop|usd|eur|dolar(?:es)?|pesos?)\b",
        r"\bmil(?:es)?\b",
        r"\bdescuent\w*",
        r"\bgratis\b|\bgratuit\w*|\bsin\s+(?:costo|cargo)\b|\bregalo\b",
        r"\b\d+\s?x\s?\d+\b",
        r"\bofert\w*",
        r"\brebaj\w*",
        r"\bpromo\w*",
        r"\bahorr\w*",
        r"\bliquidaci\w*",
        r"\bprecios?\b",
        r"\bcuotas?\b",
        r"\bfinanci\w*",
        r"\bcostos?\b",
        r"\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?",
        r"\d{5,}",
        # C-01: cifras sin símbolo ("25 lucas", "25K", "50 off", "25 000").
        r"(?<!\d)\d+(?:[.,]\d+)?\s*(?:k|lucas?|lukas?|luquitas?|barras?|palos?|off|mil)\b",
        r"(?<!\d)\d{1,3}(?:\s\d{3})+(?!\d)",
        # R-05: cifra con abreviatura de descuento ("70 dcto", "20dto", "30 pct").
        r"(?<!\d)\d+(?:[.,]\d+)?\s*(?:dcto|dto|dscto|descto|pct)",
        r"\b(?:a|desde|por|solo|valen|vale|cuestan?)\s+(?P<n>\d{2,}(?:[.,]\d+)?)",
        rf"\b{_NUM_WORDS}(?:\s+(?:y\s+)?{_NUM_WORDS})*\s+{_UNIT_WORDS}\b",
        r"\bmitad\s+de\b",
        rf"\b(?:paga|pague|llev[ae]|llevate)\s+(?:\d+|{_NUM_WORDS})\b",
    )
)
_CLAIM_PATTERNS: Final[tuple[re.Pattern[str], ...]] = tuple(
    re.compile(p)
    for p in (
        r"\bgarant\w*",
        r"\bentreg\w*",
        r"\benvios?\b",
        r"\bdomicilios?\b",
        r"\b\d+\s*(?:horas?|hrs?|h|dias?|semanas?|meses|minutos?)\b",
        r"\binmediat\w*",
        r"\bmismo\s+dia\b",
        r"\bexpress\b",
        r"\bdisponib\w*",
        r"\bstock\b|\bexistencias?\b|\binventario\b|\bagotad\w*",
        r"\bultimas?\s+unidades\b",
        r"\b(?:el|la)\s+mejor\b|\b(?:los|las)\s+mejores\b",
        r"\bnumero\s*(?:1|uno)\b",
        r"\blider\w*",
        r"\bunic[oa]s?\b",
        r"\bsin\s+igual\b|\binigualable\b",
        r"\bcertificad\w*",
        r"\btiempo\s+limitado\b|\bsolo\s+hoy\b|\bultimo\s+dia\b|\bhasta\s+agotar\b",
    )
)
_THOUSANDS_FULL: Final[re.Pattern[str]] = re.compile(r"\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?")
_DATE_LIKE: Final[re.Pattern[str]] = re.compile(r"\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}")

_EMAIL: Final[re.Pattern[str]] = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# B-01: lineal. El inicio solo puede estar al comienzo de un "token" (lookbehind), sin repetición
# anidada ni dependencia de una lista de TLD: cualquier ``token.token`` es un dominio.
_URL_SCHEME: Final[re.Pattern[str]] = re.compile(r"(?i)\b(?:https?://|www\.)\S+")
_DOMAIN: Final[re.Pattern[str]] = re.compile(
    r"(?<![\w.@/:-])(?:[a-z0-9-]+\.)+[a-z]{2,}(?![a-z0-9-])(?:/\S*)?"
)
_OBF_DOT: Final[re.Pattern[str]] = re.compile(r"(?i)[\[({]\s*(?:\.|dot|punto)\s*[\])}]")
_OBF_AT: Final[re.Pattern[str]] = re.compile(r"(?i)[\[({]\s*(?:@|at|arroba)\s*[\])}]")
_SPACED_DOT: Final[re.Pattern[str]] = re.compile(r"(?<=[A-Za-z0-9])[ \t]+\.[ \t]+(?=[A-Za-z0-9])")
_URL_OBFUSCATED: Final[re.Pattern[str]] = re.compile(
    r"(?i)\b(?:punto|dot)\s*(?:com|co|net|org|pe|lat|io|me|shop|store|app|info|biz|xyz|link|ly|"
    r"ec|mx|es|us|ai)\b|\barroba\b"
)
_MENTION: Final[re.Pattern[str]] = re.compile(r"(?<![\w@.])@([A-Za-z0-9_.]{2,30})")
# C-01: 7 o más dígitos ASCII ignorando hasta 3 separadores no alfanuméricos entre ellos (``:``
# se excluye para no tomar horarios como "8:00 - 17:00").
_PHONE: Final[re.Pattern[str]] = re.compile(
    r"(?<!\d)\+?\d(?:[^0-9A-Za-z\u00c0-\u00ff:]{0,3}\d){6,}(?!\d)"
)
_DIGIT_WORDS: Final[re.Pattern[str]] = re.compile(
    r"\b(?:(?:cero|uno|dos|tres|cuatro|cinco|seis|siete|ocho|nueve)\b[^a-z0-9]{0,3}){7,}"
)
_ASCII_EMOTICON: Final[re.Pattern[str]] = re.compile(
    r"(?<!\w)[:;=8xX][-'^o]?[()dDpPoO*/\\|3vV](?!\w)"
)
_HASHTAG_RE: Final[re.Pattern[str]] = re.compile(r"^#[^\W]{2,40}$")
_WORD: Final[re.Pattern[str]] = re.compile(r"[a-z]+")
_TOKEN: Final[re.Pattern[str]] = re.compile(r"[a-z0-9]+")
CLAIM_CONTEXT_WORDS: Final[int] = 3

_SPANISH_STOP: Final[frozenset[str]] = frozenset(
    [
        "de",
        "la",
        "el",
        "en",
        "y",
        "que",
        "los",
        "las",
        "un",
        "una",
        "con",
        "para",
        "por",
        "su",
        "tu",
        "tus",
        "sus",
        "al",
        "del",
        "es",
        "se",
        "lo",
        "como",
        "mas",
        "o",
        "te",
        "nos",
        "le",
        "les",
        "este",
        "esta",
        "estos",
        "estas",
        "ese",
        "esa",
        "muy",
        "sin",
        "sobre",
        "entre",
        "desde",
        "hasta",
        "ya",
        "si",
        "no",
        "tambien",
        "donde",
        "cada",
        "todo",
        "toda",
        "todos",
        "todas",
        "nuestro",
        "nuestra",
        "nuestros",
        "nuestras",
        "tienes",
        "puedes",
        "quieres",
        "cuando",
    ]
)
_ENGLISH_STOP: Final[frozenset[str]] = frozenset(
    [
        "the",
        "and",
        "of",
        "to",
        "is",
        "for",
        "with",
        "your",
        "you",
        "our",
        "in",
        "on",
        "at",
        "this",
        "that",
        "are",
        "be",
        "from",
        "by",
        "or",
        "an",
        "it",
        "we",
        "will",
        "can",
        "have",
        "has",
        "not",
        "but",
    ]
)


# --------------------------------------------------------------------------------------------
# Resultado
# --------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Violation:
    rule: str
    detail: str

    def __str__(self) -> str:
        return f"{self.rule}: {self.detail}"


@dataclass(frozen=True)
class ValidationReport:
    violations: tuple[Violation, ...] = ()

    @property
    def ok(self) -> bool:
        return not self.violations

    @property
    def reasons(self) -> list[str]:
        return [str(v) for v in self.violations]

    @property
    def summary(self) -> str:
        return "; ".join(self.reasons)


# --------------------------------------------------------------------------------------------
# Utilidades de normalización
# --------------------------------------------------------------------------------------------
def fold(text: str) -> str:
    """NFKD, sin marcas diacríticas, minúsculas (para comparar de forma tolerante)."""
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return stripped.casefold()


#: Homoglifos latinos y cirílicos frecuentes -> letra latina. La lista blanca ya los rechaza;
#: esto hace que además las reglas de contenido (dinero, bloqueo...) los vean como lo que imitan.
_CONFUSABLES: Final[dict[int, str]] = str.maketrans(
    {
        "ı": "i", "ᴅ": "d", "ɡ": "g", "ɘ": "e", "а": "a",
        "е": "e", "о": "o", "р": "p", "с": "c", "х": "x",
        "у": "y", "і": "i", "٪": "%", "ʙ": "b", "ᴀ": "a",
        "ᴇ": "e", "ɪ": "i", "ᴏ": "o", "ᴛ": "t", "ᴜ": "u",
    }
)  # fmt: skip


def canonical(text: str) -> str:
    """NFKC, sin marcas/formatos invisibles, homoglifos y dígitos Unicode pasados a ASCII."""
    out: list[str] = []
    for ch in unicodedata.normalize("NFKC", text).translate(_CONFUSABLES):
        category = unicodedata.category(ch)
        if category in {"Mn", "Me", "Cf"} or (category == "Cc" and ch != "\n"):
            continue
        out.append(str(unicodedata.digit(ch)) if category == "Nd" else ch)
    return "".join(out)


def _collapse_repeats(text: str) -> str:
    return re.sub(r"(.)\1+", r"\1", text)


#: F-05: cortes de un hashtag: minúscula->Mayúscula (``llegaManana``), MAYÚSCULAS->Palabra
#: (``DIANBogota``) y letra<->cifra (``Petro2026``, ``2x1``).
_HASHTAG_CUTS: Final[re.Pattern[str]] = re.compile(
    r"(?<=[a-záéíóúüñ])(?=[A-ZÁÉÍÓÚÜÑ])"
    r"|(?<=[A-ZÁÉÍÓÚÜÑ])(?=[A-ZÁÉÍÓÚÜÑ][a-záéíóúüñ])"
    r"|(?<=[^\W\d_])(?=\d)|(?<=\d)(?=[^\W\d_])"
)


def decompose_hashtag(tag: str) -> str:
    """F-05: palabras de un hashtag (``#llegaManana`` -> ``llega Manana``; ``#Petro2026`` ->
    ``Petro 2026``; ``#envio_gratis`` -> ``envio gratis``). TODAS las reglas de contenido se
    aplican también a este texto."""
    body = tag.lstrip("#").replace("_", " ")
    return _HASHTAG_CUTS.sub(" ", body)


def _compact(text: str) -> str:
    return re.sub(r"\s+", "", text)


def _stem(word: str) -> str:
    return word[:-1] if len(word) > 3 and word.endswith("s") else word


class _Authorized:
    """Vista plegada de los datos autorizados (promociones vigentes según el reloj)."""

    def __init__(self, facts: AuthorizedFacts, now: datetime) -> None:
        promos = [p for p in facts.promotions if p.is_valid_at(now)]
        chunks: list[str] = []
        for promo in promos:
            chunks += [promo.title, promo.authorized_conditions]
        chunks += list(facts.authorized_prices) + list(facts.approved_claims)
        chunks += list(facts.materials)
        self.text = fold(unicodedata.normalize("NFKC", " \n ".join(chunks)))
        self.compact = _compact(self.text)
        self.stems = {_stem(w) for w in _WORD.findall(self.text)}
        self.tokens = [_stem(t) for t in _TOKEN.findall(self.text)]
        self.phones = {phone_key(p) for p in facts.official_phones}
        self.emails = {e.strip().lower() for e in facts.official_emails}
        self.domains = {_bare_host(d) for d in facts.allowed_domains}
        self.mentions = {m.strip().lstrip("@").lower() for m in facts.allowed_mentions}

    def has_numeric(self, token: str) -> bool:
        needle = _compact(token)
        pattern = r"(?<![\d.,])" + re.escape(needle) + r"(?!\d)"
        return re.search(pattern, self.compact) is not None

    def has_window(self, tokens: Sequence[str]) -> bool:
        """¿Aparece esa secuencia de palabras, contigua y en orden, en los datos autorizados?"""
        n = len(tokens)
        if n == 0:
            return True
        return any(self.tokens[i : i + n] == list(tokens) for i in range(len(self.tokens) - n + 1))

    def has_phrase(self, token: str) -> bool:
        words = [_stem(w) for w in _WORD.findall(token)]
        if not words:
            return _compact(token) in self.compact
        if len(words) == 1:
            return words[0] in self.stems
        return " ".join(words) in " ".join(_stem(w) for w in _WORD.findall(self.text))


def phone_key(value: str) -> str:
    digits = re.sub(r"\D", "", value)
    return digits[2:] if len(digits) == 12 and digits.startswith("57") else digits


def _bare_host(value: str) -> str:
    host = value.strip().lower()
    if "//" in host:
        host = urlsplit(host).hostname or host
    host = host.split("/", 1)[0]
    return host.removeprefix("www.")


def _roots_pattern(roots: Iterable[str]) -> re.Pattern[str]:
    """Raíces al comienzo de una palabra con cualquier terminación (lineal: sin anidar)."""
    alternatives = sorted({r"\s+".join(map(re.escape, r.split())) for r in roots}, reverse=True)
    return re.compile(r"(?<![a-z0-9])(?:" + "|".join(alternatives) + r")[a-z]*")


# --------------------------------------------------------------------------------------------
# Validador
# --------------------------------------------------------------------------------------------
class CopyValidator:
    """Validador determinista y obligatorio de textos comerciales."""

    def __init__(
        self,
        clock: Clock | None = None,
        *,
        extra_blocklist: Iterable[str] = (),
        extra_emoticons: Iterable[str] = (),
    ) -> None:
        self._clock = clock or SystemClock()
        blocked = {fold(t).strip() for t in (*DEFAULT_BLOCKLIST, *extra_blocklist) if t.strip()}
        self._blocklist = tuple(sorted(blocked))
        self._blocklist_collapsed = tuple(sorted({_collapse_repeats(t) for t in blocked}))
        self._roots = _roots_pattern(DEFAULT_BLOCK_ROOTS)
        self._roots_collapsed = _roots_pattern(_collapse_repeats(r) for r in DEFAULT_BLOCK_ROOTS)
        self._emoticons = tuple(dict.fromkeys((*DEFAULT_EMOTICONS, *extra_emoticons)))

    # -- API pública -------------------------------------------------------------------------
    def validate_copy(
        self,
        copy: PlatformCopy,
        facts: AuthorizedFacts,
        *,
        now: datetime | None = None,
        stop_reason: str | None = None,
    ) -> ValidationReport:
        return self.validate(
            copy.platform,
            copy.text,
            copy.cta,
            copy.hashtags,
            facts,
            now=now,
            stop_reason=stop_reason,
        )

    def validate(
        self,
        platform: Platform,
        text: str,
        cta: str,
        hashtags: Sequence[str],
        facts: AuthorizedFacts,
        *,
        now: datetime | None = None,
        stop_reason: str | None = None,
        require_cta: bool = True,
    ) -> ValidationReport:
        moment = now or self._clock.now()
        auth = _Authorized(facts, moment)
        found: list[Violation] = []

        if stop_reason is not None and stop_reason != "end_turn":  # (k)
            found.append(Violation("STOP_REASON", f"la generación terminó con «{stop_reason}»"))
        if not text.strip():
            found.append(Violation("VACIO", "el texto está vacío"))
        elif len(text.strip()) < MIN_TEXT_CHARS:
            found.append(Violation("VACIO", "el texto es demasiado corto"))
        if require_cta and not cta.strip():
            found.append(Violation("VACIO", "falta el llamado a la acción"))

        # F-05: cada hashtag también se analiza descompuesto en palabras (una línea por hashtag).
        hashtag_body = "\n".join(decompose_hashtag(h) for h in hashtags)
        found += self._check_hashtags(platform, hashtags)
        found += self._check_length(platform, text, cta, hashtags)
        for label, part in (("texto", text), ("cta", cta)):
            if "#" in part:
                found.append(Violation("HASHTAG", f"el {label} no puede llevar # (usa el campo)"))

        # Texto completo sobre el que se aplican las reglas de contenido.
        parts = [p for p in (text, cta, "\n".join(hashtags)) if p]
        raw = "\n".join(parts)
        norm = canonical(raw)
        content = norm + "\n" + canonical(hashtag_body) if hashtags else norm

        found += self.check_chars(raw)  # (a) (j)
        found += self.check_whitelist(raw)  # C-01
        if len(raw) > MAX_CHARS[platform] + LENGTH_SHORT_CIRCUIT_MARGIN:
            return ValidationReport(tuple(dict.fromkeys(found)))  # B-01: no se analiza más
        found += self._check_emoticons(norm)  # (a)
        found += self.check_blocklist(content)  # (d)
        found += self._check_contact(norm, auth)  # (e) (f) (g)
        semantic = fold(content.replace("\n", " "))
        semantic = self._without_official_phones(semantic, auth)
        found += self._check_money(norm, semantic, auth)  # (b)
        found += self._check_claims(semantic, auth)  # (c)
        found += self._check_language(norm)  # (i)
        # C-01 (2.ª reauditoría): reglas estructurales de lista blanca (``ai/structural.py``).
        structural = check_structure(content, StructuralFacts.build(facts, moment))
        found += [Violation(f.rule, f.detail) for f in structural]

        unique = tuple(dict.fromkeys(found))
        return ValidationReport(unique)

    # -- reglas ------------------------------------------------------------------------------
    @staticmethod
    def check_chars(raw: str) -> list[Violation]:
        out: list[Violation] = []
        emojis = find_emojis(raw)
        if emojis:
            codes = " ".join(f"U+{ord(c):04X}" for c in emojis[:6])
            out.append(Violation("EMOJI", f"contiene emojis o símbolos pictográficos ({codes})"))
        bad: dict[str, None] = {}
        for ch in unicodedata.normalize("NFC", raw):  # NFC: é compuesta no es una marca suelta
            category = unicodedata.category(ch)
            if ch == "\n":
                continue
            # Mn/Me: marcas invisibles (U+034F, U+180B-D, U+17B4-5...) que parten las palabras.
            if category in {"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp", "Mn", "Me"}:
                bad.setdefault(f"U+{ord(ch):04X}")
        if bad:
            out.append(
                Violation(
                    "CONTROL",
                    "contiene caracteres de control, de ancho cero o bidireccionales ("
                    + " ".join(list(bad)[:6])
                    + ")",
                )
            )
        return out

    @staticmethod
    def check_whitelist(raw: str) -> list[Violation]:
        """Solo ASCII imprimible, salto de línea y las letras/puntuación del español (C-01)."""
        bad: dict[str, None] = {}
        for ch in unicodedata.normalize("NFC", raw):
            if not (" " <= ch <= "~") and ch not in ALLOWED_EXTRA_CHARS:
                bad.setdefault(f"U+{ord(ch):04X}")
        if not bad:
            return []
        return [
            Violation(
                "CARACTER",
                "contiene caracteres fuera de la lista permitida (" + " ".join(list(bad)[:6]) + ")",
            )
        ]

    @staticmethod
    def _without_official_phones(semantic: str, auth: _Authorized) -> str:
        def keep_or_blank(match: re.Match[str]) -> str:
            return " " if phone_key(match.group(0)) in auth.phones else match.group(0)

        return _PHONE.sub(keep_or_blank, semantic) if auth.phones else semantic

    def _check_emoticons(self, norm: str) -> list[Violation]:
        for emoticon in self._emoticons:
            pattern = re.escape(emoticon)
            if emoticon[0].isalnum():
                pattern = r"(?<!\w)" + pattern
            if emoticon[-1].isalnum():
                pattern += r"(?!\w)"
            if re.search(pattern, norm):
                return [Violation("EMOJI", f"contiene el emoticono «{emoticon}»")]
        if _ASCII_EMOTICON.search(norm):
            return [Violation("EMOJI", "contiene un emoticono")]
        return []

    def check_blocklist(self, norm: str) -> list[Violation]:
        base = fold(norm)
        hits: list[str] = []
        # C-01: dentro de una secuencia deletreada el término puede ir pegado a un conector
        # ("a p e t r o" -> "apetro"): se busca como subcadena de cada secuencia.
        for run in spelled_runs(base):
            for form in (run, run.translate(_LEET)):
                hits += [t for t in self._blocklist if len(t) >= 3 and t in form and t not in hits]
        # C-01: también sobre la forma compactada ("p e t r o", "p.e.t.r.o", "pe-tro" -> petro).
        spelled = compact_spelled(base)
        base = "\n".join((base, spelled, compact_joined(spelled)))
        leet = base.translate(_LEET)
        collapsed = _collapse_repeats(leet)
        for variant, terms in ((base, self._blocklist), (leet, self._blocklist),
                               (collapsed, self._blocklist_collapsed)):  # fmt: skip
            for term in terms:
                if term not in hits and re.search(
                    r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", variant
                ):
                    hits.append(term)
        windows = self._short_windows(fold(norm))
        hits += [t for t in self._short_token_hits(windows) if t not in hits]
        # F-05: raíces (derivados: "petrista", "uribista", "votar", "candidato"), también en
        # las formas compactadas, leet, deletreadas y partidas en fichas cortas.
        candidates = (
            (base, self._roots),
            (leet, self._roots),
            (collapsed, self._roots_collapsed),
            ("\n".join(spelled_runs(fold(norm))), self._roots),
            ("\n".join(windows), self._roots),
        )
        for variant, pattern in candidates:
            match = pattern.search(variant)
            if match and match.group(0) not in hits:
                hits.append(match.group(0))
        if hits:
            return [Violation("BLOQUEO", "contiene términos no permitidos: " + ", ".join(hits[:5]))]
        return []

    def _short_token_hits(self, windows: Sequence[str]) -> list[str]:
        """R-07: términos partidos en trozos cortos ("pet ro", "ur ibe", "du que", "pe tro").

        Une cada ventana de 2 a ``SHORT_JOIN_MAX_TOKENS`` fichas seguidas de
        ``SHORT_TOKEN_MAX_LEN`` letras o menos, y compara el resultado (y su forma leet) con la
        lista de bloqueo: igualdad para todos los términos y subcadena para los de 5 letras o
        más (``a pet ro`` -> ``apetro``). Las ventanas formadas SOLO por palabras comunes del
        español ("casi no", "por no") se omiten para no fabricar falsos positivos.
        """
        if not windows:
            return []
        exact = set(windows)
        blob = "\n".join(windows)
        return [
            term
            for term in self._blocklist
            if term in exact or (len(term) >= SHORT_SUBSTRING_MIN_TERM and term in blob)
        ]

    @staticmethod
    def _short_windows(folded: str) -> list[str]:
        """Ventanas unidas de fichas cortas (y su forma leet) para ``_short_token_hits``."""
        tokens = _TOKEN.findall(folded)
        windows: list[str] = []
        for start in range(len(tokens)):
            if len(tokens[start]) > SHORT_TOKEN_MAX_LEN:
                continue
            for size in range(2, SHORT_JOIN_MAX_TOKENS + 1):
                chunk = tokens[start : start + size]
                if len(chunk) < size or len(chunk[-1]) > SHORT_TOKEN_MAX_LEN:
                    break
                if all(t in COMMON_SHORT_WORDS for t in chunk):
                    continue
                joined = "".join(chunk)
                windows += [joined, joined.translate(_LEET)]
        return list(dict.fromkeys(windows))  # sin repetidas: los textos repetitivos no cuestan

    def _check_contact(self, norm: str, auth: _Authorized) -> list[Violation]:
        out: list[Violation] = []
        # correos
        without_emails = norm
        for match in _EMAIL.finditer(norm):
            email = match.group(0).lower()
            if email not in auth.emails:
                out.append(Violation("CORREO", f"correo no autorizado «{email}»"))
            without_emails = without_emails.replace(match.group(0), " ")
        # urls (C-01: se desofuscan "[.]", "(.)", " . " y "(at)" y se analiza el texto plegado)
        urls = _SPACED_DOT.sub(".", _OBF_DOT.sub(".", without_emails))
        urls = fold(_OBF_AT.sub("@", urls))
        for email_match in _EMAIL.finditer(urls):
            email = email_match.group(0)
            if email not in auth.emails:
                out.append(Violation("CORREO", f"correo no autorizado «{email}»"))
            urls = urls.replace(email, " ")
        candidates = [m.group(0) for m in _URL_SCHEME.finditer(urls)]
        candidates += [m.group(0) for m in _DOMAIN.finditer(_URL_SCHEME.sub(" ", urls))]
        for candidate in candidates:
            reason = self._url_problem(candidate.rstrip(".,;:)"), auth)
            if reason:
                out.append(Violation("URL", reason))
        if _URL_OBFUSCATED.search(urls):
            out.append(Violation("URL", "contiene una dirección web o correo ofuscado"))
        # menciones
        for match in _MENTION.finditer(without_emails):
            handle = match.group(1).lower().rstrip(".")
            if handle not in auth.mentions:
                out.append(Violation("MENCION", f"mención no autorizada «@{handle}»"))
        # teléfonos
        for match in _PHONE.finditer(without_emails):
            raw = match.group(0).strip()
            if _THOUSANDS_FULL.fullmatch(raw) or _DATE_LIKE.fullmatch(raw):
                continue
            digits = re.sub(r"\D", "", raw)
            if len(digits) >= 7 and phone_key(raw) not in auth.phones:
                out.append(Violation("TELEFONO", "contiene un teléfono que no es el oficial"))
        if _DIGIT_WORDS.search(fold(without_emails)):
            out.append(Violation("TELEFONO", "contiene un número escrito con letras"))
        return out

    @staticmethod
    def _url_problem(url: str, auth: _Authorized) -> str:
        candidate = url if "//" in url else "//" + url
        parts = urlsplit(candidate)
        host = (parts.hostname or "").lower().removeprefix("www.")
        if parts.username or parts.password:
            return f"enlace con credenciales no permitido «{host}»"
        if host in {"wa.me", "api.whatsapp.com"}:
            digits = phone_key(parts.path.strip("/") or parts.query)
            if digits in auth.phones and digits:
                return ""
            return "enlace de WhatsApp que no corresponde al número oficial"
        if any(host == d or host.endswith("." + d) for d in auth.domains if d):
            return ""
        return f"enlace no autorizado «{host}»"

    @staticmethod
    def _check_money(norm: str, semantic: str, auth: _Authorized) -> list[Violation]:
        out: list[Violation] = []
        # Símbolos de moneda (categoría Sc): $, euro, libra...
        for ch in dict.fromkeys(c for c in norm if unicodedata.category(c) == "Sc"):
            if ch not in auth.text:
                out.append(Violation("DINERO", f"símbolo de moneda «{ch}» sin respaldo"))
        for pattern in _MONEY_PATTERNS:
            for match in pattern.finditer(semantic):
                piece = (match.groupdict().get("n") or match.group(0)).strip()
                numeric = any(c.isdigit() for c in piece) or piece == "%"
                if numeric and phone_key(piece) in auth.phones:
                    continue  # el teléfono oficial no es una cifra comercial
                ok = auth.has_numeric(piece) if numeric else auth.has_phrase(piece)
                if not ok:
                    out.append(
                        Violation("DINERO", f"cifra o término comercial sin respaldo «{piece}»")
                    )
        return out

    @staticmethod
    def _check_claims(semantic: str, auth: _Authorized) -> list[Violation]:
        out: list[Violation] = []
        for pattern in _CLAIM_PATTERNS:
            for match in pattern.finditer(semantic):
                token = match.group(0).strip()
                has_digits = any(c.isdigit() for c in token)
                if has_digits:
                    backed = auth.has_numeric(token)
                else:
                    # La afirmación debe aparecer con su contexto inmediato ("garantía de 30
                    # días"): que la palabra exista en otra frase aprobada no basta.
                    size = len(_TOKEN.findall(token)) + CLAIM_CONTEXT_WORDS
                    window = _TOKEN.findall(semantic[match.start() :])[:size]
                    backed = auth.has_window([_stem(t) for t in window])
                if not backed:
                    out.append(Violation("AFIRMACION", f"afirmación sin respaldo «{token}»"))
        words = _WORD.findall(semantic)
        for material in dict.fromkeys(w for w in words if w in MATERIALS):
            if not auth.has_phrase(material):
                out.append(Violation("MATERIAL", f"material no autorizado «{material}»"))
        if "dry fit" in semantic and not auth.has_phrase("dry fit"):
            out.append(Violation("MATERIAL", "material no autorizado «dry fit»"))
        return out

    @staticmethod
    def _check_language(norm: str) -> list[Violation]:
        for ch in norm:
            if ch.isalpha() and not unicodedata.name(ch, "").startswith("LATIN"):
                return [Violation("IDIOMA", "contiene letras de otro alfabeto")]
        words = _WORD.findall(fold(norm))
        spanish = sum(1 for w in words if w in _SPANISH_STOP)
        english = sum(1 for w in words if w in _ENGLISH_STOP)
        if len(words) >= 6 and (spanish / len(words) < 0.12 or english >= spanish):
            return [Violation("IDIOMA", "el texto no parece estar en español")]
        if english > spanish and english >= 2:
            return [Violation("IDIOMA", "el texto no parece estar en español")]
        return []

    @staticmethod
    def _check_length(
        platform: Platform, text: str, cta: str, hashtags: Sequence[str]
    ) -> list[Violation]:
        out: list[Violation] = []
        caption = "\n\n".join(p for p in (text.strip(), cta.strip(), " ".join(hashtags)) if p)
        limit = MAX_CHARS[platform]
        if len(caption) > limit:
            out.append(
                Violation("LONGITUD", f"{len(caption)} caracteres; máximo {limit} en {platform}")
            )
        if len(cta) > MAX_CTA_CHARS:
            out.append(Violation("LONGITUD", f"el llamado a la acción supera {MAX_CTA_CHARS}"))
        if len(hashtags) > MAX_HASHTAGS_BY_PLATFORM[platform]:
            out.append(
                Violation(
                    "HASHTAG",
                    f"{len(hashtags)} hashtags; máximo {MAX_HASHTAGS_BY_PLATFORM[platform]}"
                    f" en {platform}",
                )
            )
        return out

    @staticmethod
    def _check_hashtags(platform: Platform, hashtags: Sequence[str]) -> list[Violation]:
        out: list[Violation] = []
        seen: set[str] = set()
        for tag in hashtags:
            body = tag[1:]
            valid = (
                bool(_HASHTAG_RE.match(tag))
                and all(c.isalnum() or c == "_" for c in body)
                and MIN_HASHTAG_BODY <= len(body) <= MAX_HASHTAG_BODY
                and not body.isdigit()
            )
            if not valid:
                out.append(Violation("HASHTAG", f"hashtag no válido «{tag}»"))
            key = tag.casefold()
            if key in seen:
                out.append(Violation("HASHTAG", f"hashtag repetido «{tag}»"))
            seen.add(key)
        return out


# --------------------------------------------------------------------------------------------
# Análisis: nunca causalidad, siempre con datos y sin proponer dinero/descuentos
# --------------------------------------------------------------------------------------------
class AnalysisValidator:
    """Reglas deterministas para las recomendaciones del análisis (Prompt maestro, sección 16)."""

    _MONEY = re.compile(
        r"\b(?:descuent|rebaj|ofert|promo|gratis|precio|liquidaci|cop\b|usd\b|peso)\w*"
    )

    def __init__(self) -> None:
        self._causal = tuple(re.compile(p) for p in CAUSAL_PATTERNS)
        self._copy = CopyValidator()

    def validate(self, recommendation: Recommendation) -> ValidationReport:
        found: list[Violation] = []
        if not recommendation.supporting_data:
            found.append(Violation("SIN_DATOS", "la recomendación no cita datos que la sustenten"))
        parts = [
            recommendation.title,
            recommendation.proposal,
            recommendation.caveats,
            *(f"{d.metric} {d.observation}" for d in recommendation.supporting_data),
        ]
        text = "\n".join(parts)
        folded = fold(unicodedata.normalize("NFKC", text))
        folded = _CAUSAL_NEGATION.sub(" ", folded)
        for pattern in self._causal:
            match = pattern.search(folded)
            if match:
                found.append(
                    Violation("CAUSALIDAD", f"afirmación causal no permitida «{match.group(0)}»")
                )
        found += self._copy.check_chars(text)
        found += self._copy.check_blocklist(text)
        # Las recomendaciones no pueden proponer precios, descuentos ni promociones nuevas (T-38).
        proposal = fold(unicodedata.normalize("NFKC", recommendation.proposal))
        money = self._MONEY.search(proposal)
        if money or any(unicodedata.category(c) == "Sc" for c in proposal):
            found.append(
                Violation("DINERO", "la recomendación no puede proponer precios ni descuentos")
            )
        return ValidationReport(tuple(dict.fromkeys(found)))
