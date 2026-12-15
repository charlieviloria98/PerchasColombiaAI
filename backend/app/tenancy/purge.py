"""Borrado definitivo de lo que un cliente guarda en este equipo o servidor.

Se usa al BORRAR un negocio cliente (no al suspenderlo). Borra:

- sus secretos (claves, tokens de Google, Composio y su clave de auditoría) de SU almacén;
  nunca toca los de la plataforma (Perchas), aunque el cliente los herede;
- su carpeta ``<datos>/clientes/<id>``: base de datos, respaldos locales, medios, registros y,
  en modo servidor, su ``secretos.bin``.

No borra lo que vive fuera de la plataforma (respaldos que el cliente guardó en su Google Drive
u otra carpeta, ni lo ya publicado en sus redes): eso lo explica el panel antes de confirmar.
La instancia del cliente debe estar DETENIDA antes de llamar (base cerrada).
"""

from __future__ import annotations

import logging
import os
import shutil
import stat
import time
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any, Final

from app.core.secrets import SecretStore
from app.models.accounts import CLIENTE_PERCHAS_ID
from app.tenancy.context import CLIENTS_DIRNAME, client_data_dir
from app.tenancy.secrets import CLIENT_SECRET_NAMES

logger = logging.getLogger(__name__)

#: Reintentos al borrar la carpeta (en Windows un archivo recién cerrado puede seguir bloqueado
#: un instante por el antivirus o el indexador).
RMTREE_ATTEMPTS: Final[int] = 5
RMTREE_WAIT_SECONDS: Final[float] = 0.4


class PurgeError(Exception):
    """No se pudo borrar todo; el cliente sigue registrado (suspendido) para reintentar."""


def _make_writable(func: Callable[..., Any], path: str, _exc: object) -> None:
    # Nunca cambiar permisos a través de un enlace (tocaría el destino, fuera de la carpeta).
    if not os.path.islink(path):
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    func(path)


def _remove_tree(folder: Path) -> None:
    last: OSError | None = None
    for attempt in range(RMTREE_ATTEMPTS):
        if not folder.exists():
            return
        try:
            shutil.rmtree(folder, onexc=_make_writable)
            return
        except OSError as exc:
            last = exc
            time.sleep(RMTREE_WAIT_SECONDS * (attempt + 1))
    if folder.exists():
        raise PurgeError("No se pudieron borrar todos los archivos del cliente.") from last


def purge_client_storage(
    platform_data_dir: Path,
    client_id: int,
    own_store: SecretStore,
    *,
    secret_names: Iterable[str] = CLIENT_SECRET_NAMES,
) -> None:
    """Borra los secretos propios y la carpeta de datos de ``client_id``.

    ``own_store`` debe ser el almacén PROPIO del cliente (o uno que al borrar solo toque el
    propio, como ``FallbackSecretStore``). Nunca se acepta el cliente de la plataforma.
    """
    if client_id == CLIENTE_PERCHAS_ID or client_id < 1:
        raise PurgeError("Los datos de la plataforma no se pueden borrar desde aquí.")
    folder = client_data_dir(platform_data_dir, client_id)
    clients_root = (platform_data_dir / CLIENTS_DIRNAME).resolve()
    resolved = folder.resolve()
    # Defensa: nunca salir de <datos>/clientes ni seguir un enlace hacia la carpeta de otro.
    if folder.is_symlink() or resolved.parent != clients_root or resolved.name != str(client_id):
        raise PurgeError("Carpeta de cliente no válida.")
    names = sorted(secret_names)
    for name in names:
        own_store.delete(name)
    _remove_tree(resolved)
    for name in names:  # por si una petición tardía de la instancia volvió a guardar alguno
        own_store.delete(name)
    logger.info("Datos del cliente borrados", extra={"cliente": client_id})
