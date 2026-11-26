"""Guardia del backend de keyring (F1-07, T-13): solo el Administrador de credenciales de Windows.

Si ``keyring`` cayera en un backend inseguro (``keyrings.alt`` en texto plano, ``fail.Keyring``,
``PYTHON_KEYRING_BACKEND`` apuntando a otro sitio...), la app NO arranca (fallo seguro).
"""

from __future__ import annotations

import sys
from typing import Any, Final

import keyring

WIN_VAULT_MODULE: Final[str] = "keyring.backends.Windows"
WIN_VAULT_CLASS: Final[str] = "WinVaultKeyring"


def is_win_vault(backend: Any) -> bool:
    cls = type(backend)
    return cls.__module__ == WIN_VAULT_MODULE and cls.__name__ == WIN_VAULT_CLASS


def ensure_secure_keyring_backend(
    backend: Any | None = None,
    *,
    platform: str | None = None,
    allowed_test_backends: tuple[type, ...] = (),
) -> None:
    """Termina el proceso (``SystemExit`` con mensaje en español) si el backend no es seguro.

    ``allowed_test_backends`` permite un backend de prueba EXPLÍCITO; en producción siempre
    está vacío.
    """
    active = backend if backend is not None else keyring.get_keyring()
    if allowed_test_backends and isinstance(active, allowed_test_backends):
        return
    current_platform = platform or sys.platform
    if current_platform != "win32" or not is_win_vault(active):
        name = f"{type(active).__module__}.{type(active).__qualname__}"
        raise SystemExit(
            "Perchas no puede arrancar: el almacén de secretos activo "
            f"({name}) no es el Administrador de credenciales de Windows. "
            "Por seguridad los secretos solo se guardan allí. Revisa que pywin32-ctypes esté "
            "instalado y que no exista la variable PYTHON_KEYRING_BACKEND."
        )
