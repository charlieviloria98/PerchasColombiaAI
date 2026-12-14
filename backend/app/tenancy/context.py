"""Contexto de una instancia de cliente (Etapa 2)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from app.auth.accounts import AccountsService
    from app.confirmation.service import ConfirmationService
    from app.core.session import SessionStore

#: Carpeta (dentro de la carpeta de datos de la plataforma) con los datos de cada cliente.
CLIENTS_DIRNAME: Final[str] = "clientes"


def client_data_dir(platform_data_dir: Path, client_id: int) -> Path:
    """``<datos>/clientes/<id>``: base, respaldos, medios y registros de ese cliente."""
    if client_id < 1:
        raise ValueError("Identificador de cliente no válido.")
    return platform_data_dir / CLIENTS_DIRNAME / str(client_id)


@dataclass(frozen=True)
class TenantContext:
    """Lo que la instancia de un cliente comparte con la plataforma.

    Las sesiones (y su clave CSRF) son de la plataforma: una sola cookie sirve para todas las
    instancias y el cliente que se ve sale de la sesión. El código de confirmación también es
    uno solo (se pide en ``/api/confirmation`` de la plataforma). Las cuentas (usuarios y
    clientes) viven en la base de la plataforma.
    """

    client_id: int
    sessions: SessionStore
    csrf_key: str
    accounts: AccountsService
    confirmation: ConfirmationService | None = None
