"""Adaptador del ``AssistedPackagePort`` del módulo de aprobaciones (ADR-021)."""

from __future__ import annotations

from datetime import UTC, datetime, time
from pathlib import Path

import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.approvals.ports import AssistedPackage
from app.approvals.ports import AssistedPackagePort as ApprovalsPort
from app.models.content import ContentCategory
from app.models.enums import JobType, Platform, PublishStatus
from app.models.publishing import Job, Post, PostTarget, ScheduleSlot
from app.services.assisted_approvals_adapter import ApprovalsAssistedAdapter, job_is_approved
from app.services.assisted_package_service import AssistedPackageService
from tests.composio.fake_drive import FakeDrive
from tests.composio.test_asistidos import CAPTION, WHEN, drive, grt  # noqa: F401  (fixtures)
from tests.google.helpers import JPEG

JOB = "11111111-1111-4111-8111-111111111111"


def seed(factory: sessionmaker[Session], status: PublishStatus) -> None:
    with factory() as session:
        category = ContentCategory(name="Gorras", slug="gorras")
        slot = ScheduleSlot(name="10-00", time_of_day=time(10, 0))
        session.add_all([category, slot])
        session.flush()
        post = Post(
            caption="Gorra bordada nueva", hashtags=["gorras", "bordados"], category_id=category.id
        )
        session.add(post)
        session.flush()
        target = PostTarget(
            post_id=post.id, platform=Platform.WHATSAPP, slot_id=slot.id, scheduled_for=WHEN
        )
        session.add(target)
        session.flush()
        session.add(
            Job(
                id=JOB,
                job_type=JobType.PUBLICAR,
                status=status,
                idempotency_key="clave-" + JOB,
                post_target_id=target.id,
                run_at=datetime(2026, 11, 26, 15, 0, tzinfo=UTC),
            )
        )
        session.commit()


def package(tmp_path: Path, *, with_media: bool = True) -> AssistedPackage:
    media = tmp_path / "adaptado.jpg"
    media.write_bytes(JPEG)
    return AssistedPackage(
        job_id=JOB,
        platform=Platform.WHATSAPP,
        folder="Para WhatsApp",
        text="Gorra bordada nueva",
        hashtags=("gorras", "bordados"),
        media_path=media if with_media else None,
        huella="h" * 16,
    )


@pytest.fixture
def adapter(grt, session_factory: sessionmaker[Session]) -> ApprovalsAssistedAdapter:  # type: ignore[no-untyped-def]  # noqa: F811
    service = AssistedPackageService(grt, is_approved=job_is_approved(session_factory))
    return ApprovalsAssistedAdapter(service, session_factory)


def test_cumple_el_puerto_de_aprobaciones(adapter: ApprovalsAssistedAdapter) -> None:
    port: ApprovalsPort = adapter  # el tipo lo comprueba mypy si se activa en tests
    assert callable(port.deliver)


def test_aprobado_deja_el_paquete_con_franja_y_categoria_de_la_bd(
    adapter: ApprovalsAssistedAdapter,
    drive: FakeDrive,  # noqa: F811
    session_factory: sessionmaker[Session],
    tmp_path: Path,
) -> None:
    seed(session_factory, PublishStatus.PROGRAMADO)  # ya salió de PENDIENTE_APROBACION
    reference = adapter.deliver(package(tmp_path))
    assert reference == "Para WhatsApp/2026-11-26 10-00 - Gorras"
    texts = [v for v in drive.content.values() if v.decode("utf-8", "ignore").startswith("Gorra")]
    assert texts == [(CAPTION + "\n").encode()]
    assert adapter.deliver(package(tmp_path)) == reference  # idempotente
    assert len(drive.uploads_done) == 2


def test_pendiente_de_aprobacion_no_deja_nada(
    adapter: ApprovalsAssistedAdapter,
    drive: FakeDrive,  # noqa: F811
    session_factory: sessionmaker[Session],
    tmp_path: Path,
) -> None:
    seed(session_factory, PublishStatus.PENDIENTE_APROBACION)
    assert adapter.deliver(package(tmp_path)) is None  # ADR-021: sin aprobación, nada
    assert drive.requests == []


def test_sin_archivo_o_sin_trabajo_devuelve_none_sin_lanzar(
    adapter: ApprovalsAssistedAdapter,
    drive: FakeDrive,  # noqa: F811
    session_factory: sessionmaker[Session],
    tmp_path: Path,
) -> None:
    assert adapter.deliver(package(tmp_path)) is None  # el trabajo no existe
    seed(session_factory, PublishStatus.PROGRAMADO)
    assert adapter.deliver(package(tmp_path, with_media=False)) is None
    assert drive.requests == []
