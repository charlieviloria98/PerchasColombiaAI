"""Aviso en el panel cuando Google requiere reconexión (token caducado, revocado o cuenta distinta).

``GoogleAuth.mark_reauth`` ya avisa UNA vez al detectar ``invalid_grant``; pero si el dueño marca
ese aviso como leído, o si la reconexión la pidió otro camino (p. ej. el cambio de cuenta), el
panel se queda callado mientras no se publica desde Drive ni se guardan piezas de Fuentes. Este
módulo lo recuerda desde el mantenimiento periódico, sin llenar el panel:

* nunca hay dos avisos de reconexión SIN LEER a la vez (incluido el de ``mark_reauth``);
* como mucho, uno nuevo cada 24 horas.
"""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.clock import Clock
from app.integrations.google.oauth import REAUTH_ENTITY, GoogleAuth
from app.models.ai_analytics import Notification
from app.models.enums import NotificationLevel
from app.services.notification_service import create_notification

GOOGLE_REAUTH_NOTICE_TITLE = "Vuelva a conectar Google"
GOOGLE_REAUTH_NOTICE_MESSAGE = (
    "Se perdió la conexión con Google (el permiso venció o fue retirado). Mientras no la vuelva "
    "a conectar, Perchas no puede usar las fotos y videos de Drive ni guardar lo que traen las "
    "Fuentes autorizadas. Entre a Conexiones y, en la tarjeta «Google Drive y Calendar», pulse "
    "«Volver a conectar con Google»."
)
#: Entidad de la notificación: la misma que usa ``mark_reauth`` (comparten la deduplicación).
GOOGLE_REAUTH_NOTICE_ENTITY = REAUTH_ENTITY
NOTICE_INTERVAL = timedelta(days=1)


def google_needs_reconnect(auth: GoogleAuth) -> bool:
    """``True`` si la conexión con Google quedó marcada para volver a conectar."""
    return bool(auth.connection().get("requiere_reconexion"))


def ensure_google_reauth_notice(session: Session, clock: Clock) -> Notification | None:
    """Crea el aviso de reconexión salvo que ya haya uno sin leer o uno de las últimas 24 h.

    El llamador hace commit. Devuelve ``None`` si no hizo falta crear nada.
    """
    since = clock.now() - NOTICE_INTERVAL
    existing = session.scalars(
        select(Notification.id).where(
            Notification.entity_type == GOOGLE_REAUTH_NOTICE_ENTITY,
            or_(Notification.read_at.is_(None), Notification.created_at >= since),
        )
    ).first()
    if existing is not None:
        return None
    return create_notification(
        session,
        clock,
        level=NotificationLevel.CRITICA,
        title=GOOGLE_REAUTH_NOTICE_TITLE,
        message=GOOGLE_REAUTH_NOTICE_MESSAGE,
        entity_type=GOOGLE_REAUTH_NOTICE_ENTITY,
        entity_id="drive",
    )


def notify_if_google_needs_reconnect(
    auth: GoogleAuth, session_factory: sessionmaker[Session], clock: Clock
) -> bool:
    """Paso del mantenimiento: si Google requiere reconexión, deja el aviso (deduplicado).

    Devuelve ``True`` si creó un aviso nuevo.
    """
    if not google_needs_reconnect(auth):
        return False
    with session_factory() as session:
        created = ensure_google_reauth_notice(session, clock)
        session.commit()
    return created is not None
