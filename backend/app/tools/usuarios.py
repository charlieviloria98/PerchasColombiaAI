"""Administradores de la plataforma desde la consola del propietario (login multicliente).

Uso (lo envuelve ``scripts\\Crear-Administrador.ps1``)::

    python -m app.tools.usuarios crear-admin --correo nombre@gmail.com [--nombre "Nombre"]
    python -m app.tools.usuarios activar-admin --correo nombre@gmail.com
    python -m app.tools.usuarios listar

Sirve para dar de alta el PRIMER administrador y como recuperación si se pierde el acceso
(por ejemplo, si el único administrador quedó desactivado). No hay contraseñas: el correo
entra con «Continuar con Google». Cada cambio queda en la auditoría encadenada con HMAC.
Puede ejecutarse con Perchas abierto (SQLite en WAL; la auditoría serializa las escrituras).
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence

from sqlalchemy import select

from app.auth.accounts import AccountsService, normalize_email
from app.core.audit_key import get_or_create_audit_key
from app.core.clock import SystemClock
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.secrets import SecretStore
from app.core.session import ROLE_ADMIN
from app.models.accounts import Usuario
from app.server.stores import default_secret_store
from app.storage.db import create_db_engine, create_session_factory
from app.storage.migrate import upgrade_to_head

ACTOR = "propietario-local"


def run(
    argv: Sequence[str],
    *,
    settings: Settings | None = None,
    secret_store: SecretStore | None = None,
    out: Callable[[str], None] = print,
) -> int:
    parser = argparse.ArgumentParser(prog="usuarios")
    parser.add_argument("accion", choices=("crear-admin", "activar-admin", "listar"))
    parser.add_argument("--correo")
    parser.add_argument("--nombre")
    args = parser.parse_args(list(argv))
    if args.accion != "listar" and not args.correo:
        out("Indique el correo con --correo.")
        return 2

    settings = settings or get_settings()
    settings.ensure_dirs()
    store = secret_store or default_secret_store(settings)
    audit_key = get_or_create_audit_key(store)
    engine = create_db_engine(settings.db_path)
    try:
        upgrade_to_head(engine)
        factory = create_session_factory(engine)
        service = AccountsService(factory, SystemClock(), lambda: audit_key)
        try:
            if args.accion == "listar":
                admins = service.list_admins()
                if not admins:
                    out("No hay administradores. Cree uno con: crear-admin --correo <su correo>")
                for admin in admins:
                    estado = "activo" if admin.activo else "DESACTIVADO"
                    out(f"  {admin.correo} ({estado})")
                return 0
            email = normalize_email(args.correo)
            if args.accion == "crear-admin":
                service.add_user(
                    email, rol=ROLE_ADMIN, cliente_id=None, nombre=args.nombre, actor=ACTOR
                )
                out(f"Listo: {email} es administrador. Entre con «Continuar con Google».")
                return 0
            with factory() as db:
                user = db.scalar(select(Usuario).where(Usuario.correo == email))
            if user is None or user.rol != ROLE_ADMIN:
                out("Ese correo no es administrador. Use crear-admin.")
                return 1
            service.set_user_active(user.id, True, actor=ACTOR)
            out(f"Listo: el administrador {email} quedó activo.")
            return 0
        except AppError as exc:
            out(f"No se pudo: {exc.message}")
            return 1
    finally:
        engine.dispose()


def main() -> None:  # pragma: no cover - envoltorio de consola
    raise SystemExit(run(__import__("sys").argv[1:]))


if __name__ == "__main__":  # pragma: no cover
    main()
