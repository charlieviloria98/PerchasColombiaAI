"""Puertos del planificador (inyectables; en pruebas se usan simuladores)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

from sqlalchemy.orm import Session

from app.ai.models import AuthorizedFacts, CopyContext
from app.ai.service import CopyOutcome
from app.automation.queue import JobSnapshot
from app.media.results import AdaptationResult


class MediaSourcePort(Protocol):
    """Entrega una copia LOCAL de un archivo del inventario (la implementa Drive, Fase 3)."""

    def fetch(self, drive_file_id: str) -> Path | None:
        """Ruta local de lectura, o ``None`` si el archivo no está disponible."""
        ...


class NullMediaSource:
    """Sin descargador conectado: ninguna red puede prepararse (se omite con motivo)."""

    def fetch(self, drive_file_id: str) -> Path | None:
        return None


class MediaAdapterPort(Protocol):
    """Lo que el planificador necesita del procesador multimedia (``MediaAdapter`` lo cumple)."""

    def adapt(
        self, source: Path, profile: str, *, original_name: str | None = None
    ) -> AdaptationResult: ...


class CopyPort(Protocol):
    """Lo que el planificador necesita del motor de IA (``CopyService`` lo cumple)."""

    def generate(self, context: CopyContext) -> CopyOutcome: ...


CopyFactory = Callable[[Session], CopyPort]
FactsProvider = Callable[[], AuthorizedFacts]


class JobEnqueuer(Protocol):
    """Subconjunto de ``JobQueue`` que usa el planificador."""

    def enqueue(
        self,
        *,
        idempotency_key: str,
        run_at: datetime,
        post_target_id: int | None = None,
        payload: dict[str, Any] | None = None,
    ) -> tuple[JobSnapshot, bool]: ...


def no_facts() -> AuthorizedFacts:
    """Sin datos autorizados: ninguna cifra se acepta (valor seguro por defecto)."""
    return AuthorizedFacts()
