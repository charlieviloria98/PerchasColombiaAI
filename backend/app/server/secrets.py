"""Secretos en el servidor: archivo cifrado con una clave maestra (ADR-028).

En Linux no existe el Administrador de credenciales de Windows. La clave maestra la guarda la
plataforma de hosting como variable secreta (``PERCHAS_CLAVE_MAESTRA``, 32 bytes en base64
urlsafe; se genera con ``python -m app.tools.clave_maestra``). El archivo ``secretos.bin`` de
cada carpeta de datos va cifrado y autenticado con Fernet (AES-128-CBC + HMAC-SHA256): quien
copie el disco sin la clave no lee nada y cualquier alteración se detecta.

Cada cliente usa una subclave distinta derivada con HKDF de la maestra, de modo que el archivo
de un cliente no se puede descifrar con la subclave de otro.
"""

from __future__ import annotations

import base64
import binascii
import json
import os
import threading
from collections.abc import MutableMapping
from pathlib import Path
from typing import Final

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.core.config import MASTER_KEY_ENV
from app.core.errors import SecretStoreError
from app.core.logging import register_secret

SECRETS_FILENAME: Final[str] = "secretos.bin"
#: Alternativa recomendada: ruta de un secreto montado como archivo (p. ej. /run/secrets/...).
MASTER_KEY_FILE_ENV: Final[str] = MASTER_KEY_ENV + "_FILE"
_MASTER_KEY_BYTES: Final[int] = 32
_HKDF_SALT: Final[bytes] = b"PerchasColombiaAI/secretos/v1"


def generate_master_key() -> str:
    """Clave maestra nueva (32 bytes aleatorios, base64 urlsafe)."""
    return base64.urlsafe_b64encode(os.urandom(_MASTER_KEY_BYTES)).decode("ascii")


def parse_master_key(value: str) -> bytes:
    """Valida y decodifica la clave maestra. ``SystemExit`` con mensaje claro si no sirve."""
    try:
        raw = base64.urlsafe_b64decode(value.strip().encode("ascii"))
    except (binascii.Error, ValueError, UnicodeEncodeError):
        raw = b""
    if len(raw) != _MASTER_KEY_BYTES:
        raise SystemExit(
            f"Perchas no puede arrancar: {MASTER_KEY_ENV} no es una clave válida (deben ser "
            "32 bytes en base64). Genere una con: python -m app.tools.clave_maestra"
        )
    return raw


def load_master_key(environ: MutableMapping[str, str] | None = None) -> bytes:
    """Lee la clave maestra del entorno y la retira de él (no la heredan FFmpeg ni otros)."""
    env: MutableMapping[str, str] = os.environ if environ is None else environ
    value = env.pop(MASTER_KEY_ENV, "")
    key_file = env.pop(MASTER_KEY_FILE_ENV, "").strip()
    if not value.strip() and key_file:
        # Preferible: secreto montado como archivo (no queda en /proc/<pid>/environ).
        try:
            value = Path(key_file).read_text(encoding="ascii").strip()
        except (OSError, UnicodeDecodeError) as exc:
            raise SystemExit(
                f"Perchas no puede leer la clave maestra del archivo {MASTER_KEY_FILE_ENV}."
            ) from exc
    if value.strip():
        register_secret(value.strip())  # el logger redacta su valor literal
    if not value.strip():
        raise SystemExit(
            f"Perchas (modo servidor) no puede arrancar: falta la variable secreta "
            f"{MASTER_KEY_ENV}. Genere una con: python -m app.tools.clave_maestra y guárdela "
            "como secreto en la plataforma de hosting."
        )
    return parse_master_key(value)


def derive_key(master: bytes, purpose: str) -> bytes:
    """Subclave Fernet para un propósito (``plataforma``, ``cliente-2``…)."""
    raw = HKDF(
        algorithm=hashes.SHA256(), length=32, salt=_HKDF_SALT, info=purpose.encode("utf-8")
    ).derive(master)
    return base64.urlsafe_b64encode(raw)


def _check_name(name: str) -> None:
    if not name or not name.strip():
        raise ValueError("El nombre del secreto no puede estar vacío")


class EncryptedFileSecretStore:
    """``SecretStore`` sobre un archivo cifrado. Seguro entre hilos; escritura atómica."""

    def __init__(self, path: Path, key: bytes) -> None:
        self._path = path
        self._fernet = Fernet(key)
        self._lock = threading.Lock()

    # -------------------------------------------------------------- archivo
    def _load(self) -> dict[str, str]:
        if not self._path.exists():
            return {}
        try:
            plain = self._fernet.decrypt(self._path.read_bytes())
            data = json.loads(plain.decode("utf-8"))
        except (InvalidToken, ValueError, OSError) as exc:
            # Clave maestra distinta o archivo alterado: nunca se adivina ni se sobrescribe.
            raise SecretStoreError() from exc
        if not isinstance(data, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in data.items()
        ):
            raise SecretStoreError()
        for value in data.values():
            register_secret(value)
        return data

    def _save(self, data: dict[str, str]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        token = self._fernet.encrypt(json.dumps(data, sort_keys=True).encode("utf-8"))
        tmp = self._path.with_name(self._path.name + ".tmp")
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as fh:
                fh.write(token)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, self._path)
        except OSError as exc:
            raise SecretStoreError() from exc

    # -------------------------------------------------------------- SecretStore
    def get(self, name: str) -> str | None:
        _check_name(name)
        with self._lock:
            return self._load().get(name)

    def set(self, name: str, value: str) -> None:
        _check_name(name)
        register_secret(value)
        with self._lock:
            data = self._load()
            data[name] = value
            self._save(data)

    def delete(self, name: str) -> None:
        _check_name(name)
        with self._lock:
            data = self._load()
            if data.pop(name, None) is not None:
                self._save(data)

    def exists(self, name: str) -> bool:
        return self.get(name) is not None

    def __repr__(self) -> str:
        return f"EncryptedFileSecretStore({self._path.name})"
