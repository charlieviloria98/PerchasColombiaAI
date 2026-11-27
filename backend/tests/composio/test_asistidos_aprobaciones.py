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


def _aprobar(factory: sessionmaker[Session], huella: str) -> None:
    with factory() as session:
        job = session.get(Job, JOB)
        assert job is not None
        job.payload = {**(job.payload or {}), "aprobacion": {"huella": huella}}
        session.commit()


def _pkg(tmp_path: Path, huella: str, text: str) -> AssistedPackage:
    pk = package(tmp_path)
    return AssistedPackage(
        job_id=pk.job_id,
        platform=pk.platform,
        folder=pk.folder,
        text=text,
        hashtags=pk.hashtags,
        media_path=pk.media_path,
        huella=huella,
    )


def _live_texts(fake: FakeDrive) -> list[bytes]:
    return [
        fake.content[fid]
        for fid, f in fake.files.items()
        if fid in fake.content and f["name"].endswith(".txt") and not f.get("trashed")
    ]


def test_F01_reaprobar_tras_editar_reemplaza_el_txt(
    adapter: ApprovalsAssistedAdapter,
    drive: FakeDrive,  # noqa: F811
    session_factory: sessionmaker[Session],
    tmp_path: Path,
) -> None:
    seed(session_factory, PublishStatus.PROGRAMADO)
    assert adapter.deliver(_pkg(tmp_path, "a" * 64, "Texto viejo")) is not None
    assert len(_live_texts(drive)) == 1
    # el dueño edita (vuelve a pendiente) y aprueba otra vez con otra huella y otro texto
    assert adapter.deliver(_pkg(tmp_path, "b" * 64, "Texto corregido")) is not None
    live = _live_texts(drive)
    assert len(live) == 1 and live[0].startswith(b"Texto corregido")  # el viejo, en la papelera
    media = [f for f in drive.files.values() if f["name"].endswith(".jpg") and not f.get("trashed")]
    assert len(media) == 1


def test_F01_rechazar_anula_el_paquete(
    adapter: ApprovalsAssistedAdapter,
    drive: FakeDrive,  # noqa: F811
    session_factory: sessionmaker[Session],
    tmp_path: Path,
) -> None:
    seed(session_factory, PublishStatus.PROGRAMADO)
    adapter.deliver(_pkg(tmp_path, "a" * 64, "Texto"))
    assert len(_live_texts(drive)) == 1
    with session_factory() as session:
        job = session.get(Job, JOB)
        assert job is not None
        job.status = PublishStatus.OMITIDO  # rechazado
        session.commit()
    adapter.retire(JOB)
    assert _live_texts(drive) == []
    live_jpg = [f for f in drive.files.values() if f["name"].endswith(".jpg")]
    assert not [f for f in live_jpg if not f.get("trashed")]


def test_F01_retire_all_stale_y_publicado_se_conserva(
    adapter: ApprovalsAssistedAdapter,
    drive: FakeDrive,  # noqa: F811
    session_factory: sessionmaker[Session],
    tmp_path: Path,
) -> None:
    seed(session_factory, PublishStatus.PROGRAMADO)
    adapter.deliver(_pkg(tmp_path, "a" * 64, "Texto"))
    _aprobar(session_factory, "a" * 64)
    assert adapter._service.retire_all_stale() == 0  # vigente: no se toca
    _aprobar(session_factory, "c" * 64)  # cambió la aprobación (p. ej. por el motor)
    assert adapter._service.retire_all_stale() == 1
    assert _live_texts(drive) == []


def test_F12_el_publicador_asistido_exige_la_huella_aprobada_y_se_marca(
    adapter: ApprovalsAssistedAdapter,
    session_factory: sessionmaker[Session],
    tmp_path: Path,
) -> None:
    from app.services.assisted_ports import MANUAL_READY_LABEL, is_assisted_external_id
    from app.wiring.assisted import AssistedPublisher

    publisher = AssistedPublisher(adapter._service, session_factory)
    seed(session_factory, PublishStatus.PROGRAMADO)
    adapter.deliver(_pkg(tmp_path, "a" * 64, "Texto"))
    _aprobar(session_factory, "z" * 64)  # el paquete es de OTRA huella: no cuenta
    assert publisher._delivered("clave-" + JOB) is False
    _aprobar(session_factory, "a" * 64)
    assert publisher._delivered("clave-" + JOB) is True
    assert MANUAL_READY_LABEL == "LISTO_PARA_PUBLICAR_A_MANO"
    assert is_assisted_external_id("asistido-abc") and not is_assisted_external_id("123_456")
