"""PKCE S256 y generación de ``state`` (RFC 7636, T-19)."""

from __future__ import annotations

import base64
import hashlib
import secrets


def new_code_verifier() -> str:
    """Verificador de 43 caracteres (32 bytes aleatorios, base64url sin relleno)."""
    return secrets.token_urlsafe(32)


def code_challenge_s256(verifier: str) -> str:
    """``BASE64URL(SHA256(verifier))`` sin relleno."""
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def new_state() -> str:
    """``state`` de 256 bits."""
    return secrets.token_urlsafe(32)
