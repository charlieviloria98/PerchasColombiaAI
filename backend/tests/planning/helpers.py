"""Simuladores y constructores de datos para las pruebas del planificador (Fase 6)."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.automation.slots import ScheduleConfig, SlotCalendar
from app.media.results import AdaptationResult, AdaptStatus
from app.models.campaigns import Campaign, CampaignProduct, Promotion
from app.models.config_models import Setting
from app.models.content import ContentCategory, MediaFile
from app.models.enums import CampaignStatus, MediaType
from app.models.publishing import Post, PostTarget
from app.planning.calendar_rules import SUPPORTED_YEARS
from app.services.commercial_calendar_service import SEED_KEY, SEED_VERSION

SCHEDULE = ScheduleConfig(("08:30", "17:30"))
CATEGORIES: tuple[tuple[str, str, int], ...] = (
    ("bordados", "Bordados", 50),
    ("estampados", "Estampados", 30),
    ("dotaciones", "Dotaciones", 15),
    ("camisas_polos", "Camisas y polos", 5),
)


class FakeSource:
    """``MediaSourcePort`` de prueba: devuelve una ruta ficticia salvo que el archivo falte."""

    def __init__(self) -> None:
        self.missing: set[str] = set()
        self.fetched: list[str] = []

    def fetch(self, drive_file_id: str) -> Path | None:
        self.fetched.append(drive_file_id)
        return None if drive_file_id in self.missing else Path(drive_file_id)


class FakeAdapter:
    """``MediaAdapter`` falso: adapta todo salvo lo configurado como no adaptable."""

    def __init__(self) -> None:
        self.bad_files: dict[str, str] = {}  # drive_file_id -> motivo
        self.bad_profiles: dict[str, str] = {}  # perfil -> motivo
        self.calls: list[tuple[str, str]] = []

    def adapt(
        self, source: Path, profile: str, *, original_name: str | None = None
    ) -> AdaptationResult:
        self.calls.append((source.name, profile))
        reason = self.bad_files.get(source.name) or self.bad_profiles.get(profile)
        if reason is not None:
            return AdaptationResult(
                status=AdaptStatus.NOT_ADAPTABLE,
                profile_key=profile,
                reason=reason,
                reason_code="demasiado_largo",
            )
        return AdaptationResult(
            status=AdaptStatus.ADAPTED,
            profile_key=profile,
            sha256="0" * 64,
            size_bytes=1000,
            width=1080,
            height=1350,
            operations=("copia",),
        )


def mark_calendar_seeded(factory: sessionmaker[Session]) -> None:
    """Deja el calendario vacío y 'sembrado': sin temporada que altere los pesos."""
    with factory() as s:
        s.add(
            Setting(key=SEED_KEY, value={"version": SEED_VERSION, "years": list(SUPPORTED_YEARS)})
        )
        s.commit()


def seed_catalog(
    factory: sessionmaker[Session],
    *,
    per_category: int = 10,
    categories: Iterable[tuple[str, str, int]] = CATEGORIES,
    video_parity: int = 0,
) -> dict[str, int]:
    """Categorías con pesos y archivos (mitad imágenes, mitad videos). Devuelve slug -> id."""
    ids: dict[str, int] = {}
    with factory() as s:
        for slug, name, weight in categories:
            category = ContentCategory(name=name, slug=slug, priority=weight, active=True)
            s.add(category)
            s.flush()
            ids[slug] = category.id
            for i in range(per_category):
                s.add(
                    MediaFile(
                        drive_file_id=f"{slug}-{i:02d}",
                        name=f"{slug}-{i:02d}",
                        media_type=MediaType.VIDEO if i % 2 == video_parity else MediaType.IMAGEN,
                        category_id=category.id,
                    )
                )
        s.commit()
    return ids


def add_media(
    factory: sessionmaker[Session], drive_id: str, slug: str, kind: MediaType = MediaType.IMAGEN
) -> int:
    with factory() as s:
        category = s.scalars(select(ContentCategory).where(ContentCategory.slug == slug)).one()
        media = MediaFile(
            drive_file_id=drive_id, name=drive_id, media_type=kind, category_id=category.id
        )
        s.add(media)
        s.commit()
        return media.id


def add_campaign(
    factory: sessionmaker[Session],
    *,
    name: str = "Campaña Madre",
    media_drive_ids: Iterable[str] = (),
    starts: date = date(2027, 1, 1),
    ends: date = date(2027, 12, 31),
    priority: int = 50,
    max_per_week: int | None = None,
    status: CampaignStatus = CampaignStatus.ACTIVA,
    platforms: list[str] | None = None,
    promo_to: datetime | None = None,
    promo_from: datetime | None = None,
) -> int:
    with factory() as s:
        campaign = Campaign(
            name=name,
            status=status,
            starts_on=starts,
            ends_on=ends,
            priority=priority,
            max_per_week=max_per_week,
            platforms=platforms,
        )
        s.add(campaign)
        s.flush()
        for drive_id in media_drive_ids:
            media = s.scalars(select(MediaFile).where(MediaFile.drive_file_id == drive_id)).one()
            s.add(
                CampaignProduct(
                    campaign_id=campaign.id, name=f"Producto {drive_id}", media_id=media.id
                )
            )
        if promo_to is not None:
            s.add(
                Promotion(
                    campaign_id=campaign.id,
                    title="Promo autorizada",
                    authorized_conditions="Condiciones autorizadas por el administrador.",
                    valid_from=promo_from or promo_to - timedelta(days=30),
                    valid_to=promo_to,
                    active=True,
                )
            )
        s.commit()
        return campaign.id


def slots_between(start: date, days: int) -> list[datetime]:
    calendar = SlotCalendar(SCHEDULE)
    out: list[datetime] = []
    for offset in range(days):
        out.extend(calendar.slots_on(start + timedelta(days=offset)))
    return out


def scheduled_posts(factory: sessionmaker[Session]) -> list[dict[str, Any]]:
    """Contenidos originales planificados en orden cronológico (con archivo y categoría)."""
    with factory() as s:
        rows = s.execute(
            select(
                Post.id,
                MediaFile.drive_file_id,
                ContentCategory.slug,
                MediaFile.media_type,
                func.min(PostTarget.scheduled_for),
            )
            .join(PostTarget, PostTarget.post_id == Post.id)
            .join(MediaFile, MediaFile.id == Post.media_id)
            .join(ContentCategory, ContentCategory.id == MediaFile.category_id)
            .where(PostTarget.error_code.is_(None))
            .group_by(Post.id, MediaFile.drive_file_id, ContentCategory.slug, MediaFile.media_type)
            .order_by(func.min(PostTarget.scheduled_for), Post.id)
        ).all()
    return [
        {"post": pid, "file": fid, "cat": slug, "type": mtype, "at": at.astimezone(UTC)}
        for pid, fid, slug, mtype, at in rows
    ]
