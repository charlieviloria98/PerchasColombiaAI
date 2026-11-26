"""Socket de escucha exclusivo en loopback (F1-06, T-04).

En Windows se usa ``SO_EXCLUSIVEADDRUSE``: ningún otro proceso puede enlazar el mismo
puerto después (ni antes: si está ocupado, el arranque aborta). Sin esto, un programa local
podría suplantar el puerto y capturar el token de arranque.
"""

from __future__ import annotations

import socket
import sys

from app.core.config import HOST


def bind_exclusive_socket(host: str, port: int) -> socket.socket:
    """Crea el socket enlazado a ``host:port`` con uso exclusivo. Aborta si no se puede."""
    if host != HOST:
        raise ValueError("Solo se permite enlazar a 127.0.0.1")
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if sys.platform == "win32":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind((host, port))
    except OSError as exc:
        sock.close()
        raise SystemExit(
            f"Perchas no puede arrancar: el puerto {port} de {host} ya está en uso por otro "
            "programa (o hay otra copia de Perchas abierta). Ciérrala e inténtalo de nuevo."
        ) from exc
    sock.set_inheritable(False)  # B-07: FFmpeg y otros hijos no heredan el handle
    return sock
