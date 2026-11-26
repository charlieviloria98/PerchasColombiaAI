"""Clave ``k_audit`` de la cadena de auditoría HMAC (F1-11): vive solo en el keyring."""

from __future__ import annotations

import secrets
from typing import Final

from app.core.secrets import SecretStore

AUDIT_KEY_NAME: Final[str] = "k_audit"


def get_or_create_audit_key(store: SecretStore) -> bytes:
    """Devuelve ``k_audit`` (256 bits); la crea en el keyring la primera vez."""
    value = store.get(AUDIT_KEY_NAME)
    if value is None:
        value = secrets.token_hex(32)
        store.set(AUDIT_KEY_NAME, value)
    return bytes.fromhex(value)
