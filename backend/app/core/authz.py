"""Autorización por rol y por cliente (login multicliente, Etapa 1).

Se aplica en el middleware de seguridad, DESPUÉS de validar la sesión, para que ninguna ruta
quede sin regla por olvido:

1. **Solo administrador** (``admin_only``): la gestión de clientes, los respaldos, las
   conexiones y claves, el modo real y el presupuesto de IA (decisión D-1 del dueño). Un
   usuario cliente puede CONSULTAR el estado (GET) de lo que no es secreto, pero no cambiarlo.
2. **Cliente activo** (``client_gate``): toda la API operativa trabaja con los datos de UN
   cliente. Mientras no termine la Etapa 2 (datos separados por cliente) solo el cliente 1
   (Perchas) tiene datos; cualquier otro responde «cliente en preparación» para que nunca vea
   los de Perchas.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from typing import Final

from app.core.session import Identity
from app.models.accounts import CLIENTE_PERCHAS_ID

#: Clientes cuyos datos ya existen en la base. Etapa 2 hará esto por cliente.
OPERATIONAL_CLIENT_IDS: Final[frozenset[int]] = frozenset({CLIENTE_PERCHAS_ID})

#: Rutas que no trabajan con datos de un cliente (sesión, administración, salud).
CLIENT_FREE_PREFIXES: Final[tuple[str, ...]] = ("/api/auth/", "/api/admin/", "/api/confirmation/")
CLIENT_FREE_EXACT: Final[frozenset[str]] = frozenset({"/api/health", "/api/csrf"})

#: Solo el administrador, con cualquier método.
ADMIN_ONLY_PREFIXES: Final[tuple[str, ...]] = ("/api/admin/", "/api/backups")
#: Solo el administrador puede CAMBIAR (POST/PUT/PATCH/DELETE); el cliente puede consultar.
ADMIN_WRITE_PREFIXES: Final[tuple[str, ...]] = (
    "/api/oauth/google",
    "/api/composio",
    "/api/ai/credentials",
    "/api/settings/ai",
    "/api/real-mode",
    "/api/drive/root",
    "/api/drive/category-map",
    # ADR-021: solo el dueño apaga/enciende la aprobación por publicación.
    "/api/approvals/activar",
    "/api/approvals/desactivar",
    # ADR-025: el dueño responde por el permiso de cada fuente y por su gasto.
    "/api/fuentes",
)
#: GET que inician una conexión (equivalen a un cambio).
ADMIN_ONLY_GET_EXACT: Final[frozenset[str]] = frozenset(
    {"/api/oauth/google/start", "/api/oauth/google/complete"}
)

SAFE_METHODS: Final[frozenset[str]] = frozenset({"GET", "HEAD"})

ADMIN_ONLY_MESSAGE: Final[str] = (
    "Esta acción solo la puede hacer el administrador de la plataforma."
)
NO_CLIENT_MESSAGE: Final[str] = "Elija primero qué cliente quiere ver en la pantalla Clientes."
PREPARING_MESSAGE: Final[str] = (
    "Este cliente está en preparación: su panel se habilitará cuando sus datos queden separados "
    "de los de los demás clientes."
)


@dataclass(frozen=True)
class Denial:
    status: int
    code: str
    message: str


def _matches(path: str, prefix: str) -> bool:
    """``/api/backups`` cubre ``/api/backups`` y ``/api/backups/...`` pero no ``/api/backupsx``."""
    bare = prefix.rstrip("/")
    return path == bare or path.startswith(bare + "/")


def _is_api(path: str) -> bool:
    return path == "/api" or path.startswith("/api/")


def admin_only(path: str, method: str) -> bool:
    """True si la ruta es exclusiva del administrador para ese método."""
    if any(_matches(path, p) for p in ADMIN_ONLY_PREFIXES):
        return True
    if path in ADMIN_ONLY_GET_EXACT:
        return True
    return method.upper() not in SAFE_METHODS and any(
        _matches(path, p) for p in ADMIN_WRITE_PREFIXES
    )


def needs_client(path: str) -> bool:
    """True si la ruta trabaja con los datos de un cliente."""
    if not _is_api(path) or path in CLIENT_FREE_EXACT:
        return False
    return not any(_matches(path, p) for p in CLIENT_FREE_PREFIXES)


def authorize(
    identity: Identity,
    active_client_id: int | None,
    path: str,
    method: str,
    operational: Collection[int] = OPERATIONAL_CLIENT_IDS,
) -> Denial | None:
    """``None`` si se permite; si no, el rechazo que debe responder el middleware.

    ``operational``: clientes cuyos datos sirve ESTA instancia (Etapa 2: cada cliente tiene su
    propia instancia y su propia base; la de la plataforma sirve a Perchas, el cliente 1).
    """
    if not identity.is_admin and admin_only(path, method):
        return Denial(403, "solo_administrador", ADMIN_ONLY_MESSAGE)
    if needs_client(path):
        if active_client_id is None:
            return Denial(409, "sin_cliente_activo", NO_CLIENT_MESSAGE)
        if active_client_id not in operational:
            return Denial(403, "cliente_en_preparacion", PREPARING_MESSAGE)
    return None
