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

DEFAULT_EMOTICONS: Final[tuple[str, ...]] = (
    ":)", ":-)", ":(", ":-(", ":D", ":-D", ";)", ";-)", ":P", ":-P", ":p", "<3", ":'(", ":O",
    ":o", "^^", "^_^", "xD", "XD", "(:", ":3", "T_T", "-_-", ":*", "o_o", "O_O", ">:(", "=)",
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
_MONEY_PATTERNS: Final[tuple[re.Pattern[str], ...]] = tuple(
    re.compile(p)
    for p in (
        r"\d+(?:[.,]\d+)?\s*(?:%|por\s*ciento)",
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

_EMAIL: Final[re.Pattern[str]] = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_TLDS: Final[str] = (
    "com|co|net|org|io|me|ly|gl|link|shop|store|app|info|biz|xyz|site|online|tk|ru|cn|top|"
    "click|page|dev|ai|us|es|mx|edu|gov|ee|to|cc|tv|ws|vip|club|live|cloud|website|tech"
)
_URL: Final[re.Pattern[str]] = re.compile(
    rf"(?i)(?:\b(?:https?://|www\.)\S+|\b(?:[a-z0-9-]+\.)+(?:{_TLDS})\b(?:/\S*)?"
    r"|\b[a-z0-9-]+\.[a-z]{2,}/\S+)"
)
_URL_OBFUSCATED: Final[re.Pattern[str]] = re.compile(
    r"(?i)\b(?:punto|dot)\s*(?:com|co|net|org)\b|\barroba\b"
)
_MENTION: Final[re.Pattern[str]] = re.compile(r"(?<![\w@.])@([A-Za-z0-9_.]{2,30})")
_PHONE: Final[re.Pattern[str]] = re.compile(r"(?<![\w.,])\+?\d[\d\s().-]{5,}\d(?![\w])")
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


def _collapse_repeats(text: str) -> str:
    return re.sub(r"(.)\1+", r"\1", text)


def _split_camel(text: str) -> str:
    return re.sub(r"(?<=[a-záéíóúñ0-9])(?=[A-ZÁÉÍÓÚÑ])", " ", text).replace("_", " ")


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

        hashtag_body = " ".join(_split_camel(h.lstrip("#")) for h in hashtags)
        found += self._check_hashtags(platform, hashtags)
        found += self._check_length(platform, text, cta, hashtags)
        for label, part in (("texto", text), ("cta", cta)):
            if "#" in part:
                found.append(Violation("HASHTAG", f"el {label} no puede llevar # (usa el campo)"))

        # Texto completo sobre el que se aplican las reglas de contenido.
        parts = [p for p in (text, cta, "\n".join(hashtags)) if p]
        raw = "\n".join(parts)
        norm = unicodedata.normalize("NFKC", raw)

        found += self.check_chars(raw)  # (a) (j)
        found += self._check_emoticons(norm)  # (a)
        found += self.check_blocklist(norm + "\n" + hashtag_body)  # (d)
        found += self._check_contact(norm, auth)  # (e) (f) (g)
        semantic = fold(norm.replace("\n", " ")) + " " + fold(hashtag_body)
        found += self._check_money(norm, semantic, auth)  # (b)
        found += self._check_claims(semantic, auth)  # (c)
        found += self._check_language(norm)  # (i)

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
        for ch in raw:
            category = unicodedata.category(ch)
            if ch == "\n":
                continue
            if category in {"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"}:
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

    def _check_emoticons(self, norm: str) -> list[Violation]:
        for emoticon in self._emoticons:
            pattern = re.escape(emoticon)
            if emoticon[0].isalnum():
                pattern = r"(?<!\w)" + pattern
            if emoticon[-1].isalnum():
                pattern += r"(?!\w)"
            if re.search(pattern, norm):
                return [Violation("EMOJI", f"contiene el emoticono «{emoticon}»")]
        return []

    def check_blocklist(self, norm: str) -> list[Violation]:
        base = fold(norm)
        leet = base.translate(_LEET)
        collapsed = _collapse_repeats(leet)
        hits: list[str] = []
        for variant, terms in ((base, self._blocklist), (leet, self._blocklist),
                               (collapsed, self._blocklist_collapsed)):  # fmt: skip
            for term in terms:
                if term not in hits and re.search(
                    r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", variant
                ):
                    hits.append(term)
        if hits:
            return [Violation("BLOQUEO", "contiene términos no permitidos: " + ", ".join(hits[:5]))]
        return []

    def _check_contact(self, norm: str, auth: _Authorized) -> list[Violation]:
        out: list[Violation] = []
        # correos
        without_emails = norm
        for match in _EMAIL.finditer(norm):
            email = match.group(0).lower()
            if email not in auth.emails:
                out.append(Violation("CORREO", f"correo no autorizado «{email}»"))
            without_emails = without_emails.replace(match.group(0), " ")
        # urls
        for match in _URL.finditer(without_emails):
            reason = self._url_problem(match.group(0).rstrip(".,;:)"), auth)
            if reason:
                out.append(Violation("URL", reason))
        if _URL_OBFUSCATED.search(without_emails):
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
                piece = match.group(0).strip()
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
