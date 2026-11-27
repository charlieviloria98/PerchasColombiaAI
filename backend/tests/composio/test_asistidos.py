"""Paquetes asistidos (WhatsApp y TikTok): carpeta en Drive, archivo + texto, idempotencia."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.clock import FixedClock
from app.core.errors import ForbiddenError, ValidationAppError
from app.core.http import SafeHttpClient
from app.core.secrets import InMemorySecretStore
from app.integrations.google.constants import GOOGLE_API_HOSTS, KEY_CONNECTION
from app.integrations.google.errors import GoogleScopeMissingError
from app.integrations.google.runtime import GoogleRuntime
from app.media.results import AdaptationResult, AdaptStatus
from app.models.ai_analytics import Notification
from app.models.audit import AuditEvent
from app.models.config_models import Setting
from app.models.enums import Platform
from app.repositories.google_state_repository import GoogleStateRepository
from app.services.assisted_package_service import (
    ASSISTED_FOLDER_NAMES,
    AssistedPackageService,
    clean_part,
)
from app.services.assisted_ports import (
    AssistedPackagePort,
    AssistedPackageRequest,
    AssistedPackageResult,
    AssistedStatus,
)
from tests.composio.fake_drive import FakeDrive
from tests.google.fake_google import PUBLIC_IP
from tests.google.helpers import JPEG, ROOT, connect

WHEN = datetime(2026, 11, 26, 15, 0, tzinfo=UTC)  # 10:00 en Bogotá
CAPTION = "Gorra bordada nueva\n\n#gorras #bordados"


@pytest.fixture
def drive() -> FakeDrive:
    g = FakeDrive()
    g.files[ROOT] = {
        "id": ROOT,
        "name": "Perchas",
        "mimeType": "application/vnd.google-apps.folder",
        "parents": ["root"],
    }
    return g


@pytest.fixture
def grt(drive: FakeDrive, session_factory: sessionmaker[Session], tmp_path: Path) -> GoogleRuntime:
    async def no_sleep(_: float) -> None:
        return None

    runtime = GoogleRuntime(
        session_factory=session_factory,
        clock=FixedClock(WHEN),
        secrets=InMemorySecretStore(),
        data_dir=tmp_path / "datos",
        http_factory=lambda: SafeHttpClient(
            GOOGLE_API_HOSTS, resolver=lambda _h, _p: [PUBLIC_IP], transport=drive.transport()
        ),
        sleep=no_sleep,
    )
    connect(runtime, root=True)
    return runtime


@pytest.fixture
def hooks() -> list[AssistedPackageResult]:
    return []


@pytest.fixture
def approved() -> set[str]:
    return {"job-wa-1", "job-wa-2", "job-tt-1"}


@pytest.fixture
def service(
    grt: GoogleRuntime, hooks: list[AssistedPackageResult], approved: set[str]
) -> AssistedPackageService:
    return AssistedPackageService(
        grt,
        is_approved=lambda key: key in approved,
        on_ready=lambda _req, result: hooks.append(result),
    )


def make_request(
    tmp_path: Path,
    *,
    key: str = "job-wa-1",
    platform: Platform = Platform.WHATSAPP,
    category: str = "Gorras",
    slot: str = "10-00",
    ok: bool = True,
) -> AssistedPackageRequest:
    path = tmp_path / f"{key}.jpg"
    path.write_bytes(JPEG + key.encode())
    media = AdaptationResult(
        status=AdaptStatus.ADAPTED if ok else AdaptStatus.NOT_ADAPTABLE,
        profile_key="whatsapp_estado",
        output_path=path if ok else None,
        mime_type="image/jpeg",
    )
    return AssistedPackageRequest(
        idempotency_key=key,
        platform=platform,
        scheduled_for=WHEN,
        slot_label=slot,
        category=category,
        caption=CAPTION,
        media=media,
    )


def names_in(drive: FakeDrive, folder_id: str) -> list[str]:
    return sorted(f["name"] for f in drive.files.values() if folder_id in f.get("parents", []))


def test_whatsapp_deja_archivo_y_texto_en_la_carpeta_para_whatsapp(
    service: AssistedPackageService,
    drive: FakeDrive,
    grt: GoogleRuntime,
    hooks: list[AssistedPackageResult],
    tmp_path: Path,
) -> None:
    result = service.prepare(make_request(tmp_path))
    assert result.status is AssistedStatus.LISTO_PARA_PUBLICAR_A_MANO and result.created
    assert result.folder_name == "Para WhatsApp"
    assert drive.files[result.folder_id]["parents"] == [ROOT]  # dentro de la raíz
    assert names_in(drive, result.folder_id) == [
        "2026-11-26 10-00 - Gorras.jpg",
        "2026-11-26 10-00 - Gorras.txt",
    ]
    assert drive.content[result.text_file_id] == (CAPTION + "\n").encode()
    assert drive.content[result.media_file_id].startswith(JPEG)
    assert hooks == [result]
    with grt.session_factory() as session:
        notes = list(session.scalars(select(Notification)))
        actions = [e.action for e in session.scalars(select(AuditEvent))]
    assert len(notes) == 1 and "Para WhatsApp" in notes[0].message
    assert {"assisted.folder_created", "assisted.package_ready"} <= set(actions)
    assert service.status("job-wa-1") is not None  # el panel puede mostrar "listo a mano"


def test_idempotente_no_duplica_carpeta_archivos_ni_avisos(
    service: AssistedPackageService,
    drive: FakeDrive,
    grt: GoogleRuntime,
    hooks: list[AssistedPackageResult],
    tmp_path: Path,
) -> None:
    request = make_request(tmp_path)
    first = service.prepare(request)
    uploads = len(drive.uploads_done)
    again = service.prepare(request)
    assert not again.created and again.media_file_id == first.media_file_id
    assert len(drive.uploads_done) == uploads
    assert len([f for f in drive.files.values() if f["name"] == "Para WhatsApp"]) == 1
    assert len(hooks) == 2  # el hook (marcar el trabajo) es seguro de repetir
    with grt.session_factory() as session:
        assert len(list(session.scalars(select(Notification)))) == 1


def test_idempotente_aunque_se_pierda_el_estado_local(
    service: AssistedPackageService, drive: FakeDrive, grt: GoogleRuntime, tmp_path: Path
) -> None:
    request = make_request(tmp_path)
    first = service.prepare(request)
    with grt.session_factory() as session:
        for row in session.scalars(select(Setting)).all():
            if row.key.startswith("assisted."):
                session.delete(row)
        session.commit()
    again = service.prepare(request)
    assert again.media_file_id == first.media_file_id and again.folder_id == first.folder_id
    assert len(drive.uploads_done) == 2  # nada se subió de nuevo


def test_si_el_dueno_borra_un_archivo_se_vuelve_a_subir_solo_ese(
    service: AssistedPackageService, drive: FakeDrive, tmp_path: Path
) -> None:
    request = make_request(tmp_path)
    first = service.prepare(request)
    drive.files[first.text_file_id]["trashed"] = True
    again = service.prepare(request)
    assert again.created and again.media_file_id == first.media_file_id
    assert again.text_file_id != first.text_file_id and len(drive.uploads_done) == 3


def test_tiktok_usa_su_propia_carpeta(
    service: AssistedPackageService, drive: FakeDrive, tmp_path: Path
) -> None:
    wa = service.prepare(make_request(tmp_path))
    tt = service.prepare(
        make_request(tmp_path, key="job-tt-1", platform=Platform.TIKTOK, category="Bordados")
    )
    assert tt.folder_name == "Para TikTok" and tt.folder_id != wa.folder_id
    assert names_in(drive, tt.folder_id)[0] == "2026-11-26 10-00 - Bordados.jpg"
    assert {"Para WhatsApp", "Para TikTok"} == ASSISTED_FOLDER_NAMES


def test_dos_trabajos_con_el_mismo_nombre_no_se_pisan(
    service: AssistedPackageService, drive: FakeDrive, tmp_path: Path
) -> None:
    a = service.prepare(make_request(tmp_path, key="job-wa-1"))
    b = service.prepare(make_request(tmp_path, key="job-wa-2"))
    assert a.base_name == "2026-11-26 10-00 - Gorras"
    assert b.base_name == "2026-11-26 10-00 - Gorras (2)"
    assert len(names_in(drive, a.folder_id)) == 4


def test_sin_aprobacion_no_se_prepara_nada(
    service: AssistedPackageService, drive: FakeDrive, tmp_path: Path
) -> None:
    with pytest.raises(ForbiddenError):
        service.prepare(make_request(tmp_path, key="job-sin-aprobar"))
    assert drive.requests == []


def test_solo_whatsapp_y_tiktok_y_con_archivo_adaptado(
    service: AssistedPackageService, drive: FakeDrive, tmp_path: Path, approved: set[str]
) -> None:
    approved.add("job-fb")
    with pytest.raises(ValidationAppError):
        service.prepare(make_request(tmp_path, key="job-fb", platform=Platform.FACEBOOK))
    with pytest.raises(ValidationAppError):
        service.prepare(make_request(tmp_path, ok=False))
    assert drive.requests == []


def test_nombre_saneado() -> None:
    assert clean_part('Gor/ras: "nuevas"?') == "Gor-ras- -nuevas"
    assert clean_part("   ") == "sin-dato"
    assert len(clean_part("x" * 500)) <= 80


def test_sin_permiso_drive_file_falla_sin_llamadas(
    service: AssistedPackageService, drive: FakeDrive, grt: GoogleRuntime, tmp_path: Path
) -> None:
    with grt.session_factory() as session:
        GoogleStateRepository(session).update(
            KEY_CONNECTION, scopes=["https://www.googleapis.com/auth/drive.readonly"]
        )
        session.commit()
    with pytest.raises(GoogleScopeMissingError):
        service.prepare(make_request(tmp_path))
    assert drive.requests == []


def test_el_servicio_cumple_el_puerto_y_solo_usa_hosts_de_google(
    service: AssistedPackageService, drive: FakeDrive, tmp_path: Path
) -> None:
    assert isinstance(service, AssistedPackagePort)
    service.prepare(make_request(tmp_path))
    assert {r.url.host for r in drive.requests} <= {"www.googleapis.com", "oauth2.googleapis.com"}
