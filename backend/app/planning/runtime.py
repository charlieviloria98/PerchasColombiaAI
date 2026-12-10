"""Dependencias compartidas de los controladores de la Fase 6 (``app.state.planning``)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated

from fastapi import Depends, Request

from app.core.session import SessionStore
from app.media.results import AdaptationResult, AdaptStatus
from app.planning.ports import (
    FactsProvider,
    MediaAdapterPort,
    MediaSourcePort,
    NullMediaSource,
    no_facts,
)
from app.services.campaign_folders import CampaignFolderPort, NullCampaignFolderPort


class UnconfiguredAdapter:
    """Sin procesador multimedia conectado: ningún archivo se puede preparar (omisión segura)."""

    def adapt(
        self, source: Path, profile: str, *, original_name: str | None = None
    ) -> AdaptationResult:
        return AdaptationResult(
            status=AdaptStatus.NOT_ADAPTABLE,
            profile_key=profile,
            reason="El procesador multimedia no está conectado.",
            reason_code="procesador_no_conectado",
        )


@dataclass
class PlanningRuntime:
    """Puertos que se enchufan desde fuera (Drive, procesador multimedia, datos autorizados)."""

    folders: CampaignFolderPort = field(default_factory=NullCampaignFolderPort)
    media_source: MediaSourcePort = field(default_factory=NullMediaSource)
    adapter: MediaAdapterPort = field(default_factory=UnconfiguredAdapter)
    facts_provider: FactsProvider = no_facts
    #: ``True`` si Google pide reconexión; lo usa el aviso de franja vacía (por omisión, no).
    google_needs_reconnect: Callable[[], bool] = lambda: False


def get_runtime(request: Request) -> PlanningRuntime:
    runtime: PlanningRuntime = request.app.state.planning
    return runtime


def get_session_ref(request: Request) -> str | None:
    session_id: str | None = getattr(request.state, "session_id", None)
    return SessionStore.public_id(session_id) if session_id else None


def get_audit_key(request: Request) -> bytes | None:
    key: bytes | None = getattr(request.app.state, "audit_key", None)
    return key


RuntimeDep = Annotated[PlanningRuntime, Depends(get_runtime)]
SessionRefDep = Annotated[str | None, Depends(get_session_ref)]
AuditKeyDep = Annotated[bytes | None, Depends(get_audit_key)]
