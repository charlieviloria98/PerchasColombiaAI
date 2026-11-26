"""``SimulatorPublisher``: implementa ``PublisherPort`` sin red y marca TODO como simulado.

Sirve para el modo simulador (``modo_real=false``) y para las pruebas: permite inyectar fallos
(timeout antes o después de publicar, rate limit, error permanente, transitorio, caída del
proceso) y lleva la cuenta de las publicaciones "remotas" para comprobar que NUNCA hay
doble publicación.
"""

from __future__ import annotations

import enum
import threading
from collections import deque
from dataclasses import dataclass
from datetime import datetime

from app.core.clock import Clock, SystemClock
from app.integrations.base import (
    AmbiguousPublishError,
    ContainerResult,
    PermanentPublishError,
    PublishRequest,
    PublishResult,
    RateLimitedError,
    RemoteState,
    RemoteStatus,
    TransientPublishError,
)
from app.models.enums import Platform

LABEL = "SIMULADOR"


class SimulatedProcessKill(BaseException):
    """Simula que el proceso muere en ese punto (no es una ``Exception`` a propósito)."""


class SimFault(enum.StrEnum):
    TIMEOUT_AFTER_PUBLISH = "TIMEOUT_AFTER_PUBLISH"  # se publicó, pero la respuesta se perdió
    TIMEOUT_BEFORE_PUBLISH = "TIMEOUT_BEFORE_PUBLISH"  # no se publicó, y tampoco se sabe
    AMBIGUOUS_RESPONSE = "AMBIGUOUS_RESPONSE"  # respuesta ilegible; no se publicó
    RATE_LIMIT = "RATE_LIMIT"
    PERMANENT = "PERMANENT"
    TRANSIENT = "TRANSIENT"
    KILL_AFTER_PUBLISH = "KILL_AFTER_PUBLISH"  # el proceso muere tras publicar
    KILL_BEFORE_PUBLISH = "KILL_BEFORE_PUBLISH"  # el proceso muere antes de publicar
    STATUS_UNKNOWN = "STATUS_UNKNOWN"  # get_status responde DESCONOCIDO
    STATUS_ERROR = "STATUS_ERROR"  # get_status falla


@dataclass(frozen=True)
class _Planned:
    fault: SimFault
    retry_after: float = 60.0


@dataclass(frozen=True)
class RemotePost:
    external_id: str
    platform: Platform
    idempotency_key: str
    published_at: datetime
    caption: str | None


class SimulatorPublisher:
    """Publicador simulado. Seguro entre hilos; sin ninguna dependencia de red."""

    is_simulator = True

    def __init__(self, clock: Clock | None = None) -> None:
        self._clock: Clock = clock or SystemClock()
        self._lock = threading.RLock()
        self._remote: dict[str, RemotePost] = {}
        self._publish_faults: deque[_Planned] = deque()
        self._container_faults: deque[_Planned] = deque()
        self._status_faults: deque[_Planned] = deque()
        self.publish_calls = 0
        self.container_calls = 0
        self.status_calls = 0
        self._seq = 0

    # ----------------------------------------------------------- inyección de fallos
    def inject_publish_fault(
        self, fault: SimFault, *, times: int = 1, retry_after: float = 60.0
    ) -> None:
        with self._lock:
            for _ in range(times):
                self._publish_faults.append(_Planned(fault, retry_after))

    def inject_container_fault(self, fault: SimFault, *, times: int = 1) -> None:
        with self._lock:
            for _ in range(times):
                self._container_faults.append(_Planned(fault))

    def inject_status_fault(self, fault: SimFault, *, times: int = 1) -> None:
        with self._lock:
            for _ in range(times):
                self._status_faults.append(_Planned(fault))

    # ----------------------------------------------------------- estado "remoto"
    @property
    def remote_posts(self) -> list[RemotePost]:
        with self._lock:
            return list(self._remote.values())

    def remote_count(self, platform: Platform | None = None) -> int:
        with self._lock:
            return sum(1 for p in self._remote.values() if platform in (None, p.platform))

    def seed_remote(self, request: PublishRequest) -> str:
        """Pruebas: deja una publicación ya hecha en la "red" (sin pasar por el motor)."""
        with self._lock:
            return self._do_publish(request).external_id

    # ----------------------------------------------------------- PublisherPort
    def create_container(self, request: PublishRequest) -> ContainerResult:
        with self._lock:
            self.container_calls += 1
            planned = self._container_faults.popleft() if self._container_faults else None
        if planned is not None and planned.fault in (
            SimFault.KILL_BEFORE_PUBLISH,
            SimFault.KILL_AFTER_PUBLISH,
        ):
            raise SimulatedProcessKill
        if planned is not None:
            self._raise_for(planned)
        return ContainerResult(container_id=f"SIM-C-{request.idempotency_key[:16]}", simulated=True)

    def publish(self, request: PublishRequest) -> PublishResult:
        with self._lock:
            self.publish_calls += 1
            planned = self._publish_faults.popleft() if self._publish_faults else None
            if planned is not None:
                self._apply_publish_fault(planned, request)
            return self._do_publish(request)

    def get_status(self, idempotency_key: str, external_id: str | None = None) -> RemoteStatus:
        with self._lock:
            self.status_calls += 1
            planned = self._status_faults.popleft() if self._status_faults else None
            if planned is not None:
                if planned.fault is SimFault.STATUS_UNKNOWN:
                    return RemoteStatus(RemoteState.DESCONOCIDO, None, simulated=True)
                if planned.fault is SimFault.STATUS_ERROR:
                    raise TransientPublishError("El simulador no pudo consultar el estado")
            found = self._remote.get(idempotency_key)
            if found is None and external_id is not None:
                found = next(
                    (p for p in self._remote.values() if p.external_id == external_id), None
                )
            if found is None:
                return RemoteStatus(RemoteState.NO_PUBLICADO, None, simulated=True)
            return RemoteStatus(RemoteState.PUBLICADO, found.external_id, simulated=True)

    # ----------------------------------------------------------- interno
    def _do_publish(self, request: PublishRequest) -> PublishResult:
        existing = self._remote.get(request.idempotency_key)
        if existing is not None:  # idempotente: misma clave, misma publicación
            return PublishResult(existing.external_id, simulated=True, label=LABEL)
        self._seq += 1
        external_id = f"SIM-{request.platform.value[:2]}-{self._seq:06d}"
        self._remote[request.idempotency_key] = RemotePost(
            external_id=external_id,
            platform=request.platform,
            idempotency_key=request.idempotency_key,
            published_at=self._clock.now(),
            caption=request.caption,
        )
        return PublishResult(external_id, simulated=True, label=LABEL)

    def _apply_publish_fault(self, planned: _Planned, request: PublishRequest) -> None:
        fault = planned.fault
        if fault is SimFault.TIMEOUT_AFTER_PUBLISH:
            self._do_publish(request)
            raise AmbiguousPublishError("Tiempo de espera agotado tras enviar (simulado)")
        if fault is SimFault.KILL_AFTER_PUBLISH:
            self._do_publish(request)
            raise SimulatedProcessKill
        if fault is SimFault.KILL_BEFORE_PUBLISH:
            raise SimulatedProcessKill
        self._raise_for(planned)

    @staticmethod
    def _raise_for(planned: _Planned) -> None:
        fault = planned.fault
        if fault in (SimFault.TIMEOUT_BEFORE_PUBLISH, SimFault.AMBIGUOUS_RESPONSE):
            raise AmbiguousPublishError("Respuesta ambigua de la plataforma (simulada)")
        if fault is SimFault.RATE_LIMIT:
            raise RateLimitedError("Límite de la plataforma (simulado)", planned.retry_after)
        if fault is SimFault.PERMANENT:
            raise PermanentPublishError("La plataforma rechazó la publicación (simulado)")
        if fault is SimFault.TRANSIENT:
            raise TransientPublishError("Falla pasajera de conexión (simulada)")
