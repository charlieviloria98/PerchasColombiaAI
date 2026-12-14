"""Activa o desactiva el modo real de UNA red (ADR-024). Solo en la consola del propietario.

Uso: ``python -m app.tools.real_mode activate|deactivate|status [--red facebook]``.

Controles: (1) la app debe estar cerrada (se comprueba tomando el puerto en exclusiva);
(2) la frase ``ACTIVAR <RED> EN REAL`` se escribe en una consola interactiva (nunca por
parámetro ni por tubería); (3) el cambio queda en la auditoría encadenada con HMAC (``k_audit``).
Desactivar no pide frase (es la dirección segura).
"""

from __future__ import annotations

import argparse
import socket
import sqlite3
import sys
from collections.abc import Callable, Sequence

from app.automation.real_mode_guard import invalidate_approvals
from app.core.audit_key import get_or_create_audit_key
from app.core.clock import SystemClock
from app.core.config import Settings, get_settings
from app.core.real_mode import NETWORKS, RealModeService
from app.core.secrets import KeyringSecretStore, SecretStore
from app.models.accounts import CLIENTE_PERCHAS_ID
from app.models.enums import Platform
from app.storage.db import create_db_engine, create_session_factory
from app.storage.migrate import upgrade_to_head
from app.tenancy.context import client_data_dir
from app.tenancy.secrets import client_service_name

ACTOR = "propietario-local"

EXPLANATION = (
    "MODO REAL en {red}: a partir de ahora, lo que usted apruebe para {red}\n"
    "SE PUBLICARÁ DE VERDAD "
    "(o se dejará listo para publicar, en WhatsApp y TikTok) en la cuenta real. Cada publicación\n"
    "sigue exigiendo su aprobación en el panel, y los límites diarios siguen vigentes. Las demás\n"
    "redes no cambian. Puede volver a simulador cuando quiera desde el panel (Conexiones) o con\n"
    "Desactivar-ModoReal.ps1."
)


def expected_phrase(red: str) -> str:
    return f"ACTIVAR {red.upper()} EN REAL"


def app_is_closed(settings: Settings) -> bool:
    """True si el puerto de la app está libre (la app no está en ejecución)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if sys.platform == "win32":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind((settings.host, settings.port))
    except OSError:
        return False
    finally:
        sock.close()
    return True


def _print_status(service: RealModeService, out: Callable[[str], None]) -> None:
    for net, entry in service.status().items():
        text = f"REAL desde {entry['activado_en']}" if entry["activo"] else "simulador"
        out(f"  {net}: {text}")


def _client_exists(settings: Settings, client_id: int) -> bool:
    """El cliente existe en la base de la plataforma (sin crearla ni migrarla)."""
    if not settings.db_path.exists():
        return False
    con = sqlite3.connect(f"file:{settings.db_path.as_posix()}?mode=ro", uri=True)
    try:
        row = con.execute("SELECT 1 FROM clientes WHERE id = ?", (client_id,)).fetchone()
    except sqlite3.Error:
        return False
    finally:
        con.close()
    return row is not None


def run(
    argv: Sequence[str],
    *,
    settings: Settings | None = None,
    secret_store: SecretStore | None = None,
    input_fn: Callable[[str], str] = input,
    out: Callable[[str], None] = print,
    interactive: bool | None = None,
    app_closed: Callable[[Settings], bool] = app_is_closed,
) -> int:
    parser = argparse.ArgumentParser(prog="real_mode", add_help=True)
    parser.add_argument("action", choices=("activate", "deactivate", "status"))
    parser.add_argument("--red", choices=NETWORKS)
    parser.add_argument("--cliente", type=int, default=CLIENTE_PERCHAS_ID)
    args = parser.parse_args(list(argv))
    if args.action != "status" and not args.red:
        out("Indique la red con --red (facebook, instagram, whatsapp o tiktok).")
        return 2

    settings = settings or get_settings()
    if args.cliente < 1:
        out("El número de cliente no es válido.")
        return 2
    if args.cliente != CLIENTE_PERCHAS_ID:
        if not _client_exists(settings, args.cliente):
            out(f"No existe el cliente {args.cliente}. Revise el número en la pantalla Clientes.")
            return 2
        # Etapa 2: cada cliente tiene su carpeta de datos y su espacio de secretos.
        settings = settings.model_copy(
            update={"data_dir": client_data_dir(settings.data_dir, args.cliente)}
        )
        if secret_store is None:
            secret_store = KeyringSecretStore(service=client_service_name(args.cliente))
    if args.action in ("activate", "deactivate") and not app_closed(settings):
        out("Perchas está abierta. Ciérrela (Ctrl+C en su ventana) y vuelva a ejecutar esto.")
        return 3
    if args.action == "activate":
        tty = sys.stdin.isatty() if interactive is None else interactive
        if not tty:
            out("La activación solo se acepta escribiendo la frase en una consola interactiva.")
            return 4
        out(EXPLANATION.format(red=args.red.capitalize()))
        phrase = expected_phrase(args.red)
        if input_fn(f'\nPara confirmar escriba exactamente "{phrase}": ') != phrase:
            out("La frase no coincide. No se cambió nada.")
            return 5

    store = secret_store or KeyringSecretStore()
    settings.ensure_dirs()
    engine = create_db_engine(settings.db_path)
    try:
        upgrade_to_head(engine)
        factory = create_session_factory(engine)
        with factory() as session:
            clock = SystemClock()
            audit_key = get_or_create_audit_key(store)
            service = RealModeService(session, clock, audit_key)
            if args.action == "status":
                _print_status(service, out)
                return 0
            extra = {"via": "script-local"}
            if args.action == "activate":
                if not service.status()[args.red]["activo"]:
                    # F-02: lo aprobado en simulador vuelve a pedir aprobación ANTES de activar.
                    moved = invalidate_approvals(
                        factory, clock, audit_key, Platform(args.red.upper())
                    )
                    if moved:
                        out(f"{moved} publicación(es) de {args.red} deben aprobarse de nuevo.")
                changed = service.activate(args.red, actor=ACTOR, extra=extra)
                out(
                    f"{args.red}: modo REAL activado."
                    if changed
                    else f"{args.red}: ya estaba en real."
                )
            else:
                changed = service.deactivate(args.red, actor=ACTOR, extra=extra)
                out(
                    f"{args.red}: vuelve a simulador."
                    if changed
                    else f"{args.red}: ya estaba en simulador."
                )
            return 0
    finally:
        engine.dispose()


def main() -> None:
    raise SystemExit(run(sys.argv[1:]))


if __name__ == "__main__":
    main()
