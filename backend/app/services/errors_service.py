"""Lista y gestión de errores operativos para el panel."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.clock import to_local
from app.core.errors import NotFoundError
from app.models.audit import ErrorLog
from app.models.enums import PublishStatus as S
from app.models.publishing import Job
from app.schemas.automation import ErrorItem, ErrorPage
from app.services.error_log_service import GRAVEDADES

DEFAULT_HACER = "Si el problema se repite, revise la conexión y la configuración."


class ErrorsService:
    def __init__(self, session: Session) -> None:
        self._session = session

    def list(self, *, page: int, page_size: int) -> ErrorPage:
        total = self._session.scalar(select(func.count(ErrorLog.id))) or 0
        rows = self._session.scalars(
            select(ErrorLog)
            .order_by(ErrorLog.created_at.desc(), ErrorLog.id.desc())
            .limit(page_size)
            .offset((page - 1) * page_size)
        ).all()
        return ErrorPage(
            items=[self._item(r) for r in rows], total=int(total), page=page, page_size=page_size
        )

    def _item(self, row: ErrorLog) -> ErrorItem:
        ctx: dict[str, Any] = row.context if isinstance(row.context, dict) else {}
        severity = ctx.get("gravedad")
        job_id = ctx.get("job_id")
        retryable = False
        if ctx.get("reintentable") and isinstance(job_id, str):
            job = self._session.get(Job, job_id)
            retryable = bool(job and job.status is S.FALLIDO)
        return ErrorItem(
            id=row.id,
            gravedad=severity if severity in GRAVEDADES else "media",
            ocurrio_en=to_local(row.created_at).isoformat(),
            que_paso=str(ctx.get("que_paso") or row.message),
            que_hacer=str(ctx.get("que_hacer") or DEFAULT_HACER),
            revisado=row.resolved,
            reintentable=retryable,
        )

    def get_row(self, error_id: int) -> ErrorLog:
        row = self._session.get(ErrorLog, error_id)
        if row is None:
            raise NotFoundError("No se encontró ese error.")
        return row
