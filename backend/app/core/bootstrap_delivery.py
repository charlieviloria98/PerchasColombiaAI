"""Entrega del token de arranque al lanzador mediante un archivo con ACL restringida.

Decisión (ADR-016): archivo ``<datos>\run\bootstrap.token``, creado con exclusividad y con ACL
solo del usuario actual; el lanzador lo lee y lo borra. Se descartó stdout porque el lanzador
tendría que redirigir la salida del proceso y esta podría terminar en archivos de registro.
El token NUNCA se escribe en los logs.
"""

from __future__ import annotations

import logging
import os
import sys
from collections.abc import Callable
from pathlib import Path

from app.core.acl import restrict_to_current_user

logger = logging.getLogger(__name__)

BootstrapSink = Callable[[str], None]


class FileBootstrapSink:
    """Escribe el token en un archivo accesible solo por el usuario actual."""

    def __init__(self, path: Path, *, harden: bool | None = None) -> None:
        self.path = path
        self._harden = (sys.platform == "win32") if harden is None else harden

    def __call__(self, token: str) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.remove()
        fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            if self._harden:
                # Se restringe ANTES de escribir el secreto (fallo seguro: sin ACL, sin token).
                restrict_to_current_user(self.path)
            os.write(fd, token.encode("ascii"))
        except Exception:
            os.close(fd)
            self.remove()
            raise
        os.close(fd)
        logger.info("Token de arranque entregado al lanzador")

    def remove(self) -> None:
        self.path.unlink(missing_ok=True)
