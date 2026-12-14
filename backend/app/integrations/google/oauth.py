"""OAuth 2.0 para app de escritorio (loopback + PKCE S256) sobre ``core/http.py`` (F3-01, F3-05).

- ``OAuthStateStore``: ``state`` aleatorio (256 bits), de un solo uso, con caducidad de 10 min y
  ligado a la sesión del panel. El ``code_verifier`` solo vive aquí, en memoria.
- ``GoogleAuth``: renueva el access token con el refresh token del ``SecretStore``. El access
  token vive solo en memoria. Ante ``invalid_grant`` marca la conexión como caducada, avisa al
  dueño y pide reconectar. Si Google rota el refresh token, se guarda PRIMERO en el keyring y
  después se marca en la BD (T-24).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.audit import AuditService
from app.core.clock import Clock
from app.core.http import SafeHttpClient
from app.core.logging import register_secret
from app.core.secrets import SecretStore
from app.integrations.google.constants import (
    ACCESS_TOKEN_SAFETY_SECONDS,
    ALLOWED_SCOPES,
    AUTH_URL,
    DRIVE_BASE,
    KEY_CONNECTION,
    REVOKE_ENDPOINT,
    SECRET_CLIENT_ID,
    SECRET_CLIENT_SECRET,
    SECRET_REFRESH_TOKEN,
    STATE_MAX_PENDING,
    STATE_TTL_SECONDS,
    TOKEN_ENDPOINT,
)
from app.integrations.google.errors import (
    REAUTH_MESSAGE,
    GoogleApiError,
    GoogleNotConfiguredError,
    GoogleNotConnectedError,
    GoogleReauthRequiredError,
    GoogleScopeMissingError,
    OAuthRejectedError,
)
from app.integrations.google.pkce import code_challenge_s256, new_code_verifier, new_state
from app.models.ai_analytics import Notification
from app.models.enums import NotificationLevel
from app.repositories.google_state_repository import GoogleStateRepository
from app.services.notification_service import create_notification

logger = logging.getLogger(__name__)

FORM_HEADERS = {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"}
REAUTH_ENTITY = "google_reauth"


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def form_body(data: dict[str, str]) -> bytes:
    return urlencode(data).encode("ascii")


# ====================================================================================== state
@dataclass
class OAuthState:
    session_ref: str
    verifier: str
    scopes: tuple[str, ...]
    created_at: datetime
    code: str | None = None


class OAuthStateStore:
    """``state`` de un solo uso, con caducidad, ligado a la sesión del panel (T-19)."""

    def __init__(self, clock: Clock, ttl_seconds: int = STATE_TTL_SECONDS) -> None:
        self._clock = clock
        self._ttl = timedelta(seconds=ttl_seconds)
        self._lock = threading.Lock()
        self._items: dict[str, OAuthState] = {}

    def _purge(self, now: datetime) -> None:
        for key, item in list(self._items.items()):
            if now - item.created_at >= self._ttl:
                del self._items[key]

    def create(self, session_ref: str, scopes: tuple[str, ...]) -> tuple[str, str]:
        """Devuelve ``(state, code_challenge)``. El verificador queda solo en memoria."""
        state = new_state()
        verifier = new_code_verifier()
        now = self._clock.now()
        with self._lock:
            self._purge(now)
            while len(self._items) >= STATE_MAX_PENDING:
                oldest = min(self._items, key=lambda k: self._items[k].created_at)
                del self._items[oldest]
            self._items[_digest(state)] = OAuthState(session_ref, verifier, scopes, now)
        return state, code_challenge_s256(verifier)

    def _lookup(self, state: str | None) -> tuple[str, OAuthState] | None:
        if not state:
            return None
        key = _digest(state)
        for stored_key, item in self._items.items():
            if hmac.compare_digest(stored_key, key):
                return stored_key, item
        return None

    def park_code(self, state: str | None, code: str) -> bool:
        """Guarda el código del callback SIN sesión (la cookie Strict no viaja desde Google).

        El canje real ocurre después, en ``/complete``, ya con la sesión. No quema el state.
        """
        now = self._clock.now()
        with self._lock:
            self._purge(now)
            found = self._lookup(state)
            if found is None or found[1].code is not None:
                if found is not None:
                    del self._items[found[0]]
                return False
            found[1].code = code
            return True

    def owns(self, state: str | None) -> bool:
        """True si este almacén emitió ese ``state`` y sigue vigente. No lo modifica.

        Etapa 2: la vuelta de Google llega sin cookie de sesión; el anfitrión multicliente la
        envía a la instancia del cliente que inició la conexión.
        """
        now = self._clock.now()
        with self._lock:
            self._purge(now)
            return self._lookup(state) is not None

    def consume(self, state: str | None, session_ref: str | None) -> OAuthState:
        """Valida y QUEMA el state. Rechaza desconocido, reutilizado, caducado o de otra sesión."""
        now = self._clock.now()
        with self._lock:
            self._purge(now)
            found = self._lookup(state)
            if found is None:
                raise OAuthRejectedError(
                    "El enlace de conexión no es válido, ya se usó o caducó. Inicie de nuevo."
                )
            key, item = found
            del self._items[key]  # un solo uso, también si la sesión no coincide
            if session_ref is None or not hmac.compare_digest(item.session_ref, session_ref):
                raise OAuthRejectedError("La conexión no corresponde a esta sesión del panel.")
            return item

    def pending(self) -> int:
        with self._lock:
            self._purge(self._clock.now())
            return len(self._items)


# ====================================================================================== tokens
@dataclass(frozen=True)
class TokenGrant:
    access_token: str = field(repr=False)
    refresh_token: str | None = field(repr=False)
    scopes: frozenset[str]
    expires_in: int


_PERMISSION_ID = re.compile(r"^[A-Za-z0-9_\-]{1,64}$")


def _json_dict(response: httpx.Response) -> dict[str, Any]:
    try:
        data = json.loads(response.content or b"{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


class GoogleAuth:
    """Credenciales del cliente, access token en memoria y renovación con el refresh token."""

    def __init__(
        self,
        *,
        secrets: SecretStore,
        clock: Clock,
        session_factory: sessionmaker[Session],
        audit_key_provider: Callable[[], bytes | None] = lambda: None,
    ) -> None:
        self._secrets = secrets
        self._clock = clock
        self._factory = session_factory
        self._audit_key = audit_key_provider
        self._cache: tuple[str, datetime] | None = None

    # -- credenciales del cliente "Desktop app" (nunca se devuelven) -----------------------
    def has_credentials(self) -> bool:
        return self._secrets.exists(SECRET_CLIENT_ID) and self._secrets.exists(SECRET_CLIENT_SECRET)

    def credentials(self) -> tuple[str, str]:
        client_id = self._secrets.get(SECRET_CLIENT_ID)
        client_secret = self._secrets.get(SECRET_CLIENT_SECRET)
        if not client_id or not client_secret:
            raise GoogleNotConfiguredError()
        return client_id, client_secret

    def has_refresh_token(self) -> bool:
        return self._secrets.exists(SECRET_REFRESH_TOKEN)

    # -- estado de la conexión ----------------------------------------------------------------
    def connection(self) -> dict[str, Any]:
        with self._factory() as session:
            return GoogleStateRepository(session).get(KEY_CONNECTION)

    def granted_scopes(self) -> frozenset[str]:
        raw = self.connection().get("scopes", [])
        return frozenset(s for s in raw if isinstance(s, str) and s in ALLOWED_SCOPES)

    def require_connected(self) -> None:
        conn = self.connection()
        if conn.get("requiere_reconexion"):
            raise GoogleReauthRequiredError()
        if not self._secrets.exists(SECRET_REFRESH_TOKEN):
            raise GoogleNotConnectedError()

    def require_scope(self, scope: str) -> None:
        self.require_connected()
        if scope not in self.granted_scopes():
            raise GoogleScopeMissingError()

    def clear_cache(self) -> None:
        self._cache = None

    # -- invalid_grant -----------------------------------------------------------------------
    def mark_reauth(self) -> None:
        """El refresh token ya no sirve: se borra, se marca y se avisa al dueño (una vez)."""
        self._cache = None
        self._secrets.delete(SECRET_REFRESH_TOKEN)
        with self._factory() as session:
            repo = GoogleStateRepository(session)
            repo.update(KEY_CONNECTION, estado="requiere_reconexion", requiere_reconexion=True)
            already = session.scalar(
                select(Notification.id).where(
                    Notification.entity_type == REAUTH_ENTITY,
                    Notification.read_at.is_(None),
                )
            )
            if already is None:
                create_notification(
                    session,
                    self._clock,
                    level=NotificationLevel.CRITICA,
                    title="Vuelva a conectar Google Drive",
                    message=REAUTH_MESSAGE
                    + " Entre a Conexiones y, en la tarjeta «Google Drive y Calendar», pulse"
                    + " «Volver a conectar con Google».",
                    entity_type=REAUTH_ENTITY,
                    entity_id="drive",
                )
            AuditService(session, self._clock, self._audit_key()).record(
                actor="sistema",
                action="google.reauth_required",
                entity_type="google",
                entity_id="oauth",
                payload={"motivo": "invalid_grant"},
            )
            session.commit()
        logger.warning("Google: el refresh token caducó o fue revocado (invalid_grant)")

    # -- access token ----------------------------------------------------------------------
    async def access_token(self, http: SafeHttpClient, *, force: bool = False) -> str:
        now = self._clock.now()
        if not force and self._cache is not None and now < self._cache[1]:
            return self._cache[0]
        self.require_connected()
        refresh = self._secrets.get(SECRET_REFRESH_TOKEN)
        if not refresh:
            raise GoogleNotConnectedError()
        client_id, client_secret = self.credentials()
        response = await http.post(
            TOKEN_ENDPOINT,
            content=form_body(
                {
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "refresh_token": refresh,
                    "grant_type": "refresh_token",
                }
            ),
            headers=FORM_HEADERS,
            max_bytes=200_000,
        )
        data = _json_dict(response)
        if response.status_code in (400, 401) and data.get("error") == "invalid_grant":
            self.mark_reauth()
            raise GoogleReauthRequiredError()
        if response.status_code != 200 or not isinstance(data.get("access_token"), str):
            logger.warning("Google: fallo al renovar el token (HTTP %s)", response.status_code)
            raise GoogleApiError("No se pudo renovar el acceso a Google. Inténtelo de nuevo.")
        token: str = data["access_token"]
        register_secret(token)
        expires_in = int(data.get("expires_in", 3600))
        self._cache = (
            token,
            now + timedelta(seconds=max(expires_in - ACCESS_TOKEN_SAFETY_SECONDS, 30)),
        )
        rotated = data.get("refresh_token")
        if isinstance(rotated, str) and rotated and rotated != refresh:
            # T-24: primero el keyring, después la BD.
            self._secrets.set(SECRET_REFRESH_TOKEN, rotated)
            with self._factory() as session:
                GoogleStateRepository(session).ensure_secret_ref(
                    SECRET_REFRESH_TOKEN, "Refresh token de Google", now
                )
                session.commit()
        return token

    # -- canje del código y revocación -------------------------------------------------------
    async def exchange_code(
        self, http: SafeHttpClient, code: str, verifier: str, redirect_uri: str
    ) -> TokenGrant:
        client_id, client_secret = self.credentials()
        response = await http.post(
            TOKEN_ENDPOINT,
            content=form_body(
                {
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "code": code,
                    "code_verifier": verifier,
                    "grant_type": "authorization_code",
                    "redirect_uri": redirect_uri,
                }
            ),
            headers=FORM_HEADERS,
            max_bytes=200_000,
        )
        data = _json_dict(response)
        if response.status_code != 200 or not isinstance(data.get("access_token"), str):
            logger.warning("Google: canje del código rechazado (HTTP %s)", response.status_code)
            raise OAuthRejectedError("Google no aceptó el código de autorización. Inicie de nuevo.")
        access: str = data["access_token"]
        register_secret(access)
        refresh = data.get("refresh_token")
        if isinstance(refresh, str):
            register_secret(refresh)
        scope_text = data.get("scope")
        scopes = frozenset(scope_text.split()) if isinstance(scope_text, str) else frozenset()
        return TokenGrant(
            access_token=access,
            refresh_token=refresh if isinstance(refresh, str) and refresh else None,
            scopes=scopes,
            expires_in=int(data.get("expires_in", 3600)),
        )

    async def account_id(self, http: SafeHttpClient, access_token: str) -> str | None:
        """H3-01: ``permissionId`` de la cuenta dueña del token (Drive ``about``).

        Se usa solo el ``permissionId`` (estable, no es un dato de contacto): el correo no se
        pide ni se guarda. ``None`` si no se pudo verificar.
        """
        try:
            response = await http.get(
                f"{DRIVE_BASE}/about",
                params={"fields": "user(permissionId)"},
                headers={"Authorization": f"Bearer {access_token}"},
                max_bytes=100_000,
            )
        except Exception:
            logger.warning("Google: no se pudo consultar la identidad de la cuenta")
            return None
        if response.status_code != 200:
            logger.warning(
                "Google: identidad de la cuenta no disponible (HTTP %s)", response.status_code
            )
            return None
        user = _json_dict(response).get("user")
        pid = user.get("permissionId") if isinstance(user, dict) else None
        return pid if isinstance(pid, str) and _PERMISSION_ID.match(pid) else None

    async def revoke(self, http: SafeHttpClient, token: str) -> bool:
        """Revoca en Google. True si el token quedó revocado (o ya lo estaba)."""
        try:
            response = await http.post(
                REVOKE_ENDPOINT,
                content=form_body({"token": token}),
                headers=FORM_HEADERS,
                max_bytes=100_000,
            )
        except Exception:
            logger.warning("Google: no se pudo contactar el endpoint de revocación")
            return False
        if response.status_code == 200:
            return True
        return response.status_code == 400 and _json_dict(response).get("error") == "invalid_token"


def build_authorization_url(
    *,
    client_id: str,
    redirect_uri: str,
    scopes: tuple[str, ...],
    state: str,
    code_challenge: str,
    force_consent: bool,
) -> str:
    """URL de autorización con PKCE S256. ``prompt=consent`` solo si hace falta (F3-05)."""
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(scopes),
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "access_type": "offline",
    }
    if force_consent:
        params["prompt"] = "consent"
    return f"{AUTH_URL}?{urlencode(params)}"
