"""Enchufe de la aprobación por publicación (ADR-021) en ``create_app``.

Como ``install_planning``: una sola llamada después de crear ``app.state.automation``::

    from app.approvals.wiring import install_approvals
    install_approvals(app)

El motor ya aplica la puerta de aprobación por sí mismo (cola, worker, recuperación); esto solo
registra el router de ``/api/approvals`` y deja los puertos en ``app.state.approvals``.
"""

from __future__ import annotations

from fastapi import FastAPI

from app.api import approvals
from app.approvals.runtime import ApprovalRuntime


def install_approvals(app: FastAPI, runtime: ApprovalRuntime | None = None) -> ApprovalRuntime:
    runtime = runtime or ApprovalRuntime()
    app.state.approvals = runtime
    app.include_router(approvals.router)
    return runtime
