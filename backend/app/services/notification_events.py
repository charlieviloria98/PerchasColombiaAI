"""Eventos de notificación de las fases y preferencias del dueño (RF-23, F9-06).

``create_notification`` (ya existente) sigue siendo la forma básica. Este módulo añade:

* un CATÁLOGO de eventos con su texto en español (``emit``), sin duplicados por entidad;
* las preferencias ``{errores, presupuesto, resumen_semanal}`` (``/api/settings/notifications``);
* ``scan_events``: revisa el estado de la BD y notifica lo que haya pasado sin avisar
  (publicaciones fallidas u omitidas, cuentas desconectadas o caducadas).

Los eventos de SEGURIDAD y los que exigen una decisión del dueño (aprobación, documento maestro,
respaldo) se envían siempre: ninguna preferencia los apaga.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Final

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import Clock
from app.models.ai_analytics import Notification
from app.models.config_models import PlatformAccount, Setting
from app.models.enums import AccountStatus, NotificationLevel, PublishStatus
from app.models.publishing import PostTarget
from app.services.notification_service import create_notification

PREFS_KEY: Final[str] = "notificaciones"
PREF_FIELDS: Final[tuple[str, ...]] = ("errores", "presupuesto", "resumen_semanal")
DEFAULT_PREFS: Final[dict[str, bool]] = {name: True for name in PREF_FIELDS}
EVENT_PREFIX: Final[str] = "evento:"
SCAN_WINDOW: Final[timedelta] = timedelta(days=2)


@dataclass(frozen=True)
class EventSpec:
    level: NotificationLevel
    title: str
    message: str
    #: preferencia que lo controla; ``None`` = se envía siempre
    pref: str | None


EVENTS: Final[dict[str, EventSpec]] = {
    "publicacion_fallida": EventSpec(
        NotificationLevel.ERROR,
        "Una publicación falló",
        "La publicación no salió. Revise Errores en el panel; puede reintentarla.",
        "errores",
    ),
    "publicacion_omitida": EventSpec(
        NotificationLevel.ADVERTENCIA,
        "Una publicación se omitió",
        "La publicación se omitió y no se publicó. Revise el motivo en el panel.",
        "errores",
    ),
    "publicacion_incierta": EventSpec(
        NotificationLevel.ADVERTENCIA,
        "No se sabe si una publicación salió",
        "La red no confirmó la publicación. Compruebe en la red antes de reintentar.",
        "errores",
    ),
    "aprobacion_pendiente": EventSpec(
        NotificationLevel.INFO,
        "Hay una publicación esperando su aprobación",
        "Apruebe, rechace o edite el texto antes de la hora programada.",
        None,
    ),
    "aprobacion_caducada": EventSpec(
        NotificationLevel.ADVERTENCIA,
        "Una aprobación caducó",
        "La publicación no se aprobó a tiempo y se omitió. Nunca se publica sin aprobación.",
        None,
    ),
    "cuenta_desconectada": EventSpec(
        NotificationLevel.ERROR,
        "Una cuenta de red está desconectada",
        "Reconecte la cuenta desde Redes para que las publicaciones puedan salir.",
        "errores",
    ),
    "tope_ia": EventSpec(
        NotificationLevel.ADVERTENCIA,
        "Se alcanzó el tope de gasto de la IA",
        "No se generarán textos nuevos hasta que se renueve el tope. Lo ya validado sigue.",
        "presupuesto",
    ),
    "presupuesto_publicidad": EventSpec(
        NotificationLevel.ADVERTENCIA,
        "El presupuesto semanal de publicidad se agotó",
        "El gasto registrado alcanzó el tope semanal. La IA no propondrá más gasto.",
        "presupuesto",
    ),
    "documento_maestro_pendiente": EventSpec(
        NotificationLevel.ADVERTENCIA,
        "Hay cambios sensibles en el documento maestro",
        "Revise y apruebe los cambios de precios, promociones o contacto antes de usarlos.",
        None,
    ),
    "respaldo_completado": EventSpec(
        NotificationLevel.INFO,
        "Respaldo creado",
        "El respaldo cifrado quedó guardado. Conserve su frase de paso: sin ella no se recupera.",
        None,
    ),
    "respaldo_fallido": EventSpec(
        NotificationLevel.ERROR,
        "No se pudo crear el respaldo",
        "El respaldo no se completó. Revise la carpeta de destino e inténtelo de nuevo.",
        None,
    ),
    "respaldo_restaurado": EventSpec(
        NotificationLevel.CRITICA,
        "Respaldo restaurado: la automatización está en pausa",
        "Reconecte las cuentas (los secretos no viajan en los respaldos) y revise todo antes "
        "de reanudar.",
        None,
    ),
    "resumen_semanal": EventSpec(
        NotificationLevel.INFO,
        "Ya está el informe semanal",
        "El informe de la semana está disponible en Informes.",
        "resumen_semanal",
    ),
    # --- Seguridad (F9-06): siempre se envían -------------------------------------------------
    "cadena_auditoria_rota": EventSpec(
        NotificationLevel.CRITICA,
        "El historial de auditoría fue alterado",
        "Se detectó una ruptura en la cadena de auditoría. La automatización quedó en pausa.",
        None,
    ),
    "disyuntor_activado": EventSpec(
        NotificationLevel.CRITICA,
        "Se activó el disyuntor de publicación",
        "Hubo demasiados fallos o intentos seguidos. Revise antes de reanudar.",
        None,
    ),
    "pausa_automatica": EventSpec(
        NotificationLevel.CRITICA,
        "La automatización se pausó sola",
        "El sistema pausó las publicaciones por seguridad. Revise el motivo y reanude.",
        None,
    ),
    "token_caducado": EventSpec(
        NotificationLevel.ERROR,
        "Un permiso de acceso caducó o fue revocado",
        "Vuelva a conectar la cuenta para continuar.",
        None,
    ),
    "validador_rechazos": EventSpec(
        NotificationLevel.CRITICA,
        "El validador rechazó varios textos seguidos",
        "Se pausó la automatización hasta que lo revise.",
        None,
    ),
}


def get_prefs(session: Session) -> dict[str, bool]:
    row = session.get(Setting, PREFS_KEY)
    raw = row.value if row is not None else None
    prefs = dict(DEFAULT_PREFS)
    if isinstance(raw, dict):
        for name in PREF_FIELDS:
            if isinstance(raw.get(name), bool):
                prefs[name] = raw[name]
    return prefs


def set_prefs(session: Session, values: dict[str, bool]) -> dict[str, bool]:
    prefs = get_prefs(session)
    prefs.update({k: v for k, v in values.items() if k in PREF_FIELDS})
    row = session.get(Setting, PREFS_KEY)
    if row is None:
        session.add(
            Setting(key=PREFS_KEY, value=prefs, description="Preferencias de notificaciones")
        )
    else:
        row.value = prefs
    session.flush()
    return prefs


def emit(
    session: Session,
    clock: Clock,
    kind: str,
    *,
    entity_type: str | None = None,
    entity_id: str | None = None,
    detail: str | None = None,
    dedupe: bool = True,
) -> Notification | None:
    """Crea la notificación del evento ``kind`` (el llamador hace commit).

    Devuelve ``None`` si la preferencia del dueño la apaga o si ya existe una igual para la
    misma entidad (``dedupe``). El texto pasa por el filtro de redacción (F9-06).
    """
    spec = EVENTS[kind]
    if spec.pref is not None and not get_prefs(session).get(spec.pref, True):
        return None
    type_key = (
        f"{EVENT_PREFIX}{kind}" if entity_type is None else f"{EVENT_PREFIX}{kind}:{entity_type}"
    )
    if dedupe and entity_id is not None:
        exists = session.scalar(
            select(Notification.id).where(
                Notification.entity_type == type_key, Notification.entity_id == entity_id
            )
        )
        if exists is not None:
            return None
    message = spec.message if not detail else f"{spec.message} {detail}"
    return create_notification(
        session,
        clock,
        level=spec.level,
        title=spec.title,
        message=message,
        entity_type=type_key,
        entity_id=entity_id,
    )


def scan_events(session: Session, clock: Clock) -> int:
    """Notifica lo reciente que aún no se avisó. Idempotente. Devuelve cuántas creó."""
    created = 0
    since = clock.now() - SCAN_WINDOW
    targets: list[tuple[PublishStatus, str]] = [
        (PublishStatus.FALLIDO, "publicacion_fallida"),
        (PublishStatus.OMITIDO, "publicacion_omitida"),
    ]
    for status, kind in targets:
        rows = session.scalars(
            select(PostTarget).where(PostTarget.status == status, PostTarget.updated_at >= since)
        )
        for target in rows:
            detail = f"Red: {target.platform.value.lower()}."
            if emit(
                session,
                clock,
                kind,
                entity_type="post_targets",
                entity_id=str(target.id),
                detail=detail,
            ):
                created += 1
    accounts = session.scalars(
        select(PlatformAccount).where(
            PlatformAccount.status.in_([AccountStatus.EXPIRADA, AccountStatus.ERROR]),
            PlatformAccount.is_simulator.is_(False),
        )
    )
    for account in accounts:
        # una por cuenta y por estado: si se reconecta y vuelve a caer, se avisa de nuevo
        stamp = f"{account.id}:{account.status.value}:{account.updated_at:%Y%m%d}"
        detail = f"Red: {account.platform.value.lower()}."
        if emit(
            session,
            clock,
            "cuenta_desconectada",
            entity_type="platform_accounts",
            entity_id=stamp,
            detail=detail,
        ):
            created += 1
    return created
