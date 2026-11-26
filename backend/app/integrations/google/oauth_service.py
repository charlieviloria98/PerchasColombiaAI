"""Casos de uso de la conexión con Google: credenciales, inicio, callback, estado y desconexión.

F3-01 (PKCE + state), F3-02 (lista blanca de scopes), F3-04 (desconectar revoca y borra),
F3-05 (reutiliza el refresh token; guardado atómico keyring -> BD; sin ``prompt=consent``
permanente).
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any

from app.core.errors import ValidationAppError
from app.integrations.google.constants import (
    ALLOWED_SCOPES,
    BASE_SCOPES,
    KEY_CALENDAR,
    KEY_CAMPAIGN_FOLDERS,
    KEY_CATEGORY_MAP,
    KEY_CONNECTION,
    KEY_DRIVE_FILE_INDEX,
    KEY_DRIVE_FOLDERS,
    KEY_DRIVE_ROOT,
    KEY_DRIVE_SYNC,
    KEY_MASTER_DOC,
    SCOPE_CALENDAR_APP,
    SCOPE_DRIVE_FILE,
    SCOPE_DRIVE_READONLY,
    SECRET_CLIENT_ID,
    SECRET_CLIENT_SECRET,
    SECRET_REFRESH_TOKEN,
    STATE_TTL_SECONDS,
)
from app.integrations.google.errors import GoogleNotConfiguredError, OAuthRejectedError
from app.integrations.google.oauth import build_authorization_url
from app.integrations.google.runtime import GoogleRuntime
from app.repositories.google_state_repository import GoogleStateRepository

logger = logging.getLogger(__name__)

_CLIENT_ID = re.compile(r"^[0-9]{6,}-[A-Za-z0-9_\-]{10,}\.apps\.googleusercontent\.com$")
_CLIENT_SECRET = re.compile(r"^[A-Za-z0-9_\-]{10,200}$")

#: Funciones que dejan de estar disponibles si falta cada scope (T-20: "parcial").
FEATURES_BY_SCOPE: dict[str, tuple[str, ...]] = {
    SCOPE_DRIVE_READONLY: ("sincronizacion_drive", "documento_maestro"),
    SCOPE_DRIVE_FILE: ("carpetas_de_campana",),
    SCOPE_CALENDAR_APP: ("calendario",),
}


#: H3-01: estado ligado a la cuenta; al cambiar de cuenta se borra y el dueño elige otra vez.
ACCOUNT_BOUND_KEYS: tuple[str, ...] = (
    KEY_DRIVE_ROOT,
    KEY_DRIVE_FOLDERS,
    KEY_DRIVE_FILE_INDEX,
    KEY_DRIVE_SYNC,  # incluye el page token de ``changes``
    KEY_CATEGORY_MAP,
    KEY_CAMPAIGN_FOLDERS,
    KEY_MASTER_DOC,
    KEY_CALENDAR,
)
WRONG_ACCOUNT_MESSAGE = (
    "Esta es otra cuenta de Google distinta a la conectada. "
    "Desconecte primero y vuelva a conectar con la cuenta correcta."
)


@dataclass(frozen=True)
class StartResult:
    url: str
    expires_in_seconds: int


@dataclass(frozen=True)
class DisconnectResult:
    revoked_at_google: bool
    local_cleared: bool


def _public_status(conn: dict[str, Any], *, configured: bool, has_token: bool) -> dict[str, Any]:
    granted = [s for s in conn.get("scopes", []) if s in ALLOWED_SCOPES]
    requested = [s for s in conn.get("scopes_pedidos", []) if s in ALLOWED_SCOPES]
    missing = [s for s in requested if s not in granted]
    unavailable: list[str] = []
    for scope in missing:
        unavailable.extend(FEATURES_BY_SCOPE.get(scope, ()))
    if not configured:
        state = "sin_configurar"
    elif conn.get("requiere_reconexion"):
        state = "requiere_reconexion"
    elif not has_token:
        state = "sin_conectar"
    elif missing:
        state = "parcial"
    else:
        state = "conectada"
    return {
        "configurada": configured,
        "conectada": has_token and not conn.get("requiere_reconexion", False),
        "estado": state,
        "permisos": {
            "drive_lectura": SCOPE_DRIVE_READONLY in granted,
            "drive_archivos": SCOPE_DRIVE_FILE in granted,
            "calendario": SCOPE_CALENDAR_APP in granted,
        },
        "calendario_solicitado": bool(conn.get("calendario_solicitado", False)),
        "funciones_no_disponibles": unavailable,
        "conectada_en": conn.get("conectada_en"),
        "mensaje": (
            (
                WRONG_ACCOUNT_MESSAGE
                if conn.get("motivo") == "cuenta_distinta"
                else "Vuelva a conectar Google Drive: el permiso caducó o fue revocado."
            )
            if conn.get("requiere_reconexion")
            else None
        ),
    }


class GoogleOAuthService:
    def __init__(self, runtime: GoogleRuntime) -> None:
        self._rt = runtime

    # -- credenciales del cliente (nunca se devuelven) --------------------------------------
    def save_credentials(
        self, client_id: str, client_secret: str, *, actor: str, session_ref: str | None
    ) -> None:
        client_id = client_id.strip()
        client_secret = client_secret.strip()
        if not _CLIENT_ID.match(client_id):
            raise ValidationAppError(
                "El ID de cliente no parece válido. Debe terminar en .apps.googleusercontent.com."
            )
        if not _CLIENT_SECRET.match(client_secret):
            raise ValidationAppError("El secreto del cliente no parece válido. Cópielo completo.")
        previous = self._rt.secrets.get(SECRET_CLIENT_ID)
        now = self._rt.clock.now()
        self._rt.secrets.set(SECRET_CLIENT_ID, client_id)
        self._rt.secrets.set(SECRET_CLIENT_SECRET, client_secret)
        with self._rt.session_factory() as session:
            repo = GoogleStateRepository(session)
            repo.ensure_secret_ref(SECRET_CLIENT_ID, "ID de cliente OAuth de Google", now)
            repo.ensure_secret_ref(SECRET_CLIENT_SECRET, "Secreto de cliente OAuth de Google", now)
            if previous is not None and previous != client_id:
                # Otro cliente OAuth: el refresh token anterior ya no sirve.
                self._rt.secrets.delete(SECRET_REFRESH_TOKEN)
                self._rt.auth.clear_cache()
                repo.put(KEY_CONNECTION, self._disconnected_state(repo))
            self._rt.audit(
                session,
                actor=actor,
                action="google.credentials_saved",
                entity_type="google",
                entity_id="oauth",
                payload={"session": session_ref},  # nunca los valores
            )
            session.commit()

    # -- inicio ------------------------------------------------------------------------------
    def start(self, *, session_ref: str | None, calendar: bool) -> StartResult:
        if session_ref is None:
            raise OAuthRejectedError("Se necesita una sesión del panel para conectar Google.")
        client_id, _ = self._rt.auth.credentials()
        scopes = (*BASE_SCOPES, SCOPE_CALENDAR_APP) if calendar else BASE_SCOPES
        state, challenge = self._rt.oauth_states.create(session_ref, scopes)
        conn = self._rt.auth.connection()
        # F3-05: ``prompt=consent`` solo si no hay refresh token vigente (primera vez o reconexión).
        force_consent = not self._rt.auth.has_refresh_token() or bool(
            conn.get("requiere_reconexion")
        )
        url = build_authorization_url(
            client_id=client_id,
            redirect_uri=self._rt.redirect_uri,
            scopes=scopes,
            state=state,
            code_challenge=challenge,
            force_consent=force_consent,
        )
        return StartResult(url=url, expires_in_seconds=STATE_TTL_SECONDS)

    # -- callback ---------------------------------------------------------------------------
    async def complete(
        self, *, state: str | None, code: str | None, session_ref: str | None
    ) -> dict[str, Any]:
        """Valida el state ANTES de llamar al endpoint de token (T-19)."""
        st = self._rt.oauth_states.consume(state, session_ref)
        auth_code = code or st.code
        if not auth_code:
            raise OAuthRejectedError("Google no envió el código de autorización.")
        async with self._rt.open_http() as http:
            grant = await self._rt.auth.exchange_code(
                http, auth_code, st.verifier, self._rt.redirect_uri
            )
            requested = set(st.scopes)
            extra = {s for s in grant.scopes if s not in requested or s not in ALLOWED_SCOPES}
            if extra:
                # T-20: scopes de más -> se revoca y se rechaza.
                await self._rt.auth.revoke(http, grant.refresh_token or grant.access_token)
                with self._rt.session_factory() as session:
                    self._rt.audit(
                        session,
                        actor="panel",
                        action="google.scopes_rejected",
                        entity_type="google",
                        entity_id="oauth",
                        payload={"scopes_de_mas": sorted(extra)},
                    )
                    session.commit()
                raise OAuthRejectedError(
                    "Google concedió permisos de más. Por seguridad se canceló la conexión."
                )
            existing = self._rt.secrets.get(SECRET_REFRESH_TOKEN)
            refresh = grant.refresh_token or existing
            if not refresh:
                await self._rt.auth.revoke(http, grant.access_token)
                raise OAuthRejectedError(
                    "Google no entregó el acceso continuo. Desconecte y vuelva a conectar."
                )
            # H3-01: ¿es la misma cuenta que ya estaba conectada?
            stored_id = self._rt.auth.connection().get("cuenta_id")
            stored_id = stored_id if isinstance(stored_id, str) and stored_id else None
            account_id: str | None = None
            if SCOPE_DRIVE_READONLY in grant.scopes:
                account_id = await self._rt.auth.account_id(http, grant.access_token)
            changed = False
            if stored_id is not None:
                if account_id is None:  # no verificable: no se acepta ni se pisa nada
                    await self._rt.auth.revoke(http, grant.refresh_token or grant.access_token)
                    raise OAuthRejectedError(
                        "No se pudo verificar la cuenta de Google. Inténtelo de nuevo."
                    )
                changed = account_id != stored_id
            if changed and not grant.refresh_token:
                # Otra cuenta y Google no entregó refresh token: no se marca como conectada.
                await self._rt.auth.revoke(http, grant.access_token)
                self._mark_wrong_account()
                raise OAuthRejectedError(WRONG_ACCOUNT_MESSAGE)
            if changed and existing:  # puede no haber (tras desconectar)
                await self._rt.auth.revoke(http, existing)  # el token de la cuenta anterior
        now = self._rt.clock.now()
        # T-24: primero el keyring, después la BD.
        if grant.refresh_token and grant.refresh_token != existing:
            self._rt.secrets.set(SECRET_REFRESH_TOKEN, grant.refresh_token)
        self._rt.auth.clear_cache()
        granted = sorted(grant.scopes & ALLOWED_SCOPES)
        with self._rt.session_factory() as session:
            repo = GoogleStateRepository(session)
            repo.ensure_secret_ref(SECRET_REFRESH_TOKEN, "Refresh token de Google", now)
            if changed:  # cuenta nueva: nada del inventario anterior vale; el dueño vuelve a elegir
                for key in ACCOUNT_BOUND_KEYS:
                    repo.delete(key)
            repo.put(
                KEY_CONNECTION,
                {
                    "estado": "parcial" if set(st.scopes) - set(granted) else "conectada",
                    "scopes": granted,
                    "scopes_pedidos": list(st.scopes),
                    "calendario_solicitado": SCOPE_CALENDAR_APP in st.scopes,
                    "conectada_en": now.isoformat(),
                    "requiere_reconexion": False,
                    "cuenta_id": account_id or stored_id,
                },
            )
            self._rt.audit(
                session,
                actor="panel",
                action="google.connected",
                entity_type="google",
                entity_id="oauth",
                payload={
                    "scopes": granted,
                    "faltantes": sorted(set(st.scopes) - set(granted)),
                    "cuenta_cambiada": changed,
                },
            )
            session.commit()
        return self.status()

    @staticmethod
    def _disconnected_state(repo: GoogleStateRepository) -> dict[str, Any]:
        """Desconectada, pero recordando la cuenta para detectar un cambio al reconectar."""
        state: dict[str, Any] = {"estado": "desconectada"}
        account = repo.get(KEY_CONNECTION).get("cuenta_id")
        if isinstance(account, str) and account:
            state["cuenta_id"] = account
        return state

    def _mark_wrong_account(self) -> None:
        """Deja la conexión previa intacta pero exige desconectar antes de reconectar."""
        with self._rt.session_factory() as session:
            repo = GoogleStateRepository(session)
            repo.update(KEY_CONNECTION, requiere_reconexion=True, motivo="cuenta_distinta")
            self._rt.audit(
                session,
                actor="panel",
                action="google.account_mismatch",
                entity_type="google",
                entity_id="oauth",
                payload={},  # sin identificadores de cuenta
            )
            session.commit()

    def park_code(self, state: str | None, code: str) -> bool:
        return self._rt.oauth_states.park_code(state, code)

    # -- estado -----------------------------------------------------------------------------
    def status(self) -> dict[str, Any]:
        auth = self._rt.auth
        return _public_status(
            auth.connection(),
            configured=auth.has_credentials(),
            has_token=auth.has_refresh_token()
            or bool(auth.connection().get("requiere_reconexion")),
        )

    # -- desconexión (F3-04) ---------------------------------------------------------------
    async def disconnect(
        self, *, actor: str, session_ref: str | None, delete_credentials: bool = False
    ) -> DisconnectResult:
        token = self._rt.secrets.get(SECRET_REFRESH_TOKEN)
        revoked = False
        if token:
            async with self._rt.open_http() as http:
                revoked = await self._rt.auth.revoke(http, token)
        # Se borra en local SIEMPRE, aunque la revocación remota haya fallado.
        self._rt.secrets.delete(SECRET_REFRESH_TOKEN)
        if delete_credentials:
            self._rt.secrets.delete(SECRET_CLIENT_ID)
            self._rt.secrets.delete(SECRET_CLIENT_SECRET)
        self._rt.auth.clear_cache()
        with self._rt.session_factory() as session:
            repo = GoogleStateRepository(session)
            repo.put(
                KEY_CONNECTION,
                {**self._disconnected_state(repo), "requiere_reconexion": False},
            )
            repo.drop_secret_ref(SECRET_REFRESH_TOKEN)
            if delete_credentials:
                repo.drop_secret_ref(SECRET_CLIENT_ID)
                repo.drop_secret_ref(SECRET_CLIENT_SECRET)
            self._rt.audit(
                session,
                actor=actor,
                action="google.disconnected",
                entity_type="google",
                entity_id="oauth",
                payload={
                    "session": session_ref,
                    "revocado_en_google": revoked,
                    "credenciales_borradas": delete_credentials,
                },
            )
            session.commit()
        if not revoked and token:
            logger.warning("Google: desconectado en local; la revocación remota no se confirmó")
        return DisconnectResult(revoked_at_google=revoked, local_cleared=True)


def require_configured(runtime: GoogleRuntime) -> None:
    if not runtime.auth.has_credentials():
        raise GoogleNotConfiguredError()
