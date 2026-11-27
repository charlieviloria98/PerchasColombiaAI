"""``ApprovalRuntime`` (``app.state.approvals``) y sus dependencias de FastAPI."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Annotated

from fastapi import Depends, Request

from app.approvals.ports import (
    AdaptedMediaPort,
    AssistedPackagePort,
    ConfirmationVerifier,
    NullAdaptedMedia,
    NullAssistedPackagePort,
)
from app.core.session import SessionStore
from app.planning.ports import FactsProvider


@dataclass
class ApprovalRuntime:
    """Puertos que se enchufan desde fuera. Todos tienen un valor seguro por defecto."""

    media: AdaptedMediaPort = field(default_factory=NullAdaptedMedia)
    packages: AssistedPackagePort = field(default_factory=NullAssistedPackagePort)
    #: ``None`` hasta que exista F7-04: sin verificador no se puede desactivar la aprobación.
    confirmation: ConfirmationVerifier | None = None
    #: ``None`` => se usa el de la Fase 6 (``app.state.planning``) o, si no, ninguno.
    facts_provider: FactsProvider | None = None


def get_runtime(request: Request) -> ApprovalRuntime:
    runtime: ApprovalRuntime = request.app.state.approvals
    return runtime


def get_session_ref(request: Request) -> str | None:
    session_id: str | None = getattr(request.state, "session_id", None)
    return SessionStore.public_id(session_id) if session_id else None


def get_audit_key(request: Request) -> bytes | None:
    key: bytes | None = getattr(request.app.state, "audit_key", None)
    return key


RuntimeDep = Annotated[ApprovalRuntime, Depends(get_runtime)]
SessionRefDep = Annotated[str | None, Depends(get_session_ref)]
AuditKeyDep = Annotated[bytes | None, Depends(get_audit_key)]
