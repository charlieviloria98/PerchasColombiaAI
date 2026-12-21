"""Clientes y usuarios: alta, baja, suspensión y resolución del inicio de sesión.

Reglas:
- No existen contraseñas: un usuario es un CORREO autorizado que entra con Google.
- Un cliente suspendido no puede entrar; sus sesiones se cierran al suspenderlo.
- Nunca puede quedar la plataforma sin un administrador activo.
- Todo cambio y todo inicio de sesión quedan en la cadena de auditoría (sin correos en el
  ``payload``: se registran ids).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.auth.google_login import GoogleClaims, LoginRejectedError
from app.core.audit import AuditService
from app.core.clock import Clock
from app.core.errors import ConflictError, ForbiddenError, NotFoundError, ValidationAppError
from app.core.session import ROLE_ADMIN, ROLE_CLIENT, Identity
from app.models.accounts import (
    CLIENTE_PERCHAS_ID,
    ESTADO_ACTIVO,
    ESTADO_SUSPENDIDO,
    MAX_MOTIVO_SUSPENSION,
    Cliente,
    Usuario,
)

_EMAIL: Final[re.Pattern[str]] = re.compile(
    r"^[^@\s<>\"'(),;:\\\[\]]{1,64}@[A-Za-z0-9.-]{1,189}\.[A-Za-z]{2,24}$"
)
MAX_NAME: Final[int] = 120
LAST_ADMIN_MESSAGE: Final[str] = (
    "No se puede quitar el último administrador activo de la plataforma."
)
SUPERADMIN_ONLY_MESSAGE: Final[str] = (
    "En REDXORIA solo hay un administrador (el correo configurado en el servidor). "
    "No se pueden agregar otros administradores."
)
SUPERADMIN_PROTECTED_MESSAGE: Final[str] = (
    "La cuenta del administrador de REDXORIA no se puede desactivar ni borrar."
)


def normalize_email(raw: str) -> str:
    email = (raw or "").strip().lower()
    if len(email) > 254 or not _EMAIL.match(email) or ".." in email:
        raise ValidationAppError("Escriba un correo válido, por ejemplo nombre@gmail.com.")
    return email


def clean_name(raw: str | None, *, required: bool = False) -> str | None:
    name = " ".join((raw or "").split())
    if not name:
        if required:
            raise ValidationAppError("Escriba el nombre.")
        return None
    if len(name) > MAX_NAME or any(ord(c) < 32 for c in name) or any(c in name for c in "<>"):
        raise ValidationAppError("El nombre es demasiado largo o tiene caracteres no permitidos.")
    return name


def clean_motivo(raw: str | None) -> str | None:
    """Motivo de suspensión: una sola línea, sin caracteres de control ni ``<>``, máx. 280.

    Vacío (o solo espacios) equivale a «sin motivo» (``None``).
    """
    motivo = " ".join((raw or "").split())
    if not motivo:
        return None
    if len(motivo) > MAX_MOTIVO_SUSPENSION:
        raise ValidationAppError(
            f"El motivo es demasiado largo (máximo {MAX_MOTIVO_SUSPENSION} caracteres)."
        )
    if any(ord(c) < 32 or 0x7F <= ord(c) < 0xA0 for c in motivo) or any(c in motivo for c in "<>"):
        raise ValidationAppError("El motivo tiene caracteres no permitidos.")
    return motivo


@dataclass(frozen=True)
class UserView:
    id: int
    correo: str
    nombre: str | None
    rol: str
    cliente_id: int | None
    activo: bool
    ultimo_acceso: str | None


@dataclass(frozen=True)
class ClientView:
    id: int
    nombre: str
    estado: str
    operativo: bool
    usuarios: list[UserView]
    #: Motivo de la suspensión (solo si está suspendido y el administrador lo escribió).
    motivo: str | None = None


def _user_view(user: Usuario) -> UserView:
    return UserView(
        id=user.id,
        correo=user.correo,
        nombre=user.nombre,
        rol=user.rol,
        cliente_id=user.cliente_id,
        activo=user.activo,
        ultimo_acceso=user.ultimo_acceso.isoformat() if user.ultimo_acceso else None,
    )


class AccountsService:
    def __init__(
        self,
        factory: sessionmaker[Session],
        clock: Clock,
        audit_key: Callable[[], bytes | None] = lambda: None,
        *,
        operational_ids: frozenset[int] = frozenset({CLIENTE_PERCHAS_ID}),
        superadmin_email: str | None = None,
    ) -> None:
        self._factory = factory
        self._clock = clock
        self._audit_key = audit_key
        self._operational = operational_ids
        #: REDXORIA: si está fijado, SOLO ese correo puede ser administrador (aunque otra cuenta
        #: figure como ``admin`` en la base). ``None``: comportamiento de siempre.
        self.superadmin_email = (superadmin_email or "").strip().lower() or None
        #: Etapa 2: con el anfitrión multicliente cada cliente tiene su propia instancia y base,
        #: así que todos tienen panel. Sin anfitrión (pruebas o un solo cliente), solo Perchas.
        self.serves_all_clients = False

    def admin_email_allowed(self, email: str | None) -> bool:
        """True si ese correo puede actuar como administrador (regla del superadministrador)."""
        if self.superadmin_email is None:
            return True
        return (email or "").strip().lower() == self.superadmin_email

    def identity_is_superadmin(self, identity: Identity) -> bool:
        """Administrador efectivo: rol admin y, si hay superadministrador, ese correo.

        El acceso de emergencia (``user_id`` ``None``, token de arranque leído en el servidor)
        se conserva como administrador.
        """
        if not identity.is_admin:
            return False
        return identity.user_id is None or self.admin_email_allowed(identity.correo)

    def ensure_superadmin(self, *, actor: str = "sistema-arranque") -> str:
        """Siembra idempotente de la cuenta del superadministrador (sin consola).

        Devuelve ``"creado"``, ``"reactivado"``, ``"existe"``, ``"conflicto"`` (el correo ya es
        de un usuario cliente: no se cambia su rol) o ``"desactivado"`` (no hay regla).
        Es seguro: entrar exige controlar ese correo en Google (``email_verified``).
        """
        email = self.superadmin_email
        if email is None:
            return "desactivado"
        with self._factory() as db:
            user = db.scalar(select(Usuario).where(Usuario.correo == email))
            if user is None:
                user = Usuario(correo=email, rol=ROLE_ADMIN, cliente_id=None, activo=True)
                db.add(user)
                db.flush()
                self._audit(db, actor, "usuarios.sembrar_superadmin", "usuario", user.id)
                db.commit()
                return "creado"
            if user.rol != ROLE_ADMIN:
                return "conflicto"
            if not user.activo:
                user.activo = True
                self._audit(db, actor, "usuarios.reactivar_superadmin", "usuario", user.id)
                db.commit()
                return "reactivado"
            return "existe"

    def is_operational(self, client_id: int) -> bool:
        """True si el panel de ese cliente tiene datos propios (puede operarse)."""
        return self.serves_all_clients or client_id in self._operational

    def _audit(
        self,
        db: Session,
        actor: str,
        action: str,
        entity: str,
        entity_id: object,
        **payload: object,
    ) -> None:
        AuditService(db, self._clock, self._audit_key()).record(
            actor=actor,
            action=action,
            entity_type=entity,
            entity_id=str(entity_id),
            payload=dict(payload) or None,
        )

    # ------------------------------------------------------------------ inicio de sesión
    def resolve_login(self, claims: GoogleClaims) -> Identity:
        """Identidad para el correo de Google, o ``LoginRejectedError``. Registra el intento."""
        with self._factory() as db:
            user = db.scalar(select(Usuario).where(Usuario.correo == claims.email))
            reason: str | None = None
            if user is None or not user.activo:
                reason = "no_autorizado"
            elif user.google_sub is not None and user.google_sub != claims.sub:
                reason = "no_autorizado"  # el correo ahora es de otra cuenta de Google
            elif user.rol == ROLE_ADMIN and not self.admin_email_allowed(user.correo):
                reason = "no_autorizado"  # REDXORIA: solo el superadministrador es admin
            elif user.rol == ROLE_CLIENT:
                client = db.get(Cliente, user.cliente_id)
                if client is None or client.estado != ESTADO_ACTIVO:
                    reason = "cliente_suspendido"
            if reason is not None or user is None:
                self._audit(
                    db,
                    "anonimo",
                    "auth.login_rechazado",
                    "usuario",
                    user.id if user is not None else "-",
                    motivo=reason or "no_autorizado",
                )
                db.commit()
                raise LoginRejectedError(reason or "no_autorizado")
            if user.google_sub is None:
                user.google_sub = claims.sub
            if user.nombre is None and claims.name:
                user.nombre = claims.name
            user.ultimo_acceso = self._clock.now()
            identity = Identity(
                user_id=user.id,
                correo=user.correo,
                nombre=user.nombre,
                rol=user.rol,
                cliente_id=user.cliente_id,
            )
            self._audit(db, f"usuario:{user.id}", "auth.login", "usuario", user.id, rol=user.rol)
            db.commit()
            return identity

    def default_client_for_admin(self) -> int | None:
        """Cliente que ve un administrador al entrar: Perchas si está activo; si no, ninguno."""
        with self._factory() as db:
            client = db.get(Cliente, CLIENTE_PERCHAS_ID)
            return client.id if client is not None and client.estado == ESTADO_ACTIVO else None

    def enabled_user_ids(self) -> set[int]:
        """Usuarios que pueden entrar hoy: activos y, si son de un cliente, con él activo."""
        with self._factory() as db:
            rows = db.execute(
                select(Usuario.id, Usuario.rol, Cliente.estado, Usuario.correo)
                .outerjoin(Cliente, Usuario.cliente_id == Cliente.id)
                .where(Usuario.activo.is_(True))
            ).all()
        return {
            uid
            for uid, rol, estado, correo in rows
            if (rol == ROLE_ADMIN and self.admin_email_allowed(correo))
            or (rol != ROLE_ADMIN and estado == ESTADO_ACTIVO)
        }

    def is_user_active(self, user_id: int) -> bool:
        with self._factory() as db:
            user = db.get(Usuario, user_id)
            return bool(user is not None and user.activo)

    # ------------------------------------------------------------------ consultas
    def client(self, client_id: int) -> Cliente | None:
        with self._factory() as db:
            client = db.get(Cliente, client_id)
            if client is not None:
                db.expunge(client)
            return client

    def client_ids(self) -> list[int]:
        """Ids de todos los clientes (activos o suspendidos): cada uno tiene su instancia."""
        with self._factory() as db:
            return list(db.scalars(select(Cliente.id).order_by(Cliente.id)).all())

    def active_client_ids(self) -> list[int]:
        """Ids de los clientes activos: solo ellos tienen instancia en marcha (Etapa 2)."""
        with self._factory() as db:
            return list(
                db.scalars(
                    select(Cliente.id).where(Cliente.estado == ESTADO_ACTIVO).order_by(Cliente.id)
                ).all()
            )

    def list_clients(self) -> list[ClientView]:
        with self._factory() as db:
            clients = db.scalars(select(Cliente).order_by(Cliente.id)).all()
            users = db.scalars(
                select(Usuario).where(Usuario.rol == ROLE_CLIENT).order_by(Usuario.correo)
            ).all()
            by_client: dict[int, list[UserView]] = {}
            for user in users:
                if user.cliente_id is not None:
                    by_client.setdefault(user.cliente_id, []).append(_user_view(user))
            return [
                ClientView(
                    id=c.id,
                    nombre=c.nombre,
                    estado=c.estado,
                    operativo=self.is_operational(c.id),
                    usuarios=by_client.get(c.id, []),
                    motivo=c.motivo_suspension if c.estado == ESTADO_SUSPENDIDO else None,
                )
                for c in clients
            ]

    def list_admins(self) -> list[UserView]:
        with self._factory() as db:
            admins = db.scalars(
                select(Usuario).where(Usuario.rol == ROLE_ADMIN).order_by(Usuario.correo)
            ).all()
            return [_user_view(u) for u in admins]

    def count_active_admins(self) -> int:
        with self._factory() as db:
            return self._active_admins(db)

    @staticmethod
    def _active_admins(db: Session) -> int:
        return int(
            db.scalar(
                select(func.count())
                .select_from(Usuario)
                .where(Usuario.rol == ROLE_ADMIN, Usuario.activo.is_(True))
            )
            or 0
        )

    # ------------------------------------------------------------------ clientes
    def create_client(self, nombre: str, *, actor: str) -> ClientView:
        name = clean_name(nombre, required=True) or ""
        with self._factory() as db:
            exists = db.scalar(select(Cliente.id).where(func.lower(Cliente.nombre) == name.lower()))
            if exists is not None:
                raise ConflictError("Ya existe un cliente con ese nombre.")
            client = Cliente(nombre=name, estado=ESTADO_ACTIVO)
            db.add(client)
            db.flush()
            self._audit(db, actor, "clientes.crear", "cliente", client.id)
            db.commit()
            return ClientView(
                id=client.id,
                nombre=client.nombre,
                estado=client.estado,
                operativo=self.is_operational(client.id),
                usuarios=[],
            )

    def set_client_state(
        self, client_id: int, estado: str, *, actor: str, motivo: str | None = None
    ) -> str:
        """Activa o suspende. ``motivo`` (opcional) solo se guarda al suspender; reactivar lo
        borra. La auditoría registra SI hubo motivo, nunca su texto (puede tener datos personales).
        """
        if estado not in (ESTADO_ACTIVO, ESTADO_SUSPENDIDO):
            raise ValidationAppError("Estado no válido.")
        nuevo_motivo = clean_motivo(motivo) if estado == ESTADO_SUSPENDIDO else None
        with self._factory() as db:
            client = db.get(Cliente, client_id)
            if client is None:
                raise NotFoundError("No existe ese cliente.")
            if client.estado != estado:
                client.estado = estado
                client.motivo_suspension = nuevo_motivo
                if nuevo_motivo is None:
                    self._audit(db, actor, f"clientes.{estado}", "cliente", client.id)
                else:
                    self._audit(
                        db, actor, f"clientes.{estado}", "cliente", client.id, con_motivo=True
                    )
                db.commit()
            elif client.motivo_suspension != nuevo_motivo:
                # Ya estaba en ese estado: solo cambia (o se borra) el motivo.
                client.motivo_suspension = nuevo_motivo
                self._audit(
                    db,
                    actor,
                    "clientes.motivo_suspension",
                    "cliente",
                    client.id,
                    con_motivo=nuevo_motivo is not None,
                )
                db.commit()
            return client.estado

    def check_client_deletable(self, client_id: int, confirm_name: str) -> Cliente:
        """Valida que se pueda borrar el cliente (sin borrar nada todavía).

        Reglas: nunca la plataforma (Perchas); el cliente debe estar SUSPENDIDO (así su
        instancia ya no publica) y hay que escribir su nombre exacto para confirmar.
        """
        if client_id == CLIENTE_PERCHAS_ID:
            raise ConflictError("Perchas es la plataforma: no se puede borrar.")
        client = self.client(client_id)
        if client is None:
            raise NotFoundError("No existe ese cliente.")
        if client.estado != ESTADO_SUSPENDIDO:
            raise ConflictError("Primero suspenda el acceso del cliente y después bórrelo.")
        typed = " ".join((confirm_name or "").split()).casefold()
        if typed != " ".join(client.nombre.split()).casefold():
            raise ValidationAppError("Escriba el nombre exacto del cliente para confirmar.")
        return client

    def delete_client(self, client_id: int, *, actor: str) -> int:
        """Borra el registro del cliente y los accesos de sus personas. Devuelve cuántos eran.

        Sus DATOS (base, respaldos, claves) se borran antes con ``TenantHost``; aquí solo queda
        la constancia en la auditoría (con el id, sin nombre ni correos).
        """
        if client_id == CLIENTE_PERCHAS_ID:
            raise ConflictError("Perchas es la plataforma: no se puede borrar.")
        with self._factory() as db:
            client = db.get(Cliente, client_id)
            if client is None:
                raise NotFoundError("No existe ese cliente.")
            if client.estado != ESTADO_SUSPENDIDO:
                raise ConflictError("Primero suspenda el acceso del cliente y después bórrelo.")
            users = db.scalars(select(Usuario).where(Usuario.cliente_id == client_id)).all()
            for user in users:
                db.delete(user)
            self._audit(db, actor, "clientes.borrar", "cliente", client.id, usuarios=len(users))
            db.flush()
            db.delete(client)
            db.commit()
            return len(users)

    # ------------------------------------------------------------------ usuarios
    def add_user(
        self,
        correo: str,
        *,
        rol: str,
        cliente_id: int | None,
        nombre: str | None,
        actor: str,
    ) -> UserView:
        email = normalize_email(correo)
        name = clean_name(nombre)
        if rol not in (ROLE_ADMIN, ROLE_CLIENT):
            raise ValidationAppError("Rol no válido.")
        if self.superadmin_email is not None:
            if rol == ROLE_ADMIN and email != self.superadmin_email:
                raise ForbiddenError(SUPERADMIN_ONLY_MESSAGE)
            if rol == ROLE_CLIENT and email == self.superadmin_email:
                raise ConflictError("Ese correo es el del administrador de la plataforma.")
        with self._factory() as db:
            if rol == ROLE_CLIENT:
                if cliente_id is None or db.get(Cliente, cliente_id) is None:
                    raise NotFoundError("No existe ese cliente.")
            else:
                cliente_id = None
            if db.scalar(select(Usuario.id).where(Usuario.correo == email)) is not None:
                raise ConflictError("Ese correo ya tiene acceso a la plataforma.")
            user = Usuario(correo=email, nombre=name, rol=rol, cliente_id=cliente_id, activo=True)
            db.add(user)
            db.flush()
            self._audit(
                db, actor, "usuarios.crear", "usuario", user.id, rol=rol, cliente_id=cliente_id
            )
            db.commit()
            return _user_view(user)

    def set_user_active(self, user_id: int, activo: bool, *, actor: str) -> UserView:
        with self._factory() as db:
            user = db.get(Usuario, user_id)
            if user is None:
                raise NotFoundError("No existe ese usuario.")
            if not activo and self._is_superadmin_user(user):
                raise ConflictError(SUPERADMIN_PROTECTED_MESSAGE)
            if (
                not activo
                and user.rol == ROLE_ADMIN
                and user.activo
                and self._active_admins(db) <= 1
            ):
                raise ConflictError(LAST_ADMIN_MESSAGE)
            if user.activo != activo:
                user.activo = activo
                self._audit(
                    db,
                    actor,
                    "usuarios.activar" if activo else "usuarios.desactivar",
                    "usuario",
                    user.id,
                )
                db.commit()
            return _user_view(user)

    def delete_user(self, user_id: int, *, actor: str) -> None:
        with self._factory() as db:
            user = db.get(Usuario, user_id)
            if user is None:
                raise NotFoundError("No existe ese usuario.")
            if self._is_superadmin_user(user):
                raise ConflictError(SUPERADMIN_PROTECTED_MESSAGE)
            if user.rol == ROLE_ADMIN and user.activo and self._active_admins(db) <= 1:
                raise ConflictError(LAST_ADMIN_MESSAGE)
            self._audit(db, actor, "usuarios.borrar", "usuario", user.id, rol=user.rol)
            db.delete(user)
            db.commit()

    def _is_superadmin_user(self, user: Usuario) -> bool:
        return (
            self.superadmin_email is not None
            and user.rol == ROLE_ADMIN
            and user.correo == self.superadmin_email
        )

    def user(self, user_id: int) -> UserView | None:
        with self._factory() as db:
            user = db.get(Usuario, user_id)
            return _user_view(user) if user is not None else None
