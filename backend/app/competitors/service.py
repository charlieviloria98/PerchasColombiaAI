"""Competidores: registro manual y sugerencias de la IA solo como texto (RF-22, F9-05).

Este módulo NO hace llamadas de red: no importa ``httpx``, ``urllib`` ni ``socket``. El enlace
público que escribe el dueño se guarda como texto y se muestra; la app jamás lo abre ni lo
descarga (sin scraping). Lo que no se conoce se muestra como "no disponible", no se inventa.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Final
from urllib.parse import urlsplit

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.ai.models import AnalysisDatum, AnalysisInput
from app.ai.ports import TextProvider
from app.analytics.recommendations import DISCLAIMER, AnalysisRunner, clean_text
from app.core.audit import AuditService
from app.core.clock import Clock
from app.core.errors import NotFoundError, ValidationAppError
from app.models.ai_analytics import Competitor
from app.models.content import ContentCategory
from app.models.enums import CompetitorSource, Platform
from app.schemas.competitors import CompetitorIn, CompetitorItem, CompetitorPage
from app.schemas.settings import IaConfig

MAX_COMPETITORS: Final[int] = 200
_WHITESPACE = re.compile(r"\s")
SUGGEST_PURPOSE: Final[str] = "competencia"
NOT_AVAILABLE: Final[str] = "no disponible"


def validate_public_url(raw: str | None) -> str | None:
    """Acepta solo ``http(s)://host/...`` sin credenciales ni espacios. Nunca se abre."""
    if raw is None:
        return None
    value = raw.strip()
    if not value:
        return None
    if _WHITESPACE.search(value) or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValidationAppError("El enlace no puede tener espacios ni caracteres de control.")
    try:
        parts = urlsplit(value)
        host = parts.hostname
    except ValueError as exc:
        raise ValidationAppError("El enlace no es una dirección web válida.") from exc
    if parts.scheme not in ("http", "https") or not host:
        raise ValidationAppError("El enlace debe empezar por http:// o https://.")
    if parts.username is not None or parts.password is not None:
        raise ValidationAppError("El enlace no puede incluir usuario ni contraseña.")
    return value


class CompetitorService:
    def __init__(
        self,
        session: Session,
        clock: Clock,
        *,
        audit_key: bytes | None = None,
        session_ref: str | None = None,
    ) -> None:
        self._session = session
        self._clock = clock
        self._audit = AuditService(session, clock, audit_key)
        self._session_ref = session_ref

    # ------------------------------------------------------------------ lectura
    @staticmethod
    def _item(row: Competitor) -> CompetitorItem:
        return CompetitorItem(
            id=row.id,
            nombre=row.name,
            enlace=row.profile_url,
            nota=row.notes,
            red=row.platform.value.lower() if row.platform is not None else None,  # type: ignore[arg-type]
            origen="sugerido_ia" if row.source is CompetitorSource.SUGERIDO_IA else "manual",
        )

    def list_competitors(self, page: int = 1, page_size: int = 50) -> CompetitorPage:
        base = select(Competitor).where(Competitor.active.is_(True))
        total = self._session.scalar(select(func.count()).select_from(base.subquery())) or 0
        rows = self._session.scalars(
            base.order_by(Competitor.name, Competitor.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return CompetitorPage(
            items=[self._item(r) for r in rows], total=int(total), page=page, page_size=page_size
        )

    def _get(self, competitor_id: int) -> Competitor:
        row = self._session.get(Competitor, competitor_id)
        if row is None or not row.active:
            raise NotFoundError("No se encontró el competidor.")
        return row

    # ------------------------------------------------------------------ escritura
    @staticmethod
    def _apply(row: Competitor, body: CompetitorIn) -> None:
        name = clean_text(body.nombre, 200)
        if not name:
            raise ValidationAppError("El nombre del competidor no puede estar vacío.")
        row.name = name
        row.profile_url = validate_public_url(body.enlace)
        row.notes = clean_text(body.nota, 2000) if body.nota else None
        row.platform = Platform(body.red.upper()) if body.red else None
        row.source = (
            CompetitorSource.SUGERIDO_IA
            if body.origen == "sugerido_ia"
            else CompetitorSource.MANUAL
        )

    def create(self, body: CompetitorIn) -> CompetitorItem:
        count = self._session.scalar(
            select(func.count(Competitor.id)).where(Competitor.active.is_(True))
        )
        if (count or 0) >= MAX_COMPETITORS:
            raise ValidationAppError(f"Se alcanzó el máximo de {MAX_COMPETITORS} competidores.")
        now = self._clock.now()
        row = Competitor(created_at=now, updated_at=now)
        self._apply(row, body)
        self._session.add(row)
        self._session.flush()
        self._record("competitors.create", row)
        self._session.commit()
        return self._item(row)

    def update(self, competitor_id: int, body: CompetitorIn) -> CompetitorItem:
        row = self._get(competitor_id)
        self._apply(row, body)
        row.updated_at = self._clock.now()
        self._record("competitors.update", row)
        self._session.commit()
        return self._item(row)

    def delete(self, competitor_id: int) -> None:
        row = self._get(competitor_id)
        row.active = False
        row.updated_at = self._clock.now()
        self._record("competitors.delete", row)
        self._session.commit()

    def _record(self, action: str, row: Competitor) -> None:
        self._audit.record(
            actor="panel",
            action=action,
            entity_type="competitors",
            entity_id=str(row.id),
            payload={"sesion": self._session_ref, "nombre": row.name},
        )


def suggest_competitor_ideas(
    session: Session,
    factory: sessionmaker[Session],
    clock: Clock,
    provider: TextProvider,
    ia_config: Callable[[], IaConfig],
) -> dict[str, object]:
    """Sugerencias de la IA SOLO como texto. No se guarda nada ni se visita ningún sitio.

    A la IA solo viajan las categorías del negocio y la cantidad de competidores registrados
    (nunca los nombres, enlaces ni notas del dueño).
    """
    del factory  # reservado: mismo patrón que el resto de servicios de la analítica
    categories = list(
        session.scalars(select(ContentCategory.name).where(ContentCategory.active.is_(True)))
    )
    registered = (
        session.scalar(select(func.count(Competitor.id)).where(Competitor.active.is_(True))) or 0
    )
    data = [AnalysisDatum("categorias_del_negocio", ", ".join(categories[:20]) or NOT_AVAILABLE)]
    data.append(AnalysisDatum("competidores_registrados", str(registered)))
    run = AnalysisRunner(session, clock, provider, ia_config).run(
        AnalysisInput(
            data=tuple(data),
            question=(
                "Sugiere qué aspectos PÚBLICOS conviene observar a mano en las redes de "
                "competidores de este negocio (tipos de contenido, frecuencia, formatos). No "
                "inventes cifras ni nombres; si algo no se puede saber, indica que no está "
                "disponible."
            ),
        ),
        confidence_cap="baja",
        purpose=SUGGEST_PURPOSE,
    )
    return {
        "estado": run.status,
        "mensaje": run.message,
        "simulado": run.simulated,
        "aviso": DISCLAIMER,
        "sugerencias": [r.model_dump(mode="json") for r in run.recommendations],
    }
