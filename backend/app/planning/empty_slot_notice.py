"""Aviso en el panel cuando una franja del planificador queda vacía.

El planificador solo dejaba constancia en la auditoría (``planner.no_content`` /
``planner.exhausted``) y en el log; el dueño no se enteraba. ``EmptySlotNotifier`` crea UNA
notificación por franja (aunque se vuelva a intentar la misma franja o el dueño la marque como
leída) con el motivo más probable, en este orden:

1. Google desconectado o con el permiso caducado (no hay de dónde sacar los archivos).
2. Sin archivos elegibles en el inventario de Drive.
3. Todas las categorías con peso 0 en «Prioridades y reglas».
4. Otro motivo de las reglas (uso reciente, reglas del administrador) o, si se probaron archivos,
   que ninguno pudo prepararse para ninguna red.

Nunca lanza: un fallo al avisar se registra y la planificación sigue igual.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Literal
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.automation.db import write_session
from app.core.clock import Clock
from app.core.config import TIMEZONE
from app.models.ai_analytics import Notification
from app.models.enums import NotificationLevel
from app.planning.domain import SlotInput
from app.services.notification_service import create_notification

logger = logging.getLogger(__name__)

EMPTY_SLOT_ENTITY = "planificador_franja"
EMPTY_SLOT_TITLE = "Una franja quedó sin publicación"

#: ``sin_contenido``: ninguna regla dejó archivo; ``sin_red_viable``: se agotaron los candidatos.
EmptySlotKind = Literal["sin_contenido", "sin_red_viable"]
EmptySlotHook = Callable[[SlotInput, EmptySlotKind], None]

MOTIVO_GOOGLE = (
    "Se perdió la conexión con Google, así que Perchas no pudo tomar fotos ni videos de "
    "Drive. Entre a Conexiones y pulse «Volver a conectar con Google»."
)
MOTIVO_SIN_ARCHIVOS = (
    "Perchas no encontró fotos ni videos para publicar. Entre a Explorador de Drive y "
    "revise dos cosas: que las fotos y videos estén dentro de las carpetas de cada categoría y "
    "que la lista de Drive esté actualizada (sincronice si hace falta)."
)
MOTIVO_PESOS_CERO = (
    "Todas las categorías que tienen fotos o videos están puestas en 0 (no publicar) en "
    "Prioridades y reglas. Suba el valor de al menos una categoría."
)
MOTIVO_REGLAS = (
    "Las reglas no dejaron ninguna foto o video disponible (por ejemplo, todos se usaron hace "
    "poco o una regla del administrador los excluye). Revise Prioridades y reglas."
)
MOTIVO_SIN_RED = (
    "Perchas probó con varias fotos o videos, pero no logró dejar ninguno listo para las "
    "redes (falló la descarga, el ajuste del archivo o el texto). En Historial puede ver qué "
    "pasó en cada intento."
)


def _all_candidate_weights_zero(ctx: SlotInput) -> bool:
    slugs = {c.category_slug or "" for c in ctx.candidates}
    return bool(slugs) and all(float(ctx.weights.get(s, 0.0)) <= 0 for s in slugs)


def diagnose_empty_slot(
    ctx: SlotInput, kind: EmptySlotKind, *, google_needs_reconnect: bool
) -> str:
    """Motivo más probable (texto para el dueño) de que la franja quedara vacía."""
    if google_needs_reconnect:
        return MOTIVO_GOOGLE
    if kind == "sin_red_viable":
        return MOTIVO_SIN_RED
    if not ctx.candidates:
        return MOTIVO_SIN_ARCHIVOS
    if _all_candidate_weights_zero(ctx):
        return MOTIVO_PESOS_CERO
    return MOTIVO_REGLAS


def create_notification_once_ever(
    session: Session,
    clock: Clock,
    *,
    level: NotificationLevel,
    title: str,
    message: str,
    entity_type: str,
    entity_id: str,
) -> Notification | None:
    """Crea el aviso solo si NUNCA hubo uno para esa entidad (leído o no); commit del llamador."""
    existing = session.scalars(
        select(Notification.id).where(
            Notification.entity_type == entity_type, Notification.entity_id == entity_id
        )
    ).first()
    if existing is not None:
        return None
    return create_notification(
        session,
        clock,
        level=level,
        title=title,
        message=message,
        entity_type=entity_type,
        entity_id=entity_id,
    )


class EmptySlotNotifier:
    """Gancho ``on_empty_slot`` del planificador: un aviso por franja vacía con su motivo."""

    def __init__(
        self,
        factory: sessionmaker[Session],
        clock: Clock,
        *,
        google_needs_reconnect: Callable[[], bool] = lambda: False,
        timezone: str = TIMEZONE,
    ) -> None:
        self._factory = factory
        self._clock = clock
        self._google_needs_reconnect = google_needs_reconnect
        self._tz = ZoneInfo(timezone)

    def __call__(self, ctx: SlotInput, kind: EmptySlotKind) -> None:
        try:
            self._notify(ctx, kind)
        except Exception:
            logger.exception("No se pudo crear el aviso de franja vacía")

    def _google_down(self) -> bool:
        try:
            return bool(self._google_needs_reconnect())
        except Exception:
            logger.warning(
                "No se pudo consultar el estado de Google para el aviso de franja", exc_info=True
            )
            return False

    def _notify(self, ctx: SlotInput, kind: EmptySlotKind) -> None:
        motivo = diagnose_empty_slot(ctx, kind, google_needs_reconnect=self._google_down())
        when = ctx.slot.astimezone(self._tz).strftime("%d/%m/%Y a las %H:%M")
        message = f"La franja del {when} quedó sin publicación. Motivo más probable: {motivo}"
        with write_session(self._factory) as session:  # comprobar y crear, sin carreras
            create_notification_once_ever(
                session,
                self._clock,
                level=NotificationLevel.ADVERTENCIA,
                title=EMPTY_SLOT_TITLE,
                message=message,
                entity_type=EMPTY_SLOT_ENTITY,
                entity_id=ctx.slot_key,
            )
