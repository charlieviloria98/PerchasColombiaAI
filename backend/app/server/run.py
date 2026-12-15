"""Arranque en modo servidor (Etapa 3, ADR-028): ``PERCHAS_MODO=servidor python -m app.main``.

Diferencias con el equipo del dueño:
- escucha en el contenedor (0.0.0.0:``PERCHAS_PORT``) y confía en las cabeceras del proxy HTTPS
  de la plataforma (``X-Forwarded-Proto/For``) para saber que la conexión es HTTPS;
- los secretos van en ``secretos.bin`` cifrado con la clave maestra (no hay Administrador de
  credenciales en Linux); cada cliente con su archivo y su subclave;
- Host y Origin solo se aceptan para la URL pública (y ``PERCHAS_HOSTS_EXTRA``).

El token de emergencia sigue en ``<datos>/run/bootstrap.token`` (se lee desde la consola del
servidor) y los códigos de confirmación salen en los registros de la plataforma.
"""

from __future__ import annotations

import logging
import os
import socket
from typing import TYPE_CHECKING

import uvicorn

from app.core.bootstrap_delivery import FileBootstrapSink
from app.server.secrets import (
    SECRETS_FILENAME,
    EncryptedFileSecretStore,
    derive_key,
    load_master_key,
)
from app.tenancy.context import client_data_dir
from app.tenancy.secrets import FallbackSecretStore

if TYPE_CHECKING:
    from app.core.config import Settings

logger = logging.getLogger(__name__)

#: Quién puede fijar X-Forwarded-*: en Railway, Render o Fly solo el proxy llega al contenedor.
FORWARDED_ALLOW_IPS_ENV = "PERCHAS_PROXY_IPS"


def platform_secret_store(settings: Settings, master: bytes) -> EncryptedFileSecretStore:
    return EncryptedFileSecretStore(
        settings.data_dir / SECRETS_FILENAME, derive_key(master, "plataforma")
    )


def client_secret_store(
    settings: Settings, master: bytes, client_id: int, platform: EncryptedFileSecretStore
) -> FallbackSecretStore:
    own = EncryptedFileSecretStore(
        client_data_dir(settings.data_dir, client_id) / SECRETS_FILENAME,
        derive_key(master, f"cliente-{client_id}"),
    )
    return FallbackSecretStore(own, platform)


def bind_server_socket(host: str, port: int) -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((host, port))
    except OSError as exc:
        sock.close()
        raise SystemExit(f"Perchas no puede escuchar en {host}:{port}: {exc}") from exc
    sock.set_inheritable(False)
    return sock


def run_server(settings: Settings) -> None:
    # Imports aquí: app.main importa este módulo.
    from app.main import (
        GRACEFUL_SHUTDOWN_SECONDS,
        KEEP_ALIVE_SECONDS,
        MAX_CONCURRENCY,
        MAX_HEADER_BYTES,
        create_app,
    )
    from app.tenancy.build import build_tenant_host
    from app.wiring.install import WiringOptions

    master = load_master_key()
    try:
        settings.ensure_dirs()
        os.chmod(settings.data_dir, 0o700)
    except PermissionError as exc:
        raise SystemExit(
            f"Perchas no puede escribir en {settings.data_dir}. Use el entrypoint de la imagen "
            "(ajusta el dueño del volumen y baja privilegios) o dé el volumen al uid 10001."
        ) from exc
    platform_store = platform_secret_store(settings, master)
    app = create_app(
        settings,
        bootstrap_sink=FileBootstrapSink(settings.bootstrap_token_path),
        secret_store=platform_store,
        start_automation=True,
        integrations=WiringOptions(),
    )
    host = build_tenant_host(
        app,
        settings=settings,
        secret_store_for=lambda cid: client_secret_store(settings, master, cid, platform_store),
        integrations=WiringOptions(),
    )
    sock = bind_server_socket(settings.host, settings.port)
    logger.info(
        "Perchas en modo servidor", extra={"url": settings.public_base_url, "puerto": settings.port}
    )
    config = uvicorn.Config(
        host,
        host=settings.host,
        port=settings.port,
        log_config=None,
        access_log=False,
        proxy_headers=True,
        forwarded_allow_ips=os.environ.get(FORWARDED_ALLOW_IPS_ENV, "*"),
        server_header=False,
        timeout_keep_alive=KEEP_ALIVE_SECONDS,
        timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_SECONDS,
        limit_concurrency=MAX_CONCURRENCY,
        h11_max_incomplete_event_size=MAX_HEADER_BYTES,
    )
    uvicorn.Server(config).run(sockets=[sock])
