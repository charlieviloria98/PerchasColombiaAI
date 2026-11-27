"""``/api/composio/*``: clave, estado, cuentas y desconexión (Fase 8, ADR-022).

Registrar este router en ``create_app`` junto con ``install_composio`` (ver
``docs/integracion-composio.md``). Sesión, Origin y CSRF los exige el middleware global; la clave
de API solo se escribe en el ``SecretStore`` y nunca se devuelve ni se registra.
"""

from __future__ import annotations

import logging
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request

from app.confirmation.guard import require_code
from app.core.errors import AppError, ConflictError, ExternalServiceError, ValidationAppError
from app.core.session import SessionStore
from app.integrations.composio import constants as c
from app.integrations.composio.accounts import SUPPORTED_PLATFORMS, SelectedAccount
from app.integrations.composio.client import ComposioClient, ConnectedAccount
from app.integrations.composio.errors import (
    ComposioAccountError,
    ComposioBalanceError,
    ComposioError,
    ComposioNotConfiguredError,
)
from app.integrations.composio.runtime import ComposioRuntime, get_composio_runtime
from app.integrations.composio.tools import dict_items, find_str
from app.models.enums import Platform
from app.repositories.google_state_repository import GoogleStateRepository
from app.schemas.composio import (
    AccountChoiceIn,
    AccountsOut,
    AccountsPutIn,
    ConnectedAccountOut,
    CredentialsIn,
    CredentialsOut,
    DisconnectIn,
    DisconnectOut,
    NetworkStatusOut,
    Red,
    StatusOut,
    TargetOut,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/composio", tags=["composio"])
RuntimeDep = Annotated[ComposioRuntime, Depends(get_composio_runtime)]

TOOLKIT_OF = {Platform.FACEBOOK: "facebook", Platform.INSTAGRAM: "instagram"}
REVOCATION_NOTE = (
    "Se borró la clave de este equipo. La revocación real se hace en Composio: entre a su "
    "proyecto «Perchas», elimine la clave de API y, si quiere cortar el acceso a las redes, "
    "desconecte allí las cuentas de Instagram y Facebook."
)


class NoApiKeyError(ConflictError):
    code = "composio_sin_clave"
    message = "Primero guarde la clave de Composio en el panel."


class ComposioRejectedAccessError(AppError):
    status_code = 409
    code = "composio_acceso_rechazado"
    message = (
        "Composio rechazó la clave o la cuenta. Revise la clave y vuelva a conectar la cuenta."
    )


class ComposioBalanceApiError(AppError):
    status_code = 409
    code = "composio_saldo"
    message = "Se agotó el saldo o el plan de Composio."


class ComposioDownError(ExternalServiceError):
    code = "composio_no_responde"
    message = "Composio no respondió. Inténtelo de nuevo en unos minutos."


def _to_app_error(exc: ComposioError) -> AppError:
    """Traduce errores del cliente a respuestas de la API con mensajes fijos (sin secretos)."""
    if isinstance(exc, ComposioNotConfiguredError):
        return NoApiKeyError()
    if isinstance(exc, ComposioAccountError):
        return ComposioRejectedAccessError()
    if isinstance(exc, ComposioBalanceError):
        return ComposioBalanceApiError()
    return ComposioDownError()


def _session_ref(request: Request) -> str | None:
    session_id: str | None = getattr(request.state, "session_id", None)
    return SessionStore.public_id(session_id) if session_id else None


def _red(platform: Platform) -> Red:
    return "FACEBOOK" if platform is Platform.FACEBOOK else "INSTAGRAM"


def _platform_of(account: ConnectedAccount) -> Platform | None:
    for platform, toolkit in TOOLKIT_OF.items():
        if account.toolkit == toolkit:
            return platform
    return None


# ------------------------------------------------------------------------------ clave
@router.post("/credentials", response_model=CredentialsOut)
def save_credentials(body: CredentialsIn, request: Request, runtime: RuntimeDep) -> CredentialsOut:
    """Guarda la clave SOLO en el Administrador de credenciales. Nunca se devuelve."""
    require_code(request, "guardar_credenciales", body.codigo)  # F-10 / F7-04
    key = body.api_key.get_secret_value().strip()
    if len(key) < 8 or any(ch.isspace() for ch in key):
        raise ValidationAppError("La clave de Composio no tiene un formato válido.")
    runtime.secrets.set(c.SECRET_API_KEY, key)
    with runtime.session_factory() as session:
        GoogleStateRepository(session).ensure_secret_ref(
            c.SECRET_API_KEY, "Clave de API de Composio (proyecto Perchas)", runtime.clock.now()
        )
        session.commit()
    runtime.audit(
        actor="panel",
        action="composio.credentials_saved",
        entity_type="composio",
        entity_id="api_key",
        payload={"session": _session_ref(request)},
    )
    return CredentialsOut(configurada=True)


@router.post("/disconnect", response_model=DisconnectOut)
def disconnect(
    request: Request, runtime: RuntimeDep, body: DisconnectIn | None = None
) -> DisconnectOut:
    """Borra la clave y la elección de cuentas locales. La revocación real es en Composio."""
    require_code(request, "desconectar_cuenta", body.codigo if body else None)  # F7-04
    runtime.secrets.delete(c.SECRET_API_KEY)
    runtime.settings.clear_accounts()
    with runtime.session_factory() as session:
        GoogleStateRepository(session).drop_secret_ref(c.SECRET_API_KEY)
        session.commit()
    runtime.audit(
        actor="panel",
        action="composio.disconnected",
        entity_type="composio",
        entity_id="api_key",
        payload={"session": _session_ref(request)},
    )
    return DisconnectOut(desconectada=True, nota=REVOCATION_NOTE)


# ------------------------------------------------------------------------------ estado
@router.get("/status", response_model=StatusOut)
async def composio_status(runtime: RuntimeDep) -> StatusOut:
    version = runtime.settings.toolkit_version()
    selected = runtime.settings.all()
    if not runtime.configured:
        return StatusOut(
            configurada=False,
            alcanzable=None,
            version_herramientas=version,
            redes=[
                NetworkStatusOut(red=_red(p), elegida=False, estado="SIN_ELEGIR")
                for p in SUPPORTED_PLATFORMS
            ],
        )
    remote: list[ConnectedAccount] | None
    try:
        async with runtime.open_client() as client:
            remote = await client.list_connected_accounts()
    except ComposioError:
        remote = None
    networks: list[NetworkStatusOut] = []
    for platform in SUPPORTED_PLATFORMS:
        choice = selected.get(platform)
        if choice is None:
            state, account_id, target = "SIN_ELEGIR", None, None
        elif remote is None:
            state, account_id, target = (
                "SIN_VERIFICAR",
                choice.connected_account_id,
                choice.target_id,
            )
        else:
            found = next((a for a in remote if a.id == choice.connected_account_id), None)
            state = found.status if found is not None else "NO_ENCONTRADA"
            account_id, target = choice.connected_account_id, choice.target_id
        networks.append(
            NetworkStatusOut(
                red=_red(platform),
                elegida=choice is not None,
                cuenta_id=account_id,
                destino_id=target,
                estado=state,
                pausada_por_cuenta=choice.disconnected_reason if choice else None,
            )
        )
    return StatusOut(
        configurada=True,
        alcanzable=remote is not None,
        version_herramientas=version,
        redes=networks,
    )


# ------------------------------------------------------------------------------ cuentas
async def _targets(client: ComposioClient, platform: Platform, account_id: str) -> list[TargetOut]:
    """Páginas de Facebook o cuenta de Instagram de una cuenta de Composio (lectura)."""
    try:
        if platform is Platform.FACEBOOK:
            result = await client.execute(
                c.FB_LIST_PAGES, {"limit": 25}, connected_account_id=account_id
            )
            return _page_targets(result.data)
        result = await client.execute(
            c.IG_USER_INFO,  # NO CONFIRMADO: herramienta y forma de la respuesta
            {"ig_user_id": "me", "fields": "id,username"},
            connected_account_id=account_id,
        )
    except ComposioError:
        return []
    ident = find_str(result.data, ("id",))
    name = find_str(result.data, ("username", "name")) or "Instagram"
    return [TargetOut(id=ident, nombre=name)] if ident and ident.isdigit() else []


def _page_targets(data: dict[str, Any]) -> list[TargetOut]:
    return [
        TargetOut(id=str(item["id"]), nombre=str(item.get("name") or "Página"))
        for item in dict_items(data)
        if str(item.get("id", "")).isdigit()
    ]


@router.get("/accounts", response_model=AccountsOut)
async def list_accounts(runtime: RuntimeDep) -> AccountsOut:
    """Cuentas conectadas en Composio, para que el dueño elija cuál usar en cada red."""
    if not runtime.configured:
        raise NoApiKeyError()
    out: list[ConnectedAccountOut] = []
    try:
        async with runtime.open_client() as client:
            for account in await client.list_connected_accounts():
                platform = _platform_of(account)
                if platform is None:
                    continue
                targets = await _targets(client, platform, account.id) if account.active else []
                out.append(
                    ConnectedAccountOut(
                        id=account.id,
                        red=_red(platform),
                        estado=account.status or "DESCONOCIDO",
                        activa=account.active,
                        etiqueta=account.label,
                        destinos=targets,
                    )
                )
    except ComposioError as exc:
        raise _to_app_error(exc) from exc
    return AccountsOut(cuentas=out)


@router.put("/accounts", response_model=StatusOut)
async def choose_accounts(body: AccountsPutIn, request: Request, runtime: RuntimeDep) -> StatusOut:
    """Guarda la cuenta elegida por red (debe existir y estar ACTIVE en Composio)."""
    require_code(request, "cambiar_cuenta_publicacion", body.codigo)  # F-10 / F7-04
    if not runtime.configured:
        raise NoApiKeyError()
    choices: dict[Platform, AccountChoiceIn] = {}
    if body.facebook is not None:
        choices[Platform.FACEBOOK] = body.facebook
    if body.instagram is not None:
        choices[Platform.INSTAGRAM] = body.instagram
    if not choices:
        raise ValidationAppError("Elija al menos una cuenta (Facebook o Instagram).")
    try:
        async with runtime.open_client() as client:
            remote = {a.id: a for a in await client.list_connected_accounts()}
    except ComposioError as exc:
        raise _to_app_error(exc) from exc
    for platform, choice in choices.items():
        account = remote.get(choice.connected_account_id)
        if account is None or _platform_of(account) is not platform:
            raise ValidationAppError(
                "Esa cuenta no existe en el proyecto de Composio o no corresponde a la red."
            )
        if not account.active:
            raise ValidationAppError("Esa cuenta no está activa en Composio: vuelva a conectarla.")
    for platform, choice in choices.items():
        runtime.settings.select(
            SelectedAccount(
                platform=platform,
                connected_account_id=choice.connected_account_id,
                target_id=choice.target_id,
                label=choice.etiqueta,
            )
        )
    runtime.audit(
        actor="panel",
        action="composio.accounts_selected",
        entity_type="composio",
        entity_id="accounts",
        payload={
            "session": _session_ref(request),
            "redes": sorted(p.value for p in choices),
            "cuentas": sorted(ch.connected_account_id for ch in choices.values()),
        },
    )
    return await composio_status(runtime)
