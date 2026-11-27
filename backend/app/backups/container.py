"""Contenedor del respaldo: manifiesto con SHA-256 + entradas de NOMBRE FIJO.

No es un ZIP y no usa rutas: solo existen dos entradas permitidas (``database.sqlite`` y
``settings.json``). Al restaurar, cada entrada se escribe en un archivo que decide la app, nunca
con un nombre que venga del respaldo, así que el zip-slip y el path traversal no tienen por
dónde entrar (F9-02, T-55).
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Final

PAYLOAD_MAGIC: Final[bytes] = b"PCBKPAY1"
DB_ENTRY: Final[str] = "database.sqlite"
SETTINGS_ENTRY: Final[str] = "settings.json"
ALLOWED_ENTRIES: Final[tuple[str, ...]] = (DB_ENTRY, SETTINGS_ENTRY)
MAX_MANIFEST_BYTES: Final[int] = 64 * 1024


class BackupFormatError(Exception):
    """El contenido descifrado no cumple el formato o su manifiesto no coincide."""


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def pack(entries: dict[str, bytes], meta: dict[str, Any]) -> bytes:
    if set(entries) - set(ALLOWED_ENTRIES) or DB_ENTRY not in entries:
        raise BackupFormatError("Entradas del respaldo no permitidas.")
    ordered = [name for name in ALLOWED_ENTRIES if name in entries]
    manifest = {
        **meta,
        "formato": 1,
        "entradas": [
            {"nombre": n, "tamano": len(entries[n]), "sha256": sha256_hex(entries[n])}
            for n in ordered
        ],
    }
    raw = json.dumps(manifest, separators=(",", ":"), sort_keys=True).encode("utf-8")
    body = b"".join(entries[n] for n in ordered)
    return PAYLOAD_MAGIC + len(raw).to_bytes(4, "big") + raw + body


def unpack(data: bytes) -> tuple[dict[str, Any], dict[str, bytes]]:
    """Valida el manifiesto y el SHA-256 de cada entrada. Devuelve ``(manifiesto, entradas)``."""
    if not data.startswith(PAYLOAD_MAGIC):
        raise BackupFormatError("El contenido del respaldo no tiene el formato esperado.")
    offset = len(PAYLOAD_MAGIC)
    manifest_len = int.from_bytes(data[offset : offset + 4], "big")
    if not 0 < manifest_len <= MAX_MANIFEST_BYTES:
        raise BackupFormatError("El manifiesto del respaldo no es válido.")
    start = offset + 4
    try:
        manifest = json.loads(data[start : start + manifest_len].decode("utf-8"))
        listed = manifest["entradas"]
        if manifest.get("formato") != 1 or not isinstance(listed, list):
            raise BackupFormatError("Versión de formato de respaldo no soportada.")
    except (ValueError, KeyError, TypeError) as exc:
        raise BackupFormatError("El manifiesto del respaldo no es válido.") from exc
    cursor = start + manifest_len
    entries: dict[str, bytes] = {}
    for item in listed:
        try:
            name, size, digest = item["nombre"], item["tamano"], item["sha256"]
        except (KeyError, TypeError) as exc:
            raise BackupFormatError("El manifiesto del respaldo no es válido.") from exc
        if (
            name not in ALLOWED_ENTRIES
            or name in entries
            or not isinstance(size, int)
            or isinstance(size, bool)
            or size < 0
            or not isinstance(digest, str)
        ):
            raise BackupFormatError("El manifiesto contiene una entrada no permitida.")
        chunk = data[cursor : cursor + size]
        if len(chunk) != size:
            raise BackupFormatError("El respaldo está incompleto.")
        if sha256_hex(chunk) != digest:
            raise BackupFormatError(f"La huella SHA-256 de «{name}» no coincide: archivo alterado.")
        entries[name] = chunk
        cursor += size
    if cursor != len(data):
        raise BackupFormatError("El respaldo contiene datos sobrantes.")
    if DB_ENTRY not in entries:
        raise BackupFormatError("El respaldo no contiene la base de datos.")
    return manifest, entries
