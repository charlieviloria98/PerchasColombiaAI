"""Logging estructurado JSON con rotación y redacción automática de secretos."""

from __future__ import annotations

import json
import logging
import re
import threading
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, Final

REDACTED: Final[str] = "[REDACTED]"

# Claves cuyo valor se redacta siempre (en dicts / extras).
_SENSITIVE_KEY = re.compile(
    r"(token|secret|password|passwd|api[_-]?key|authorization|credential|refresh)", re.IGNORECASE
)

# Formatos de token reconocibles por sí solos (los reutiliza el escáner del pre-commit).
_FORMAT_PATTERNS: Final[tuple[tuple[re.Pattern[str], str], ...]] = (
    (re.compile(r"sk-ant-[A-Za-z0-9_\-]{8,}"), REDACTED),
    (re.compile(r"sk-[A-Za-z0-9_\-]{16,}"), REDACTED),
    (re.compile(r"EAA[A-Za-z0-9]{20,}"), REDACTED),
    (re.compile(r"ya29\.[A-Za-z0-9_\-.]+"), REDACTED),
    (re.compile(r"\b1//[A-Za-z0-9_\-]{20,}"), REDACTED),
    # TikTok: access token (act.) y refresh token (rft.) (M-01).
    (re.compile(r"\b(?:act|rft)\.[A-Za-z0-9_\-.]{8,}"), REDACTED),
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=\-]+"), f"Bearer {REDACTED}"),
)

# Patrones que dependen del contexto (no sirven como detector de formato en código fuente).
_CONTEXT_PATTERNS: Final[tuple[tuple[re.Pattern[str], str], ...]] = (
    # Cabecera Authorization con esquema: se redacta la credencial completa, no solo el
    # esquema (Basic, OAuth, Token, Digest, etc.) (M-01).
    (
        re.compile(
            r"""(?ix)
            (?P<key>["']?authorization["']?\s*[:=]\s*["']?
                (?:basic|oauth|bearer|token|digest|negotiate|ntlm|apikey|key)\s+)
            (?P<val>[^\s,;"'}\]]+)
            """
        ),
        rf"\g<key>{REDACTED}",
    ),
    # Parámetros OAuth de querystring: código de autorización, state y apoyos (M-01).
    (
        re.compile(
            r"(?i)(?P<key>(?<![\w\-])(?:code|state|appsecret_proof|client_secret|refresh_token"
            r"|access_token|id_token|code_verifier)=)(?P<val>[^&\s\"'#]+)"
        ),
        rf"\g<key>{REDACTED}",
    ),
)

# Clave=valor genérico. Antes era una sola regex con ``[\w\-]*`` a ambos lados de la palabra
# clave: coste cuadrático (ReDoS) con rachas largas. Ahora se localiza ``clave<sep>`` con una regex
# lineal (la clave solo puede empezar al inicio de una racha de caracteres de palabra), se
# comprueba la palabra clave en la propia clave y el valor se lee con una regex "pegajosa".
_GENERIC_KEY_SEP: Final[re.Pattern[str]] = re.compile(
    r"""(?<![\w\-])(?P<key>["']?[\w\-]+["']?)(?P<sep>\s*[:=]\s*)"""
)
_GENERIC_KEYWORD: Final[re.Pattern[str]] = re.compile(
    r"token|secret|password|passwd|api[_-]?key|authorization", re.IGNORECASE
)
_GENERIC_VALUE: Final[re.Pattern[str]] = re.compile(r""""[^"]*"|'[^']*'|[^\s,&;}\]]+""")


def _redact_generic(text: str) -> str:
    out: list[str] = []
    pos = 0
    scan = 0
    while True:
        match = _GENERIC_KEY_SEP.search(text, scan)
        if match is None:
            break
        if _GENERIC_KEYWORD.search(match.group("key")):
            value = _GENERIC_VALUE.match(text, match.end())
            if value is not None:
                out.append(text[pos : match.end()])
                out.append(REDACTED)
                pos = scan = value.end()
                continue
        scan = match.end()
    out.append(text[pos:])
    return "".join(out)


_TEXT_PATTERNS: Final[tuple[tuple[re.Pattern[str], str], ...]] = (
    *_FORMAT_PATTERNS,
    *_CONTEXT_PATTERNS,
)

# Patrones de formato de token (sin las reglas de contexto ni la genérica clave=valor). Los
# reutiliza el escáner de secretos del pre-commit para detectar los mismos formatos.
TOKEN_FORMAT_PATTERNS: Final[tuple[re.Pattern[str], ...]] = tuple(
    pattern for pattern, _ in _FORMAT_PATTERNS
)

# Valores literales de secretos cargados en el proceso (T-11): se redactan donde aparezcan.
_MIN_SECRET_LENGTH: Final[int] = 8
_known_secrets: set[str] = set()
_known_secrets_lock = threading.Lock()

# Loggers de terceros que pueden registrar URLs con tokens: se fijan en WARNING.
NOISY_LOGGERS: Final[tuple[str, ...]] = (
    "httpx",
    "httpcore",
    "httpx2",
    "httpcore2",
    "urllib3",
    "anthropic",
    "googleapiclient",
    "uvicorn.access",
)

# Atributos estándar de LogRecord (no son "extras" del usuario).
_STANDARD_ATTRS: Final[frozenset[str]] = frozenset(
    logging.LogRecord("", 0, "", 0, "", None, None).__dict__
) | {"message", "asctime", "taskName"}

_HANDLER_NAME: Final[str] = "perchas_json_file"


def register_secret(value: str) -> None:
    """Registra el valor literal de un secreto para que el logger lo redacte siempre."""
    if len(value) >= _MIN_SECRET_LENGTH:
        with _known_secrets_lock:
            _known_secrets.add(value)


def clear_registered_secrets() -> None:
    """Olvida los secretos registrados (para pruebas)."""
    with _known_secrets_lock:
        _known_secrets.clear()


def redact_text(text: str) -> str:
    """Redacta patrones de secretos y valores literales de secretos registrados."""
    with _known_secrets_lock:
        literals = sorted(_known_secrets, key=len, reverse=True)
    for literal in literals:
        text = text.replace(literal, REDACTED)
    for pattern, replacement in _TEXT_PATTERNS:
        text = pattern.sub(replacement, text)
    return _redact_generic(text)


def redact_value(value: Any, key: str | None = None) -> Any:
    """Redacta recursivamente dicts/listas/strings; por clave sensible o por patrón."""
    if key is not None and _SENSITIVE_KEY.search(key) and value is not None:
        return REDACTED
    if isinstance(value, dict):
        return {str(k): redact_value(v, str(k)) for k, v in value.items()}
    if isinstance(value, list | tuple | set | frozenset):
        return [redact_value(v) for v in value]
    if isinstance(value, str):
        return redact_text(value)
    if value is None or isinstance(value, bool | int | float):
        return value
    return redact_text(str(value))


class RedactingFilter(logging.Filter):
    """Redacta mensaje, argumentos, extras y texto de excepciones antes de formatear."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact_text(record.getMessage())
        record.args = None
        if record.exc_info:
            record.exc_text = redact_text(logging.Formatter().formatException(record.exc_info))
            record.exc_info = None
        elif record.exc_text:
            record.exc_text = redact_text(record.exc_text)
        for name in list(record.__dict__):
            if name not in _STANDARD_ATTRS:
                record.__dict__[name] = redact_value(record.__dict__[name], name)
        return True


class JsonFormatter(logging.Formatter):
    """Una línea JSON por evento."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for name, value in record.__dict__.items():
            if name not in _STANDARD_ATTRS:
                payload[name] = value
        if record.exc_text:
            payload["exception"] = record.exc_text
        elif record.exc_info:
            payload["exception"] = redact_text(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False, default=str)


def setup_logging(
    logs_dir: Path,
    level: int = logging.INFO,
    *,
    max_bytes: int = 5_000_000,
    backup_count: int = 5,
) -> logging.Handler:
    """Instala (de forma idempotente) un handler JSON rotativo con filtro de redacción."""
    logs_dir.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    teardown_logging()
    handler = RotatingFileHandler(
        logs_dir / "perchas.log",
        maxBytes=max_bytes,
        backupCount=backup_count,
        encoding="utf-8",
    )
    handler.set_name(_HANDLER_NAME)
    handler.addFilter(RedactingFilter())
    handler.setFormatter(JsonFormatter())
    root.addHandler(handler)
    root.setLevel(level)
    for noisy in NOISY_LOGGERS:
        logging.getLogger(noisy).setLevel(logging.WARNING)
    return handler


def teardown_logging() -> None:
    """Quita y cierra el handler instalado por ``setup_logging``."""
    root = logging.getLogger()
    for existing in list(root.handlers):
        if existing.get_name() == _HANDLER_NAME:
            root.removeHandler(existing)
            existing.close()
