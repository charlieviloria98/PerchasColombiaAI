"""Inicio de sesión con Google (OpenID Connect, flujo de código con PKCE S256).

Seguridad:
- ``state`` de 256 bits, de un solo uso, con caducidad de 10 min, ligado al navegador que inició
  el flujo mediante una cookie propia (``perchas_login``, ``HttpOnly; SameSite=Lax``) cuya huella
  se guarda junto al ``state``. Evita el «login CSRF» (que alguien haga entrar a otra persona
  con SU cuenta).
- ``nonce`` aleatorio dentro del ``id_token`` (anti-reinyección) y PKCE S256.
- El ``id_token`` llega por comunicación DIRECTA con el endpoint de tokens de Google (TLS con
  certificado validado y lista blanca de hosts). Según OpenID Connect Core 3.1.3.7 (6), en ese
  caso basta validar el emisor por TLS; aun así se comprueban ``iss``, ``aud``, ``azp``,
  ``exp``, ``iat``, ``nonce`` y ``email_verified``.
- Solo se piden ``openid email profile``: no son permisos sensibles y no dan acceso a Drive.
- Nunca se guardan ni se registran tokens; el ``access_token`` del login se descarta.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import threading
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Final
from urllib.parse import urlencode

from app.core.clock import Clock
from app.core.http import SafeHttpClient
from app.core.logging import register_secret
from app.integrations.google.constants import AUTH_URL, TOKEN_ENDPOINT
from app.integrations.google.pkce import code_challenge_s256, new_code_verifier, new_state

LOGIN_SCOPES: Final[tuple[str, ...]] = ("openid", "email", "profile")
FLOW_COOKIE_NAME: Final[str] = "perchas_login"
FLOW_COOKIE_PATH: Final[str] = "/api/auth/google"
FLOW_TTL: Final[timedelta] = timedelta(minutes=10)
FLOW_MAX_PENDING: Final[int] = 50
CALLBACK_PATH: Final[str] = "/api/auth/google/callback"
GOOGLE_ISSUERS: Final[frozenset[str]] = frozenset(
    {"https://accounts.google.com", "accounts.google.com"}
)
CLOCK_SKEW: Final[timedelta] = timedelta(minutes=5)
MAX_ID_TOKEN_CHARS: Final[int] = 8_000
_FORM_HEADERS: Final[dict[str, str]] = {
    "Content-Type": "application/x-www-form-urlencoded",
    "Accept": "application/json",
}


class LoginRejectedError(Exception):
    """Rechazo del inicio de sesión. ``code`` es uno de ``LOGIN_ERROR_MESSAGES``."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code if code in LOGIN_ERROR_MESSAGES else "google_rechazo"


#: Mensajes fijos de la pantalla de login (nunca se muestra texto que venga en la URL).
LOGIN_ERROR_MESSAGES: Final[dict[str, str]] = {
    "cancelado": "Se canceló el inicio de sesión con Google. Puede intentarlo de nuevo.",
    "enlace_invalido": "El inicio de sesión caducó o no es válido. Inténtelo de nuevo.",
    "google_rechazo": "Google no pudo confirmar su identidad. Inténtelo de nuevo en un momento.",
    "no_autorizado": (
        "Esta cuenta de Google no tiene acceso a REDXORIA. Pida al administrador que registre "
        "su correo."
    ),
    "correo_no_verificado": "Google indica que el correo de esta cuenta no está verificado.",
    "cliente_suspendido": (
        "El acceso de su empresa está suspendido. Comuníquese con el administrador."
    ),
    "no_configurado": (
        "El inicio de sesión con Google todavía no está configurado en este equipo. El "
        "administrador puede entrar con el acceso de emergencia (Iniciar-Perchas.ps1 -Emergencia)."
    ),
    "sesion_cerrada": "Cerró la sesión. ¡Hasta pronto!",
}


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


@dataclass
class LoginFlow:
    binding_digest: str
    nonce: str
    verifier: str
    redirect_uri: str
    created_at: datetime


class LoginFlowStore:
    """Flujos de inicio de sesión pendientes, en memoria (como el ``state`` de Drive)."""

    def __init__(self, clock: Clock, ttl: timedelta = FLOW_TTL) -> None:
        self._clock = clock
        self._ttl = ttl
        self._lock = threading.Lock()
        self._items: dict[str, LoginFlow] = {}

    def _purge(self, now: datetime) -> None:
        for key, item in list(self._items.items()):
            if now - item.created_at >= self._ttl:
                del self._items[key]

    def create(self, binding: str, redirect_uri: str) -> tuple[str, str, str]:
        """Devuelve ``(state, code_challenge, nonce)``; el verificador queda en memoria."""
        state = new_state()
        verifier = new_code_verifier()
        nonce = secrets.token_urlsafe(32)
        now = self._clock.now()
        with self._lock:
            self._purge(now)
            while len(self._items) >= FLOW_MAX_PENDING:
                oldest = min(self._items, key=lambda k: self._items[k].created_at)
                del self._items[oldest]
            self._items[_digest(state)] = LoginFlow(
                binding_digest=_digest(binding),
                nonce=nonce,
                verifier=verifier,
                redirect_uri=redirect_uri,
                created_at=now,
            )
        return state, code_challenge_s256(verifier), nonce

    def consume(self, state: str | None, binding: str | None) -> LoginFlow:
        """Valida y QUEMA el ``state``: desconocido, caducado o de otro navegador -> rechazo."""
        if not state:
            raise LoginRejectedError("enlace_invalido")
        key = _digest(state)
        with self._lock:
            self._purge(self._clock.now())
            item = self._items.pop(key, None)
        if item is None:
            raise LoginRejectedError("enlace_invalido")
        if not binding or not hmac.compare_digest(item.binding_digest, _digest(binding)):
            raise LoginRejectedError("enlace_invalido")
        return item

    def pending(self) -> int:
        with self._lock:
            self._purge(self._clock.now())
            return len(self._items)


def build_login_url(
    *, client_id: str, redirect_uri: str, state: str, challenge: str, nonce: str
) -> str:
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(LOGIN_SCOPES),
        "state": state,
        "nonce": nonce,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "prompt": "select_account",
    }
    return f"{AUTH_URL}?{urlencode(params)}"


@dataclass(frozen=True)
class GoogleClaims:
    sub: str
    email: str
    name: str | None


def _b64url_json(part: str) -> dict[str, Any]:
    padded = part + "=" * (-len(part) % 4)
    try:
        data = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")))
    except (ValueError, UnicodeEncodeError) as exc:
        raise LoginRejectedError("google_rechazo") from exc
    if not isinstance(data, dict):
        raise LoginRejectedError("google_rechazo")
    return data


def _epoch(value: object) -> datetime:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise LoginRejectedError("google_rechazo")
    return datetime.fromtimestamp(float(value), tz=UTC)


def parse_id_token(id_token: str, *, client_id: str, nonce: str, now: datetime) -> GoogleClaims:
    """Valida las afirmaciones del ``id_token`` recibido del endpoint de tokens."""
    if not isinstance(id_token, str) or len(id_token) > MAX_ID_TOKEN_CHARS:
        raise LoginRejectedError("google_rechazo")
    parts = id_token.split(".")
    if len(parts) != 3:
        raise LoginRejectedError("google_rechazo")
    header = _b64url_json(parts[0])
    if str(header.get("alg", "")).lower() in ("", "none"):
        raise LoginRejectedError("google_rechazo")
    claims = _b64url_json(parts[1])
    if claims.get("iss") not in GOOGLE_ISSUERS:
        raise LoginRejectedError("google_rechazo")
    aud = claims.get("aud")
    audiences = aud if isinstance(aud, list) else [aud]
    if client_id not in audiences:
        raise LoginRejectedError("google_rechazo")
    if len(audiences) > 1 and claims.get("azp") != client_id:
        raise LoginRejectedError("google_rechazo")
    if _epoch(claims.get("exp")) + CLOCK_SKEW < now:
        raise LoginRejectedError("enlace_invalido")
    if _epoch(claims.get("iat")) - CLOCK_SKEW > now:
        raise LoginRejectedError("google_rechazo")
    token_nonce = claims.get("nonce")
    if not isinstance(token_nonce, str) or not hmac.compare_digest(token_nonce, nonce):
        raise LoginRejectedError("enlace_invalido")
    sub = claims.get("sub")
    email = claims.get("email")
    if not isinstance(sub, str) or not sub or len(sub) > 64:
        raise LoginRejectedError("google_rechazo")
    if not isinstance(email, str) or "@" not in email or len(email) > 254:
        raise LoginRejectedError("google_rechazo")
    if claims.get("email_verified") is not True:
        raise LoginRejectedError("correo_no_verificado")
    name = claims.get("name")
    return GoogleClaims(
        sub=sub,
        email=email.strip().lower(),
        name=name.strip()[:120] if isinstance(name, str) and name.strip() else None,
    )


async def exchange_code_for_claims(
    http: SafeHttpClient,
    *,
    client_id: str,
    client_secret: str,
    code: str,
    flow: LoginFlow,
    clock: Clock,
) -> GoogleClaims:
    """Canjea el código en Google y devuelve la identidad validada. Descarta los tokens."""
    response = await http.post(
        TOKEN_ENDPOINT,
        content=urlencode(
            {
                "client_id": client_id,
                "client_secret": client_secret,
                "code": code,
                "code_verifier": flow.verifier,
                "grant_type": "authorization_code",
                "redirect_uri": flow.redirect_uri,
            }
        ).encode("ascii"),
        headers=_FORM_HEADERS,
        max_bytes=200_000,
    )
    try:
        data = json.loads(response.content or b"{}")
    except ValueError:
        data = {}
    if response.status_code != 200 or not isinstance(data, dict):
        raise LoginRejectedError("google_rechazo")
    for name in ("access_token", "refresh_token", "id_token"):
        value = data.get(name)
        if isinstance(value, str) and value:
            register_secret(value)  # el redactor de logs nunca los escribe
    id_token = data.get("id_token")
    if not isinstance(id_token, str):
        raise LoginRejectedError("google_rechazo")
    return parse_id_token(id_token, client_id=client_id, nonce=flow.nonce, now=clock.now())
