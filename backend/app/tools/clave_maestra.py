"""Genera una clave maestra para el modo servidor (ADR-028).

Uso: ``python -m app.tools.clave_maestra``. Copie la línea que imprime y guárdela como variable
SECRETA ``PERCHAS_CLAVE_MAESTRA`` en la plataforma de hosting (nunca en un archivo del repo ni en
un .env). Si se pierde, los secretos guardados en el servidor no se pueden recuperar: habrá que
volver a pegarlos en Conexiones.
"""

from __future__ import annotations

from collections.abc import Callable

from app.core.config import MASTER_KEY_ENV
from app.server.secrets import generate_master_key


def run(out: Callable[[str], None] = print) -> int:
    out("Clave maestra nueva (guárdela como variable secreta en la plataforma de hosting):")
    out(f"{MASTER_KEY_ENV}={generate_master_key()}")
    return 0


def main() -> None:
    raise SystemExit(run())


if __name__ == "__main__":
    main()
