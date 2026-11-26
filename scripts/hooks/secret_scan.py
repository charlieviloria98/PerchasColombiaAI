"""Escáner de secretos en Python puro (sin binarios externos) para el hook pre-commit.

Detecta, sobre los archivos en stage (contenido del índice, no del disco):
1. Los mismos formatos de token que el redactor del logger (``app.core.logging``).
2. Formatos extra: claves privadas PEM, AWS (AKIA...), ``act.``/``rft.`` de TikTok.
3. Asignaciones a nombres sensibles (token, secret, password, api_key...) con valores de
   alta entropía, y cadenas largas de muy alta entropía en cualquier sitio.
4. Archivos que nunca deben versionarse (.env, .pem, .key, bases de datos, etc.).

Los hallazgos conocidos y revisados (por ejemplo, valores FALSOS de pruebas) se aceptan con
una línea base (``secret_scan_baseline.json``) que guarda solo huellas SHA-256, nunca valores.

Uso:
    python secret_scan.py --staged                 # hook pre-commit
    python secret_scan.py archivo1 archivo2        # archivos concretos
    python secret_scan.py --all                    # todos los archivos versionados
    python secret_scan.py --all --write-baseline   # aceptar los hallazgos actuales

Código de salida: 0 sin hallazgos, 1 con hallazgos. Los mensajes NO imprimen el secreto
completo (solo un fragmento enmascarado).
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import math
import re
import subprocess  # noqa: S404
import sys
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
BASELINE_PATH = Path(__file__).resolve().with_name("secret_scan_baseline.json")
MAX_FILE_BYTES = 1_000_000

# Mismos patrones que el redactor del logger (se importan para no duplicarlos).
sys.path.insert(0, str(REPO_ROOT / "backend"))
from app.core.logging import TOKEN_FORMAT_PATTERNS  # noqa: E402

EXTRA_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("clave privada PEM", re.compile(r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----")),
    ("clave de acceso AWS", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("token de TikTok", re.compile(r"\b(?:act|rft)\.[A-Za-z0-9_\-.]{20,}")),
    ("credenciales en una URL", re.compile(r"://[^/\s:@]+:[^/\s@]{8,}@[\w.\-]+")),
    ("token de GitHub", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b")),
    (
        "secreto en URL",
        re.compile(r"(?i)[?&](?:access_token|refresh_token|client_secret|appsecret_proof)=[^&\s]{8,}"),
    ),
)

FORBIDDEN_FILE_GLOBS: tuple[str, ...] = (
    ".env",
    ".env.*",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "*.db",
    "*.db-wal",
    "*.db-shm",
    "*.sqlite",
    "*.sqlite3",
    "client_secret*.json",
    "credentials*.json",
)
ALLOWED_FILE_GLOBS: tuple[str, ...] = (".env.example",)
# Archivos cuyo contenido son hashes por diseño: se omiten. Los ``requirements*.txt`` SÍ se
# escanean (solo se saltan las líneas ``--hash=``) para detectar ``--index-url`` con credenciales.
SKIP_CONTENT_GLOBS: tuple[str, ...] = (
    "*.lock",
    "package-lock.json",
    "secret_scan_baseline.json",
)

_SENSITIVE_ASSIGN = re.compile(
    r"""(?ix)
    (?P<name>[\w\-.]*(?:token|secret|passw(?:or)?d|passphrase|api[_-]?key|private[_-]?key
        |credential|authorization)[\w\-.]*)
    \s*(?:[:=]|=>)\s*
    (?P<quote>["'])(?P<value>[^"'\n]{12,})(?P=quote)
    """
)
_LONG_TOKEN = re.compile(r"[A-Za-z0-9+/_\-]{32,}={0,2}")
_IDENTIFIER_LIKE = re.compile(r"[a-z0-9_]+|[A-Z0-9_]+")
_HEX_ONLY = re.compile(r"^[0-9a-fA-F]+$")
_PLACEHOLDER = re.compile(
    r"(?-i:FAKE-)|(?i:example|ejemplo|changeme|dummy|placeholder|your[_-]|xxx|\*\*\*|<.+>|\$\{|%\w+%|redacted)"
)
_HASH_LINE = re.compile(r"^\s*--hash=sha256:[0-9a-fA-F]{64}\s*\?\s*$")
ENTROPY_ASSIGN = 3.5
ENTROPY_FREE = 4.5


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    kind: str
    fingerprint: str
    preview: str


def shannon_entropy(text: str) -> float:
    """Entropía de Shannon (bits por carácter)."""
    if not text:
        return 0.0
    counts = Counter(text)
    total = len(text)
    return -sum((n / total) * math.log2(n / total) for n in counts.values())


def fingerprint(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:32]


def mask(value: str) -> str:
    """Fragmento enmascarado para el informe (nunca el secreto completo)."""
    return value[:4] + "…" + f"({len(value)} caracteres)"


def _matches(name: str, globs: Iterable[str]) -> bool:
    return any(fnmatch.fnmatch(name, g) for g in globs)


def forbidden_file(path: str) -> bool:
    name = Path(path).name
    return _matches(name, FORBIDDEN_FILE_GLOBS) and not _matches(name, ALLOWED_FILE_GLOBS)


def _is_hash_like(value: str) -> bool:
    return bool(_HEX_ONLY.match(value)) and len(value) in (32, 40, 56, 64, 96, 128)


def scan_text(path: str, text: str) -> list[Finding]:
    """Busca secretos en ``text``. ``path`` solo se usa para el informe."""
    findings: list[Finding] = []
    seen: set[tuple[int, str]] = set()

    def add(line_no: int, kind: str, value: str) -> None:
        key = (line_no, fingerprint(value))
        if key not in seen:
            seen.add(key)
            findings.append(Finding(path, line_no, kind, key[1], mask(value)))

    for line_no, line in enumerate(text.splitlines(), start=1):
        if _HASH_LINE.match(line):
            continue  # línea "--hash=sha256:..." de un bloqueo de dependencias
        for pattern in TOKEN_FORMAT_PATTERNS:
            for match in pattern.finditer(line):
                if "FAKE-" not in match.group(0):  # convención T-17: prefijo FAKE- exacto
                    add(line_no, "formato de token conocido", match.group(0))
        for kind, pattern in EXTRA_PATTERNS:
            for match in pattern.finditer(line):
                add(line_no, kind, match.group(0))
        for match in _SENSITIVE_ASSIGN.finditer(line):
            value = match.group("value")
            if _PLACEHOLDER.search(value) or _is_hash_like(value) or " " in value:
                continue
            if shannon_entropy(value) >= ENTROPY_ASSIGN:
                add(line_no, f"valor sospechoso asignado a «{match.group('name')}»", value)
        if "--hash=" in line or "sha256:" in line.lower():
            continue
        for match in _LONG_TOKEN.finditer(line):
            value = match.group(0)
            if _is_hash_like(value) or _PLACEHOLDER.search(value):
                continue
            if _IDENTIFIER_LIKE.fullmatch(value):
                continue  # snake_case o CONSTANTE: es un identificador, no un secreto
            if "/" in value and value.count("/") > 2:
                continue  # rutas
            if shannon_entropy(value) >= ENTROPY_FREE:
                add(line_no, "cadena de alta entropía", value)
    return findings


def is_binary(data: bytes) -> bool:
    return b"\x00" in data[:8192]


def scan_blob(path: str, data: bytes) -> list[Finding]:
    """Escanea un archivo ya leído (bytes)."""
    if forbidden_file(path):
        name_fp = fingerprint(f"archivo:{path}")
        return [Finding(path, 0, "archivo que nunca debe versionarse", name_fp, Path(path).name)]
    if is_binary(data) or len(data) > MAX_FILE_BYTES:
        return []
    if _matches(Path(path).name, SKIP_CONTENT_GLOBS):
        return []
    return scan_text(path, data.decode("utf-8", errors="replace"))


def load_baseline(path: Path = BASELINE_PATH) -> set[str]:
    if not path.is_file():
        return set()
    data = json.loads(path.read_text(encoding="utf-8"))
    return {str(item) for item in data.get("fingerprints", [])}


def write_baseline(findings: Iterable[Finding], path: Path = BASELINE_PATH) -> None:
    prints = sorted({f.fingerprint for f in findings})
    payload = {
        "descripcion": (
            "Huellas SHA-256 (truncadas) de hallazgos revisados y aceptados: valores FALSOS de "
            "pruebas. Nunca contiene secretos. Cada cambio debe revisarse en el diff."
        ),
        "fingerprints": prints,
    }
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _git(*args: str, input_bytes: bytes | None = None) -> bytes:
    result = subprocess.run(  # noqa: S603 - git con argumentos fijos, sin shell
        ["git", *args],  # noqa: S607
        cwd=REPO_ROOT,
        capture_output=True,
        input=input_bytes,
        check=True,
        timeout=60,
    )
    return result.stdout


def staged_files() -> list[str]:
    out = _git("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z")
    return [p for p in out.decode("utf-8").split("\0") if p]


def tracked_files() -> list[str]:
    out = _git("ls-files", "-z")
    return [p for p in out.decode("utf-8").split("\0") if p]


def staged_blob(path: str) -> bytes:
    """Contenido del archivo en el índice (lo que realmente se va a commitear)."""
    return _git("show", f":{path}")


def scan_paths(
    paths: Sequence[str], *, staged: bool, baseline: set[str] | None = None
) -> list[Finding]:
    accepted = load_baseline() if baseline is None else baseline
    findings: list[Finding] = []
    for path in paths:
        data = staged_blob(path) if staged else (REPO_ROOT / path).read_bytes()
        findings.extend(f for f in scan_blob(path, data) if f.fingerprint not in accepted)
    return findings


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Escáner de secretos de Perchas Colombia AI")
    parser.add_argument("files", nargs="*", help="archivos a revisar (relativos a la raíz)")
    parser.add_argument("--staged", action="store_true", help="archivos en stage (índice de git)")
    parser.add_argument("--all", action="store_true", help="todos los archivos versionados")
    parser.add_argument("--write-baseline", action="store_true", help="aceptar hallazgos actuales")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]

    if args.staged:
        paths, staged = staged_files(), True
    elif args.all:
        paths, staged = tracked_files(), False
    else:
        paths, staged = list(args.files), False

    if args.write_baseline:
        findings = scan_paths(paths, staged=staged, baseline=set())
        write_baseline(findings)
        print(f"Línea base escrita con {len({f.fingerprint for f in findings})} huellas.")
        return 0

    findings = scan_paths(paths, staged=staged)
    if not findings:
        return 0
    print("ESCÁNER DE SECRETOS: se encontraron posibles secretos. Commit bloqueado.\n")
    for f in findings:
        where = f"{f.path}:{f.line}" if f.line else f.path
        print(f"  {where}  {f.kind}  [{f.preview}]")
    print(
        "\nQuita el secreto (los secretos solo van en el Administrador de credenciales). Si es un "
        "valor FALSO de pruebas, usa el prefijo FAKE- o acéptalo con --write-baseline y revisa "
        "el diff de la línea base."
    )
    return 1


if __name__ == "__main__":
    sys.exit(main())
