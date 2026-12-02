"""``FuenteService``: alta, pausa, reanudación, baja y configuración de las fuentes.

Todo cambio queda en la auditoría encadenada (HMAC). El código F7-04 lo exige la capa de API
(alta y subir el presupuesto); pausar, quitar y bajar el presupuesto van en la dirección segura y
no lo piden. La cuenta de la fuente SÍ viaja a Composio/ScrapeCreators (es el argumento de la
lectura); lo que nunca sale de la base local y de esta auditoría es el nombre de quien dio el
permiso. Ni la cuenta ni ese nombre van a la IA ni a ``posts.extra``.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy.orm import Session, sessionmaker

from app.automation.approvals import ApprovalManager
from app.automation.db import write_session
from app.core.audit import AuditService
from app.core.clock import Clock
from app.core.errors import AppError, ConflictError, NotFoundError, ValidationAppError
from app.fuentes import constants as k
from app.fuentes.handles import InvalidAccountError, normalize_account
from app.fuentes.repository import (
    FuentesConfig,
    FuentesRepository,
    load_config,
    save_config,
)
from app.models.fuentes import FuenteAutorizada

logger = logging.getLogger(__name__)


class PreconditionError(AppError):
    status_code = 412
    code = "precondicion"
    message = "No se cumple una condición previa."


class TooManyReadsError(AppError):
    status_code = 429
    code = "demasiadas_lecturas"
    message = "Se alcanzó el límite de lecturas."


@dataclass(frozen=True)
class RegisterRequest:
    red: str
    cuenta: str
    permiso_otorgado_por: str
    categoria: str
    redes_destino: Sequence[str] | None
    importar_desde_dias: int
    etiqueta: str | None = None
    declaracion_version: str = k.DECLARATION_VERSION


def _destinations(raw: Sequence[str] | None) -> list[str]:
    names = [n.upper() for n in (raw if raw else k.DEFAULT_DEST_NETWORKS)]
    if any(n not in k.DEST_NETWORKS for n in names):
        raise ValidationAppError("Red de destino no válida.")
    return [n for n in k.DEST_NETWORKS if n in names]


class FuenteService:
    def __init__(
        self,
        factory: sessionmaker[Session],
        clock: Clock,
        approvals: Callable[[], ApprovalManager],
        audit_key_provider: Callable[[], bytes | None] = lambda: None,
    ) -> None:
        self._factory = factory
        self._clock = clock
        self._approvals = approvals
        self._audit_key = audit_key_provider

    def _audit(
        self, session: Session, action: str, fuente_id: int | None, payload: dict[str, object]
    ) -> None:
        AuditService(session, self._clock, self._audit_key()).record(
            actor=k.ACTOR,
            action=action,
            entity_type="fuente",
            entity_id=str(fuente_id) if fuente_id is not None else None,
            payload=payload,
        )

    # ------------------------------------------------------------------ alta
    def precheck(self, request: RegisterRequest) -> None:
        """Mismas validaciones que ``register`` SIN escribir (antes de gastar el código F7-04)."""
        red = request.red.upper()
        if red not in k.SOURCE_NETWORKS:
            raise ValidationAppError("Red de origen no válida.")
        try:
            account = normalize_account(red, request.cuenta)
        except InvalidAccountError as exc:
            raise ValidationAppError(str(exc)) from exc
        _destinations(request.redes_destino)
        with self._factory() as session:
            repo = FuentesRepository(session)
            if repo.count_visible() >= k.MAX_FUENTES:
                raise ValidationAppError(f"Se alcanzó el máximo de {k.MAX_FUENTES} fuentes.")
            if repo.exists_active(red, account):
                raise ConflictError("Esa cuenta ya está registrada como fuente.")

    def register(self, request: RegisterRequest, *, session_ref: str | None) -> int:
        red = request.red.upper()
        if red not in k.SOURCE_NETWORKS:
            raise ValidationAppError("Red de origen no válida.")
        if request.categoria not in k.CATEGORIES:
            raise ValidationAppError("Categoría no válida.")
        if request.declaracion_version != k.DECLARATION_VERSION:
            raise ValidationAppError("Versión de la declaración no válida.")
        try:
            account = normalize_account(red, request.cuenta)
        except InvalidAccountError as exc:
            raise ValidationAppError(str(exc)) from exc
        destinations = _destinations(request.redes_destino)
        now = self._clock.now()
        with write_session(self._factory) as session:
            repo = FuentesRepository(session)
            if repo.count_visible() >= k.MAX_FUENTES:
                raise ValidationAppError(f"Se alcanzó el máximo de {k.MAX_FUENTES} fuentes.")
            if repo.exists_active(red, account):
                raise ConflictError("Esa cuenta ya está registrada como fuente.")
            row = FuenteAutorizada(
                red=red,
                identificador=account,
                etiqueta=request.etiqueta or None,
                permiso_otorgado_por=request.permiso_otorgado_por.strip(),
                permiso_confirmado_en=now,
                declaracion_version=request.declaracion_version,
                categoria=request.categoria,
                redes_destino=destinations,
                importar_desde=now - timedelta(days=request.importar_desde_dias),
                estado=k.SOURCE_ACTIVE,
                errores_seguidos=0,
                created_at=now,
                updated_at=now,
            )
            session.add(row)
            session.flush()
            self._audit(
                session,
                "fuentes.source_registered",
                row.id,
                {
                    "red": red,
                    "cuenta": account,
                    "permiso_otorgado_por": row.permiso_otorgado_por,
                    "declaracion_version": row.declaracion_version,
                    "categoria": row.categoria,
                    "redes_destino": destinations,
                    "importar_desde_dias": request.importar_desde_dias,
                    "sesion": session_ref,
                },
            )
            return row.id

    # ------------------------------------------------------------------ cambios
    def update(
        self,
        fuente_id: int,
        *,
        estado: str | None,
        categoria: str | None,
        redes_destino: Sequence[str] | None,
        session_ref: str | None,
    ) -> None:
        if categoria is not None and categoria not in k.CATEGORIES:
            raise ValidationAppError("Categoría no válida.")
        with write_session(self._factory) as session:
            row = self._visible(session, fuente_id)
            changes: dict[str, object] = {}
            if estado is not None and estado != row.estado:
                if estado == k.SOURCE_PAUSED:
                    row.estado = k.SOURCE_PAUSED
                    row.motivo_pausa = "Pausada por el dueño"
                elif estado == k.SOURCE_ACTIVE:
                    row.estado = k.SOURCE_ACTIVE
                    row.motivo_pausa = None
                    row.errores_seguidos = 0
                else:
                    raise ValidationAppError("Estado no válido.")
                changes["estado"] = estado
            if categoria is not None and categoria != row.categoria:
                row.categoria = categoria
                changes["categoria"] = categoria
            if redes_destino is not None:
                destinations = _destinations(redes_destino)
                if destinations != row.redes_destino:
                    row.redes_destino = destinations
                    changes["redes_destino"] = destinations
            if changes:
                self._audit(
                    session, "fuentes.source_updated", row.id, {**changes, "sesion": session_ref}
                )

    def pause_automatically(self, fuente_id: int, reason: str) -> None:
        with write_session(self._factory) as session:
            row = session.get(FuenteAutorizada, fuente_id)
            if row is None or row.estado != k.SOURCE_ACTIVE:
                return
            row.estado = k.SOURCE_PAUSED
            row.motivo_pausa = reason[:200]
            self._audit(session, "fuentes.source_paused", row.id, {"motivo": reason[:200]})

    # ------------------------------------------------------------------ baja
    def remove(self, fuente_id: int, *, retirar_pendientes: bool, session_ref: str | None) -> int:
        """Baja lógica. Devuelve cuántos trabajos pendientes de aprobación se rechazaron."""
        with write_session(self._factory) as session:
            row = self._visible(session, fuente_id)
            job_ids = FuentesRepository(session).pending_approval_jobs(fuente_id)
            row.estado = k.SOURCE_DELETED
            row.motivo_pausa = "Fuente quitada por el dueño"
            self._audit(
                session,
                "fuentes.source_removed",
                row.id,
                {
                    "retirar_pendientes": retirar_pendientes,
                    "pendientes": len(job_ids),
                    "sesion": session_ref,
                },
            )
        rejected = 0
        if retirar_pendientes:
            manager = self._approvals()
            for job_id in job_ids:
                try:
                    manager.reject(
                        job_id, motivo="Fuente quitada por el dueño", session_ref=session_ref
                    )
                    rejected += 1
                except Exception:
                    logger.warning("Fuentes: no se pudo rechazar un trabajo pendiente")
        return rejected

    # ------------------------------------------------------------------ configuración
    def get_config(self) -> FuentesConfig:
        with self._factory() as session:
            return load_config(session)

    def set_budget(self, usd: float, *, session_ref: str | None) -> tuple[float, float]:
        """Cambia el presupuesto mensual. Devuelve ``(anterior, nuevo)``."""
        now = self._clock.now()
        with write_session(self._factory) as session:
            config = load_config(session)
            previous = config.presupuesto_mensual_usd
            update: dict[str, object] = {"presupuesto_mensual_usd": usd}
            if usd > previous:  # subir el límite levanta la pausa del mes
                update["pausa_presupuesto_mes"] = None
            save_config(session, config.model_copy(update=update), now)
            self._audit(
                session,
                "fuentes.budget_changed",
                None,
                {"anterior_usd": previous, "nuevo_usd": usd, "sesion": session_ref},
            )
            return previous, usd

    # ------------------------------------------------------------------ utilidades
    @staticmethod
    def _visible(session: Session, fuente_id: int) -> FuenteAutorizada:
        row = session.get(FuenteAutorizada, fuente_id)
        if row is None or row.estado == k.SOURCE_DELETED:
            raise NotFoundError("La fuente no existe.")
        return row
