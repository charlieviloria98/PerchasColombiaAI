"""Calendario comercial: siembra de fechas 2026-2028, consulta por rango y propuestas de campaña.

Una propuesta es un BORRADOR con categorías sugeridas y una fecha de anticipación. Crearla NUNCA
crea promociones, descuentos ni ofertas (Prompt maestro, sección 14).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.core.audit import AuditService
from app.core.clock import Clock
from app.core.config import TIMEZONE
from app.core.errors import ValidationAppError
from app.core.real_mode import RealModeFn
from app.models.ai_analytics import CommercialCalendar
from app.models.campaigns import Campaign
from app.models.config_models import Setting
from app.models.enums import CampaignStatus
from app.planning.calendar_rules import SUPPORTED_YEARS, TEMPLATE_BY_KEY, build_entries
from app.repositories.commercial_calendar_repository import CommercialCalendarRepository
from app.repositories.planning_repository import PlanningRepository
from app.repositories.posts_repository import PostRow
from app.schemas.automation import PostItem
from app.services.posts_service import PostsService

SEED_VERSION = 1
SEED_KEY = "calendario.semilla"
MAX_SPAN_DAYS = 366
PROPOSAL_NOTE = (
    "Es solo una propuesta: no crea descuentos ni ofertas. Las condiciones comerciales deben "
    "venir del documento maestro."
)


@dataclass(frozen=True)
class CampaignProposal:
    key: str
    name: str
    day: date
    last_day: date
    publish_from: date
    lead_days: int
    categories: tuple[str, ...]
    verified: bool


class _CalendarPosts(PostsService):
    """Reutiliza la forma ``Post`` del panel sin duplicar su conversión."""

    def to_items(self, rows: Iterable[PostRow]) -> list[PostItem]:
        return [self._item(r) for r in rows]


class CommercialCalendarService:
    def __init__(self, session: Session, clock: Clock, audit_key: bytes | None = None) -> None:
        self._session = session
        self._clock = clock
        self._repo = CommercialCalendarRepository(session)
        self._audit = AuditService(session, clock, audit_key)

    # ------------------------------------------------------------------ siembra
    def ensure_seeded(self, years: Iterable[int] = SUPPORTED_YEARS) -> int:
        """Inserta (idempotente) las fechas de ``years``. Devuelve cuántas filas nuevas hubo."""
        wanted = sorted(set(years))
        row = self._session.get(Setting, SEED_KEY)
        state = row.value if row is not None and isinstance(row.value, dict) else {}
        done = (
            {int(y) for y in state.get("years", [])}
            if state.get("version") == SEED_VERSION
            else set()
        )
        missing = [y for y in wanted if y not in done]
        if not missing:
            return 0
        created = 0
        for year in missing:
            for entry in build_entries(year):
                created += 1 if self._repo.upsert(entry) else 0
        value = {"version": SEED_VERSION, "years": sorted(done | set(missing))}
        if row is None:
            self._session.add(Setting(key=SEED_KEY, value=value, description="Años sembrados"))
        else:
            row.value = value
        self._session.commit()
        return created

    # ------------------------------------------------------------------ consulta
    def rows_between(self, start: date, end: date) -> list[CommercialCalendar]:
        self.ensure_seeded()
        return self._repo.between(start, end)

    def view(
        self, start: date, end: date, *, real_mode: bool | RealModeFn
    ) -> tuple[list[PostItem], list[CommercialCalendar]]:
        """Publicaciones programadas y fechas comerciales del rango (días locales inclusivos)."""
        if end < start:
            raise ValidationAppError("La fecha final no puede ser anterior a la inicial.")
        if (end - start).days > MAX_SPAN_DAYS:
            raise ValidationAppError("El rango no puede superar un año.")
        tz = ZoneInfo(TIMEZONE)
        lo = datetime.combine(start, time(0, 0), tzinfo=tz)
        hi = datetime.combine(end + timedelta(days=1), time(0, 0), tzinfo=tz)
        rows = PlanningRepository(self._session).targets_between(lo, hi)
        items = _CalendarPosts(self._session, real_mode=real_mode).to_items(rows)
        return items, self.rows_between(start, end)

    # ------------------------------------------------------------------ propuestas
    def proposals(self, start: date, end: date) -> list[CampaignProposal]:
        """Borradores sugeridos para los eventos del rango (uno por evento y año)."""
        self.ensure_seeded()
        horizon = end + timedelta(days=120)
        grouped: dict[tuple[str, int], list[CommercialCalendar]] = {}
        for row in self._repo.between(start, horizon):
            if row.event_key is None or row.lead_days is None:
                continue
            grouped.setdefault((row.event_key, row.day.year), []).append(row)
        out: list[CampaignProposal] = []
        for (key, _year), rows in sorted(grouped.items(), key=lambda kv: kv[1][0].day):
            first = min(rows, key=lambda r: r.day)
            last = max(rows, key=lambda r: r.day)
            lead = first.lead_days or 0
            publish_from = first.day - timedelta(days=lead)
            if first.day < start or publish_from > end:
                continue
            template = TEMPLATE_BY_KEY.get(key)
            out.append(
                CampaignProposal(
                    key=key,
                    name=template.name if template else first.name,
                    day=first.day,
                    last_day=last.day,
                    publish_from=publish_from,
                    lead_days=lead,
                    categories=tuple(first.suggested_categories or ()),
                    verified=all(r.verified for r in rows),
                )
            )
        return sorted(out, key=lambda p: (p.day, p.key))

    def create_draft(self, proposal: CampaignProposal, *, actor: str = "planificador") -> Campaign:
        """Crea la campaña BORRADOR de una propuesta. Sin promociones, descuentos ni ofertas."""
        campaign = Campaign(
            name=f"{proposal.name} {proposal.day.year}",
            description=(
                f"Borrador sugerido por el calendario comercial para «{proposal.name}». "
                f"Categorías sugeridas: {', '.join(proposal.categories) or 'ninguna'}. "
                + PROPOSAL_NOTE
            ),
            status=CampaignStatus.BORRADOR,
            starts_on=proposal.publish_from,
            ends_on=proposal.last_day,
            priority=0,
        )
        self._session.add(campaign)
        self._session.flush()
        self._audit.record(
            actor=actor,
            action="calendar.proposal.draft",
            entity_type="campaign",
            entity_id=str(campaign.id),
            payload={
                "evento": proposal.key,
                "fecha": proposal.day.isoformat(),
                "categorias": list(proposal.categories),
                "descuentos": "ninguno",
            },
        )
        self._session.commit()
        return campaign
