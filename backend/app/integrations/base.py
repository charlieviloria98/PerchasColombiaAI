"""Puerto de publicación (``PublisherPort``) y su vocabulario común.

Los adaptadores reales (Fase 8) y el simulador implementan este Protocol. El motor de
automatización (Fase 2) solo depende de este módulo, nunca de un adaptador concreto.

Clasificación de errores (el motor decide qué hacer según la clase):

* ``TransientPublishError``: falló y se sabe que NO se publicó (p. ej. no hubo conexión).
* ``PermanentPublishError``: la red rechazó la publicación; reintentar no sirve.
* ``RateLimitedError``: la red pide esperar (``retry_after_seconds``); no se publicó.
* ``AmbiguousPublishError``: no se sabe si se publicó (timeout tras enviar, respuesta ilegible).
  El motor NUNCA reintenta a ciegas: primero consulta ``get_status``.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol, runtime_checkable

from app.models.enums import Platform


class PublishError(Exception):
    """Base de los errores de publicación. El mensaje NUNCA debe incluir secretos."""


class TransientPublishError(PublishError):
    """Fallo pasajero; se sabe que no se publicó."""


class PermanentPublishError(PublishError):
    """Fallo definitivo: reintentar no cambiará el resultado."""


class AmbiguousPublishError(PublishError):
    """No se sabe si la publicación llegó a hacerse."""


class RateLimitedError(PublishError):
    """La plataforma pidió esperar antes de volver a intentar."""

    def __init__(
        self, message: str = "Límite de la plataforma", retry_after_seconds: float = 60.0
    ) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class RealPublishingDisabled(PermanentPublishError):  # noqa: N818 (nombre fijado por T-43)
    """Un adaptador real fue invocado con ``modo_real=false`` (T-43)."""


class PublisherUnavailableError(PermanentPublishError):
    """No hay un adaptador conectado para la plataforma."""


class RemoteState(enum.StrEnum):
    """Resultado de consultar a la plataforma si una publicación existe."""

    PUBLICADO = "PUBLICADO"
    NO_PUBLICADO = "NO_PUBLICADO"
    DESCONOCIDO = "DESCONOCIDO"


@dataclass(frozen=True)
class PublishRequest:
    """Lo que se publica en una plataforma (un destino de un post)."""

    idempotency_key: str
    platform: Platform
    post_id: int
    post_target_id: int
    caption: str | None = None
    hashtags: tuple[str, ...] = ()
    media_id: int | None = None
    scheduled_for: datetime | None = None
    container_id: str | None = None


@dataclass(frozen=True)
class PublishResult:
    external_id: str
    simulated: bool
    label: str = ""


@dataclass(frozen=True)
class RemoteStatus:
    state: RemoteState
    external_id: str | None = None
    simulated: bool = False


@dataclass(frozen=True)
class ContainerResult:
    container_id: str
    simulated: bool = False
    extra: dict[str, str] = field(default_factory=dict)


@runtime_checkable
class PublisherPort(Protocol):
    """Puerto de publicación hacia una red social."""

    @property
    def is_simulator(self) -> bool:
        """True solo en el simulador (el motor lo exige mientras ``modo_real`` sea false)."""
        ...

    def create_container(self, request: PublishRequest) -> ContainerResult:
        """Paso previo (p. ej. contenedor de Instagram). No publica nada visible."""
        ...

    def publish(self, request: PublishRequest) -> PublishResult:
        """Publica. Idempotente respecto a ``request.idempotency_key`` si la red lo permite."""
        ...

    def get_status(self, idempotency_key: str, external_id: str | None = None) -> RemoteStatus:
        """Consulta si ya existe una publicación para esa clave (o ese ID externo)."""
        ...
