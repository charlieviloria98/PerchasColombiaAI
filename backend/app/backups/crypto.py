"""Cifrado de respaldos: AES-256-GCM con clave derivada por scrypt de la frase de paso (C-08).

Formato del archivo (todo lo que precede al texto cifrado va autenticado como datos asociados,
así que cambiar un solo byte de la cabecera invalida la etiqueta)::

    MAGIC (8) | largo de cabecera (2, big endian) | cabecera JSON | nonce (12) | cifrado + tag

La frase de paso NO se guarda en ninguna parte. Si se pierde, el respaldo no se puede recuperar.
Los parámetros de scrypt vienen en la cabecera, pero al leer se acotan (no se confía en ellos
para agotar la memoria con un archivo hostil).
"""

from __future__ import annotations

import base64
import json
import os
import unicodedata
from typing import Final

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from app.core.errors import ValidationAppError

MAGIC: Final[bytes] = b"PCBKUP01"
SCRYPT_N: Final[int] = 2**15  # 32 MiB con r=8
SCRYPT_R: Final[int] = 8
SCRYPT_P: Final[int] = 1
MAX_SCRYPT_N: Final[int] = 2**16
SALT_BYTES: Final[int] = 16
NONCE_BYTES: Final[int] = 12
KEY_BYTES: Final[int] = 32
MAX_HEADER_BYTES: Final[int] = 1024
MIN_PASSPHRASE: Final[int] = 12
MAX_PASSPHRASE: Final[int] = 256
MAX_FILE_BYTES: Final[int] = 1024 * 1024 * 1024  # 1 GiB


class BackupCryptoError(Exception):
    """Frase incorrecta, archivo alterado o formato desconocido (sin distinguirlos a propósito)."""


WRONG_OR_TAMPERED: Final[str] = (
    "No se pudo abrir el respaldo: la frase de paso es incorrecta o el archivo fue alterado."
)


def normalize_passphrase(passphrase: str) -> bytes:
    """Valida y normaliza (NFKC) la frase de paso. Lanza ``ValidationAppError`` si es débil."""
    if not isinstance(passphrase, str):
        raise ValidationAppError("La frase de paso debe ser un texto.")
    value = unicodedata.normalize("NFKC", passphrase)
    if len(value) < MIN_PASSPHRASE:
        raise ValidationAppError(
            f"La frase de paso debe tener al menos {MIN_PASSPHRASE} caracteres."
        )
    if len(value) > MAX_PASSPHRASE:
        raise ValidationAppError(f"La frase de paso no puede superar {MAX_PASSPHRASE} caracteres.")
    if len(set(value)) < 4:
        raise ValidationAppError("La frase de paso es demasiado repetitiva; use otra.")
    return value.encode("utf-8")


def _derive(passphrase: bytes, salt: bytes, n: int, r: int, p: int) -> bytes:
    return Scrypt(salt=salt, length=KEY_BYTES, n=n, r=r, p=p).derive(passphrase)


def encrypt(payload: bytes, passphrase: str) -> bytes:
    """Cifra ``payload``. Sal y nonce nuevos en cada respaldo (``os.urandom``)."""
    secret = normalize_passphrase(passphrase)
    salt = os.urandom(SALT_BYTES)
    nonce = os.urandom(NONCE_BYTES)
    header = json.dumps(
        {
            "v": 1,
            "kdf": "scrypt",
            "n": SCRYPT_N,
            "r": SCRYPT_R,
            "p": SCRYPT_P,
            "salt": base64.b64encode(salt).decode("ascii"),
            "cipher": "AES-256-GCM",
        },
        separators=(",", ":"),
        sort_keys=True,
    ).encode("ascii")
    prefix = MAGIC + len(header).to_bytes(2, "big") + header
    key = _derive(secret, salt, SCRYPT_N, SCRYPT_R, SCRYPT_P)
    return prefix + nonce + AESGCM(key).encrypt(nonce, payload, prefix)


def decrypt(blob: bytes, passphrase: str) -> bytes:
    """Descifra y autentica. Cualquier fallo lanza ``BackupCryptoError`` con el mismo mensaje."""
    try:
        secret = normalize_passphrase(passphrase)
    except ValidationAppError as exc:
        raise BackupCryptoError(WRONG_OR_TAMPERED) from exc
    try:
        if len(blob) > MAX_FILE_BYTES or not blob.startswith(MAGIC):
            raise BackupCryptoError(WRONG_OR_TAMPERED)
        offset = len(MAGIC)
        header_len = int.from_bytes(blob[offset : offset + 2], "big")
        if not 0 < header_len <= MAX_HEADER_BYTES:
            raise BackupCryptoError(WRONG_OR_TAMPERED)
        header_end = offset + 2 + header_len
        header = json.loads(blob[offset + 2 : header_end].decode("ascii"))
        n, r, p = int(header["n"]), int(header["r"]), int(header["p"])
        if (
            header.get("v") != 1
            or header.get("kdf") != "scrypt"
            or header.get("cipher") != "AES-256-GCM"
            or n < 2**14
            or n > MAX_SCRYPT_N
            or n & (n - 1)
            or r != SCRYPT_R
            or p != SCRYPT_P
        ):
            raise BackupCryptoError(WRONG_OR_TAMPERED)
        salt = base64.b64decode(header["salt"], validate=True)
        if len(salt) != SALT_BYTES:
            raise BackupCryptoError(WRONG_OR_TAMPERED)
        nonce = blob[header_end : header_end + NONCE_BYTES]
        ciphertext = blob[header_end + NONCE_BYTES :]
        if len(nonce) != NONCE_BYTES or len(ciphertext) < 16:
            raise BackupCryptoError(WRONG_OR_TAMPERED)
        key = _derive(secret, salt, n, r, p)
        return AESGCM(key).decrypt(nonce, ciphertext, blob[:header_end])
    except BackupCryptoError:
        raise
    except (InvalidTag, ValueError, KeyError, TypeError, UnicodeDecodeError) as exc:
        raise BackupCryptoError(WRONG_OR_TAMPERED) from exc
