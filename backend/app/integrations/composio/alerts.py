"""Avisos al dueño (notificaciones del panel) y pausa de la red afectada.

* 401/403/422 -> la red se pausa y el aviso dice «Vuelva a conectar X en Composio».
* 402 -> la red se pausa (no se puede publicar sin saldo).
* 410 -> la red se pausa hasta actualizar la versión de la herramienta.
Los textos no incluyen la clave ni respuestas crudas de Composio.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from app.models.enums import NotificationLevel, Platform
from app.services.notification_service import create_notification

if TYPE_CHECKING:
    from app.integrations.composio.runtime import ComposioRuntime

logger = logging.getLogger(__name__)

NAMES = {
    Platform.FACEBOOK: "Facebook",
    Platform.INSTAGRAM: "Instagram",
    Platform.TIKTOK: "TikTok",
    Platform.WHATSAPP: "WhatsApp",
}


class DbAccountAlerts:
    def __init__(self, runtime: ComposioRuntime) -> None:
        self._rt = runtime

    def _notify(
        self, level: NotificationLevel, title: str, message: str, platform: Platform
    ) -> None:
        try:
            with self._rt.session_factory() as session:
                create_notification(
                    session,
                    self._rt.clock,
                    level=level,
                    title=title,
                    message=message,
                    entity_type="composio",
                    entity_id=platform.value,
                )
                session.commit()
        except Exception:
            logger.exception("Composio: no se pudo crear la notificación")

    def _pause(self, platform: Platform, reason: str) -> None:
        pause = self._rt.pause_platform
        if pause is None:
            return
        try:
            pause(platform, reason)
        except Exception:
            logger.exception("Composio: no se pudo pausar la red %s", platform.value)

    def _audit(self, action: str, platform: Platform, extra: dict[str, str] | None = None) -> None:
        try:
            self._rt.audit(
                actor="sistema",
                action=action,
                entity_type="composio",
                entity_id=platform.value,
                payload=extra or {},
            )
        except Exception:
            logger.exception("Composio: no se pudo auditar %s", action)

    def account_disconnected(self, platform: Platform) -> None:
        name = NAMES[platform]
        reason = f"Vuelva a conectar {name} en Composio"
        self._rt.settings.mark_disconnected(platform, reason)
        self._pause(platform, reason)
        self._notify(
            NotificationLevel.CRITICA,
            reason,
            f"Composio rechazó la cuenta de {name}. La publicación en {name} quedó en pausa. "
            "Entre a Composio, vuelva a conectar la cuenta y reanude desde el panel.",
            platform,
        )
        self._audit("composio.account_disconnected", platform)

    def balance_exhausted(self, platform: Platform) -> None:
        name = NAMES[platform]
        reason = "Se agotó el saldo o el plan de Composio"
        self._pause(platform, reason)
        self._notify(
            NotificationLevel.CRITICA,
            reason,
            f"No se puede publicar en {name} hasta que revise su plan en Composio. "
            "La publicación quedó en pausa.",
            platform,
        )
        self._audit("composio.balance_exhausted", platform)

    def tool_obsolete(self, platform: Platform, tool: str) -> None:
        name = NAMES[platform]
        reason = f"Una herramienta de Composio para {name} quedó obsoleta"
        self._pause(platform, reason)
        self._notify(
            NotificationLevel.ERROR,
            reason,
            "Composio retiró una herramienta usada para publicar. La publicación quedó en pausa "
            "hasta actualizar la integración.",
            platform,
        )
        self._audit("composio.tool_obsolete", platform, {"herramienta": tool})

    def owner_attention(self, platform: Platform, title: str, message: str) -> None:
        self._notify(NotificationLevel.ADVERTENCIA, title, message, platform)
        self._audit("composio.owner_notified", platform)
