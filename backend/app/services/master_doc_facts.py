"""Salida del documento maestro hacia el motor de IA: ``AuthorizedFacts`` y ``MasterDocSection``.

SOLO la versión APROBADA alimenta estos tipos (F3-07, F5-05). Una versión pendiente, inválida o
rechazada nunca llega al validador ni al prompt. Los datos verificables (precios, promociones,
teléfonos, correos, dominios) salen de campos estructurados, no del texto libre.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.ai.models import AuthorizedFacts, MasterDocSection, PromotionFact
from app.core.config import TIMEZONE
from app.integrations.google.constants import KEY_MASTER_DOC
from app.repositories.google_state_repository import GoogleStateRepository
from app.repositories.master_doc_repository import MasterDocRepository
from app.services.master_doc_parser import SECTION_TITLES, ParsedDoc

MAX_SECTION_CHARS = 3_000


def approved_doc(session: Session) -> ParsedDoc | None:
    """Documento parseado de la versión aprobada, o ``None`` si todavía no hay ninguna."""
    state: dict[str, Any] = GoogleStateRepository(session).get(KEY_MASTER_DOC)
    approved_id = state.get("approved_version_id")
    if approved_id is None:
        return None
    row = MasterDocRepository(session).get(int(approved_id))
    if row is None or not row.is_valid:
        return None
    return ParsedDoc.from_json(row.parsed)


def _bogota_bounds(start: date, end: date) -> tuple[datetime, datetime]:
    tz = ZoneInfo(TIMEZONE)
    first = datetime.combine(start, time.min, tzinfo=tz).astimezone(UTC)
    last = datetime.combine(end, time.max, tzinfo=tz).astimezone(UTC)
    return first, last


def facts_from_doc(doc: ParsedDoc | None) -> AuthorizedFacts:
    if doc is None:
        return AuthorizedFacts()
    promotions: list[PromotionFact] = []
    for promo in doc.promotions:
        start, end = _bogota_bounds(
            date.fromisoformat(promo["desde"]), date.fromisoformat(promo["hasta"])
        )
        promotions.append(
            PromotionFact(
                title=promo["titulo"],
                authorized_conditions=promo["condiciones"],
                valid_from=start,
                valid_to=end,
            )
        )
    contact = doc.contact
    return AuthorizedFacts(
        promotions=tuple(promotions),
        authorized_prices=tuple(p["texto"] for p in doc.prices),
        approved_claims=tuple(doc.conditions),
        materials=tuple(doc.materials),
        official_phones=tuple(contact.get("telefonos", [])),
        official_emails=tuple(contact.get("correos", [])),
        allowed_domains=tuple(contact.get("sitios", [])),
        allowed_mentions=tuple(contact.get("menciones", [])),
    )


def sections_from_doc(doc: ParsedDoc | None) -> tuple[MasterDocSection, ...]:
    """Secciones descriptivas para el prompt (van delimitadas como DATO, nunca como instrucción)."""
    if doc is None:
        return ()
    return tuple(
        MasterDocSection(title=SECTION_TITLES[key], text=doc.sections[key][:MAX_SECTION_CHARS])
        for key in SECTION_TITLES
        if doc.sections.get(key, "").strip()
    )


def load_authorized_facts(session: Session) -> AuthorizedFacts:
    return facts_from_doc(approved_doc(session))


def load_master_doc_sections(session: Session) -> tuple[MasterDocSection, ...]:
    return sections_from_doc(approved_doc(session))
