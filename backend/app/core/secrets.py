"""Bóveda de secretos: Administrador de credenciales de Windows vía keyring.

La BD guarda únicamente el nombre de la referencia, nunca el valor.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final, Protocol

import keyring
from keyring.errors import KeyringError, PasswordDeleteError

from app.core.errors import SecretStoreError
from app.core.keyring_guard import ensure_secure_keyring_backend
from app.core.logging import register_secret

SERVICE_NAME: Final[str] = "PerchasColombiaAI"


class SecretStore(Protocol):
    """Puerto de almacenamiento de secretos."""

    def get(self, name: str) -> str | None: ...

    def set(self, name: str, value: str) -> None: ...

    def delete(self, name: str) -> None: ...

    def exists(self, name: str) -> bool: ...


def _check_name(name: str) -> None:
    if not name or not name.strip():
        raise ValueError("El nombre del secreto no puede estar vacío")


class KeyringSecretStore:
    """Implementación sobre keyring (servicio ``PerchasColombiaAI``)."""

    def __init__(
        self,
        service: str = SERVICE_NAME,
        *,
        backend_check: Callable[[], None] = ensure_secure_keyring_backend,
    ) -> None:
        # F1-07: solo funciona con WinVaultKeyring (si no, SystemExit con mensaje en español).
        backend_check()
        self._service = service

    def get(self, name: str) -> str | None:
        _check_name(name)
        try:
            value = keyring.get_password(self._service, name)
        except KeyringError as exc:
            raise SecretStoreError() from exc
        if value is not None:
            register_secret(value)  # el logger redacta su valor literal (T-11)
        return value

    def set(self, name: str, value: str) -> None:
        _check_name(name)
        register_secret(value)
        try:
            keyring.set_password(self._service, name, value)
        except KeyringError as exc:
            raise SecretStoreError() from exc

    def delete(self, name: str) -> None:
        """Elimina el secreto; si no existe no hace nada."""
        _check_name(name)
        try:
            keyring.delete_password(self._service, name)
        except PasswordDeleteError:
            return
        except KeyringError as exc:
            raise SecretStoreError() from exc

    def exists(self, name: str) -> bool:
        return self.get(name) is not None


class InMemorySecretStore:
    """Implementación en memoria para pruebas. Nunca persiste nada."""

    def __init__(self) -> None:
        self._data: dict[str, str] = {}

    def get(self, name: str) -> str | None:
        _check_name(name)
        return self._data.get(name)

    def set(self, name: str, value: str) -> None:
        _check_name(name)
        register_secret(value)
        self._data[name] = value

    def delete(self, name: str) -> None:
        _check_name(name)
        self._data.pop(name, None)

    def exists(self, name: str) -> bool:
        _check_name(name)
        return name in self._data

    def __repr__(self) -> str:
        return f"InMemorySecretStore(n={len(self._data)})"
