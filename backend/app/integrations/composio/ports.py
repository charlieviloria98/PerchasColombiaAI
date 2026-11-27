"""Puertos del publicador de Composio (inversión de dependencias)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

from app.integrations.base import PublishRequest
from app.models.enums import Platform


@dataclass(frozen=True)
class PublishMedia:
    """Archivo YA ADAPTADO por el procesador multimedia (``AdaptationResult.output_path``)."""

    path: Path
    mime_type: str
    kind: Literal["image", "video"]
    #: Video vertical que debe salir como Reel.
    reel: bool = False


class PublishMediaPort(Protocol):
    """Entrega el archivo adaptado de una publicación aprobada.

    Cómo conectarlo: ver ``docs/integracion-composio.md``. La implementación toma el
    ``AdaptationResult`` de ``request.media_id`` para la red (``AdaptationResult.ok``) y
    devuelve su ``output_path`` y ``mime_type``.
    """

    def resolve(self, request: PublishRequest) -> PublishMedia: ...


class AccountAlertPort(Protocol):
    """Avisos al dueño y pausas ante problemas de cuenta, saldo o herramienta."""

    def account_disconnected(self, platform: Platform) -> None: ...

    def balance_exhausted(self, platform: Platform) -> None: ...

    def tool_obsolete(self, platform: Platform, tool: str) -> None: ...

    def owner_attention(self, platform: Platform, title: str, message: str) -> None: ...
