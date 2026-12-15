"""Secretos por cliente (Etapa 2)."""

from __future__ import annotations

from typing import Final

from app.ai.claude_provider import API_KEY_SECRET
from app.core.audit_key import AUDIT_KEY_NAME
from app.core.secrets import SERVICE_NAME, KeyringSecretStore, SecretStore
from app.integrations.composio.constants import SECRET_API_KEY as COMPOSIO_API_KEY
from app.integrations.google.constants import (
    SECRET_CLIENT_ID,
    SECRET_CLIENT_SECRET,
    SECRET_REFRESH_TOKEN,
)

#: Secretos que un cliente hereda de la plataforma si no tiene los suyos: la app OAuth de
#: Google (es del dueño de la plataforma; cada cliente conecta SU cuenta con ella) y la clave
#: de Claude (la paga la plataforma). Nunca se heredan Composio, los tokens de Google de la
#: cuenta conectada ni ``k_audit``: publicarían en las redes de otro o mezclarían auditorías.
INHERITABLE: Final[frozenset[str]] = frozenset(
    {SECRET_CLIENT_ID, SECRET_CLIENT_SECRET, API_KEY_SECRET}
)

#: Todos los secretos que puede tener un cliente en SU almacén. Al borrar un cliente se borran
#: uno a uno (el Administrador de credenciales no permite listar por servicio). Si se agrega un
#: secreto nuevo a la app, debe agregarse aquí (lo comprueba ``tests/auth/test_borrar_cliente``).
CLIENT_SECRET_NAMES: Final[frozenset[str]] = frozenset(
    {
        SECRET_CLIENT_ID,
        SECRET_CLIENT_SECRET,
        SECRET_REFRESH_TOKEN,
        API_KEY_SECRET,
        COMPOSIO_API_KEY,
        AUDIT_KEY_NAME,
    }
)


def client_service_name(client_id: int) -> str:
    """Nombre del servicio en el Administrador de credenciales para un cliente."""
    if client_id < 1:
        raise ValueError("Identificador de cliente no válido.")
    return f"{SERVICE_NAME}.cliente-{client_id}"


class FallbackSecretStore:
    """Almacén de un cliente: lee y escribe en el suyo; ``INHERITABLE`` cae a la plataforma.

    Escribir nunca toca la plataforma: si el administrador guarda una credencial viendo a un
    cliente, queda solo para ese cliente.
    """

    def __init__(
        self,
        own: SecretStore,
        platform: SecretStore,
        inheritable: frozenset[str] = INHERITABLE,
    ) -> None:
        self._own = own
        self._platform = platform
        self._inheritable = inheritable

    def get(self, name: str) -> str | None:
        value = self._own.get(name)
        if value is None and name in self._inheritable:
            return self._platform.get(name)
        return value

    def set(self, name: str, value: str) -> None:
        self._own.set(name, value)

    def delete(self, name: str) -> None:
        self._own.delete(name)

    def exists(self, name: str) -> bool:
        if self._own.exists(name):
            return True
        return name in self._inheritable and self._platform.exists(name)

    def __repr__(self) -> str:
        return "FallbackSecretStore(<secretos ocultos>)"


def keyring_store_for_client(client_id: int, platform: SecretStore) -> FallbackSecretStore:
    """Almacén de producción de un cliente (Administrador de credenciales de Windows)."""
    return FallbackSecretStore(KeyringSecretStore(service=client_service_name(client_id)), platform)
