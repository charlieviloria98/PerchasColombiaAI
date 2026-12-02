"""``ScrapeCreatorsReader``: lectura de publicaciones de una cuenta vía Composio (solo lectura).

* ``discover()`` usa SOLO lecturas gratuitas (lista de cuentas conectadas) para encontrar la
  conexión ``scrapecreators``. Sin clave de Composio o sin conexión NO se llama a ninguna
  herramienta de pago.
* ``list_posts`` hace UN intento (``read_attempts=1``), sin cursores, y acepta respuestas de
  hasta 8 MB. El costo de cada llamada lo reserva ``ReadBudget`` ANTES de llamar.
* La versión del toolkit queda fijada en ``composio.constants`` (``LOCKED_TOOLKIT_PREFIXES``).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Final

from app.fuentes import constants as k
from app.fuentes.parsers import SourcePost, parse_posts
from app.integrations.composio import constants as c
from app.integrations.composio.errors import (
    ComposioAccountError,
    ComposioError,
    ComposioNotConfiguredError,
)
from app.integrations.composio.runtime import ComposioRuntime

logger = logging.getLogger(__name__)

# Estados de la conexión (§6 del diseño).
SIN_CLAVE_COMPOSIO: Final[str] = "SIN_CLAVE_COMPOSIO"
FALTA_SCRAPECREATORS: Final[str] = "FALTA_SCRAPECREATORS"
CONEXION_INACTIVA: Final[str] = "CONEXION_INACTIVA"
VARIAS_CONEXIONES: Final[str] = "VARIAS_CONEXIONES"
SALDO_AGOTADO: Final[str] = "SALDO_AGOTADO"
FALTA_DRIVE: Final[str] = "FALTA_DRIVE"
OK: Final[str] = "OK"
NO_VERIFICADO: Final[str] = "NO_VERIFICADO"

TOOL_BY_NETWORK: Final[dict[str, str]] = {
    "INSTAGRAM": c.SC_IG_POSTS,
    "FACEBOOK": c.SC_FB_POSTS,
    "TIKTOK": c.SC_TT_VIDEOS,
}


@dataclass(frozen=True)
class Discovery:
    estado: str
    account_id: str | None = None


@dataclass(frozen=True)
class ListResult:
    """Resultado de una lectura. ``posts is None``: el formato del proveedor no se reconoció."""

    posts: list[SourcePost] | None
    log_id: str | None
    items_received: int


def tool_for(red: str) -> str:
    return TOOL_BY_NETWORK[red.upper()]


def build_arguments(red: str, identificador: str) -> dict[str, Any]:
    """Argumentos de la lista blanca (sin cursores)."""
    network = red.upper()
    if network == "INSTAGRAM":
        return {"handle": identificador, "trim": True}
    if network == "FACEBOOK":
        return {"url": identificador}
    if network == "TIKTOK":
        return {
            "handle": identificador,
            "trim": True,
            "region": k.TIKTOK_REGION,
            "sort_by": "latest",
        }
    raise ValueError("Red no admitida.")


class ScrapeCreatorsReader:
    def __init__(self, runtime: ComposioRuntime) -> None:
        self._rt = runtime

    async def discover(self) -> Discovery:
        """Estado de la conexión de ScrapeCreators (solo lecturas gratuitas)."""
        if not self._rt.configured:
            return Discovery(SIN_CLAVE_COMPOSIO)
        try:
            async with self._rt.open_client() as client:
                accounts = await client.list_connected_accounts()
        except ComposioNotConfiguredError:
            return Discovery(SIN_CLAVE_COMPOSIO)
        except ComposioAccountError:
            return Discovery(CONEXION_INACTIVA)
        except ComposioError:
            logger.warning("Fuentes: no se pudo verificar la conexión de ScrapeCreators")
            return Discovery(NO_VERIFICADO)
        mine = [a for a in accounts if a.toolkit == k.TOOLKIT_SLUG]
        if not mine:
            return Discovery(FALTA_SCRAPECREATORS)
        if len(mine) > 1:
            return Discovery(VARIAS_CONEXIONES)
        if not mine[0].active:
            return Discovery(CONEXION_INACTIVA)
        return Discovery(OK, mine[0].id)

    async def list_posts(self, account_id: str, red: str, identificador: str) -> ListResult:
        """Una lectura de pago. Los errores de Composio se propagan al ejecutor."""
        slug = tool_for(red)
        async with self._rt.open_client(
            k.LIST_TIMEOUT,
            max_response_bytes=k.LIST_MAX_RESPONSE_BYTES,
            read_attempts=1,
        ) as client:
            result = await client.execute(
                slug, build_arguments(red, identificador), connected_account_id=account_id
            )
        posts = parse_posts(red, result.data)
        return ListResult(posts, result.log_id, len(posts) if posts is not None else 0)
