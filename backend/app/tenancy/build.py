"""Arma el anfitrión multicliente a partir de la app de la plataforma (Etapa 2)."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import FastAPI

from app.core.clock import Clock
from app.core.config import Settings
from app.core.secrets import SecretStore
from app.tenancy.context import TenantContext, client_data_dir
from app.tenancy.host import TenantHost
from app.tenancy.purge import purge_client_storage
from app.wiring.install import WiringOptions

TenantStoreFactory = Callable[[int], SecretStore]


def build_tenant_host(
    platform: FastAPI,
    *,
    settings: Settings,
    secret_store_for: TenantStoreFactory,
    clock: Clock | None = None,
    start_automation: bool = True,
    integrations: WiringOptions | None = None,
) -> TenantHost:
    """Envuelve ``platform`` en un ``TenantHost`` que crea la instancia de cada cliente.

    Cada cliente usa ``<datos>/clientes/<id>`` y el almacén de secretos que devuelva
    ``secret_store_for(id)``; comparte con la plataforma las sesiones, la clave CSRF, el código
    de confirmación y las cuentas.
    """
    from app.main import create_app  # evita el import circular (main importa tenancy)

    state = platform.state

    def factory(client_id: int) -> FastAPI:
        tenant_settings = settings.model_copy(
            update={"data_dir": client_data_dir(settings.data_dir, client_id)}
        )
        context = TenantContext(
            client_id=client_id,
            sessions=state.sessions,
            csrf_key=state.csrf_token,
            accounts=state.accounts,
            confirmation=getattr(state, "confirmation", None),
        )
        return create_app(
            tenant_settings,
            clock=clock,
            secret_store=secret_store_for(client_id),
            start_automation=start_automation,
            integrations=integrations,
            tenant=context,
        )

    def purger(client_id: int) -> None:
        purge_client_storage(settings.data_dir, client_id, secret_store_for(client_id))

    return TenantHost(
        platform,
        factory,
        sessions=state.sessions,
        client_ids=state.accounts.active_client_ids,
        purger=purger,
    )
