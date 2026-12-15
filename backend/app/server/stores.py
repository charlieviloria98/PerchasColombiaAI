"""Almacén de secretos para las herramientas de consola según el modo (local o servidor)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.core.secrets import KeyringSecretStore
from app.models.accounts import CLIENTE_PERCHAS_ID
from app.tenancy.secrets import client_service_name

if TYPE_CHECKING:
    from app.core.config import Settings
    from app.core.secrets import SecretStore


def default_secret_store(settings: Settings, client_id: int = CLIENTE_PERCHAS_ID) -> SecretStore:
    """Secretos de ese cliente: Administrador de credenciales (equipo) o archivo cifrado.

    ``settings`` son los de la PLATAFORMA (su ``data_dir`` es la carpeta raíz de datos).
    """
    if not settings.is_server:
        if client_id == CLIENTE_PERCHAS_ID:
            return KeyringSecretStore()
        return KeyringSecretStore(service=client_service_name(client_id))
    # Solo en modo servidor: así las herramientas locales no cargan uvicorn ni el arranque.
    from app.server.run import client_secret_store, platform_secret_store
    from app.server.secrets import load_master_key

    master = load_master_key()
    platform = platform_secret_store(settings, master)
    if client_id == CLIENTE_PERCHAS_ID:
        return platform
    return client_secret_store(settings, master, client_id, platform)
