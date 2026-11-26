"""Descarga con límites, miniaturas y carpetas de campaña (F3-03, F3-06, F3-08, P-04)."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import httpx
import pytest

from app.core.clock import FixedClock
from app.core.errors import ValidationAppError
from app.integrations.google.constants import KEY_CONNECTION
from app.integrations.google.errors import (
    DriveFileChangedError,
    DriveFileTooLargeError,
    DriveNotFoundError,
    GoogleApiError,
    GoogleScopeMissingError,
    OutsideRootError,
)
from app.integrations.google.runtime import GoogleRuntime
from app.media.limits import MediaLimits
from app.media.workdir import WorkDir
from app.models.enums import MediaType
from app.repositories.google_state_repository import GoogleStateRepository
from app.services.drive_campaign_folders import DriveCampaignFolders, month_folder_name
from app.services.drive_catalog import DriveCatalogService
from app.services.drive_download import DriveDownloader
from app.services.drive_sync import DriveSyncService
from app.services.drive_thumbnails import DriveThumbnailService, sniff_image
from tests.google.fake_google import FakeGoogle, md5_of
from tests.google.helpers import (
    F_EST,
    HTML_AS_IMAGE,
    JPEG,
    PNG,
    ROOT,
    WEBP,
    audit_actions,
    connect,
)


@pytest.fixture
def ready(runtime: GoogleRuntime) -> GoogleRuntime:
    connect(runtime)
    asyncio.run(DriveCatalogService(runtime).select_root(ROOT, actor="panel", session_ref="abc"))
    return runtime


@pytest.fixture
def synced(ready: GoogleRuntime) -> GoogleRuntime:
    asyncio.run(DriveSyncService(ready).sync())
    return ready


@pytest.fixture
def workdir(tmp_path: Path) -> Iterator[WorkDir]:
    with WorkDir.session(tmp_path / "trabajo") as wd:
        yield wd


def download(rt: GoogleRuntime, wd: WorkDir, file_id: str, **kw: object) -> object:
    chunk = int(kw.pop("chunk", 512))  # type: ignore[call-overload]
    return asyncio.run(DriveDownloader(rt, chunk_bytes=chunk).download(file_id, wd, **kw))  # type: ignore[arg-type]


def media_calls(fake: FakeGoogle, file_id: str) -> list[httpx.Request]:
    return [r for r in fake.requests if file_id in str(r.url) and "alt=media" in str(r.url)]


# =================================================================================== descarga
def test_F3_06_descarga_a_workdir_con_nombre_uuid_y_md5_verificado(
    synced: GoogleRuntime, fake: FakeGoogle, workdir: WorkDir
) -> None:
    data = JPEG + b"X" * 1500
    fake.add_file("IMG000050", "../../Windows/Mi foto.jpg", F_EST, data)
    asyncio.run(DriveSyncService(synced).sync(force_full=True))
    got = download(synced, workdir, "IMG000050", expected_md5=md5_of(data))
    path = got.path  # type: ignore[attr-defined]
    assert path.read_bytes() == data
    assert re.fullmatch(r"[0-9a-f\-]{36}\.jpg", path.name)  # UUID: el nombre de Drive no entra
    assert path.resolve().is_relative_to(workdir.root)
    assert got.md5 == md5_of(data) and got.media_type == MediaType.IMAGEN  # type: ignore[attr-defined]
    assert len(media_calls(fake, "IMG000050")) >= 3  # por rangos (chunk=512)


def test_F3_06_tamano_declarado_excesivo_se_rechaza_antes_de_descargar(
    synced: GoogleRuntime, fake: FakeGoogle, workdir: WorkDir
) -> None:
    fake.add_file("IMG000051", "grande.jpg", F_EST, JPEG, declared_size=31 * 1024 * 1024)
    asyncio.run(DriveSyncService(synced).sync(force_full=True))
    with pytest.raises(Exception):  # noqa: B017 - no es apto: ni siquiera está activo
        download(synced, workdir, "IMG000051")
    # Aunque el inventario estuviera desactualizado, el campo size fresco lo detiene:
    fake.add_file("IMG000052", "crecio.jpg", F_EST, JPEG + b"52")
    asyncio.run(DriveSyncService(synced).sync(force_full=True))
    fake.files["IMG000052"]["size"] = str(40 * 1024 * 1024)
    with pytest.raises(DriveFileTooLargeError):
        download(synced, workdir, "IMG000052")
    assert media_calls(fake, "IMG000052") == []
    assert list(workdir.root.iterdir()) == []


def test_F3_06_corte_por_bytes_durante_la_descarga_aunque_drive_declare_menos(
    synced: GoogleRuntime, fake: FakeGoogle, workdir: WorkDir
) -> None:
    """P-04: Drive dice 100 B pero entrega 3000; el tope (1024 B) corta y no queda parcial."""
    synced.limits = MediaLimits(max_image_bytes=1024)
    liar = JPEG + b"Z" * 3000
    fake.add_file("IMG000053", "miente.jpg", F_EST, liar, declared_size=100)
    synced.limits = MediaLimits()  # el barrido lo acepta (100 B declarados)
    asyncio.run(DriveSyncService(synced).sync(force_full=True))
    synced.limits = MediaLimits(max_image_bytes=1024)
    with pytest.raises(DriveFileTooLargeError):
        download(synced, workdir, "IMG000053")
    assert len(media_calls(fake, "IMG000053")) <= 3  # se cortó: no bajó todo
    assert list(workdir.root.iterdir()) == []


def test_F3_06_si_drive_ignora_range_y_manda_todo_tambien_se_corta(
    synced: GoogleRuntime, fake: FakeGoogle, workdir: WorkDir
) -> None:
    fake.add_file("IMG000054", "full.jpg", F_EST, JPEG + b"Q" * 5000, declared_size=100)
    asyncio.run(DriveSyncService(synced).sync(force_full=True))
    synced.limits = MediaLimits(max_image_bytes=2048)
    fake.inject(
        lambda r: "IMG000054" in str(r.url) and "alt=media" in str(r.url),
        lambda r: httpx.Response(200, content=fake.content["IMG000054"]),
        times=5,
    )
    with pytest.raises(DriveFileTooLargeError):
        download(synced, workdir, "IMG000054", chunk=4096)
    assert list(workdir.root.iterdir()) == []


def test_F3_06_contenido_que_no_coincide_con_el_md5_de_drive_se_descarta(
    synced: GoogleRuntime, fake: FakeGoogle, workdir: WorkDir
) -> None:
    fake.content["IMG000001"] = JPEG + b"manipulado"  # el MD5 de Drive no cambia
    fake.files["IMG000001"]["size"] = str(len(fake.content["IMG000001"]))
    with pytest.raises(DriveFileChangedError):
        download(synced, workdir, "IMG000001")
    assert list(workdir.root.iterdir()) == []


def test_F3_06_archivo_cambiado_desde_la_planificacion_se_detecta(
    synced: GoogleRuntime, fake: FakeGoogle, workdir: WorkDir
) -> None:
    with pytest.raises(DriveFileChangedError):
        download(synced, workdir, "IMG000001", expected_md5="0" * 32)
    assert media_calls(fake, "IMG000001") == []
    ok = asyncio.run(DriveDownloader(synced).verify_unchanged("IMG000001", md5_of(JPEG + b"1")))
    changed = asyncio.run(DriveDownloader(synced).verify_unchanged("IMG000001", "1" * 32))
    assert ok is True and changed is False


def test_F3_03_descargar_un_id_fuera_del_inventario_se_rechaza_sin_http(
    synced: GoogleRuntime, fake: FakeGoogle, workdir: WorkDir
) -> None:
    before = len(fake.requests)
    with pytest.raises(OutsideRootError):
        download(synced, workdir, "AJENO00001")
    assert len(fake.requests) == before  # ni una llamada de red


def test_F3_06_archivo_eliminado_en_drive_no_se_descarga(
    synced: GoogleRuntime, fake: FakeGoogle, workdir: WorkDir
) -> None:
    del fake.files["IMG000003"]
    asyncio.run(DriveSyncService(synced).sync(force_full=True))
    with pytest.raises((DriveNotFoundError, OutsideRootError)):
        download(synced, workdir, "IMG000003")


def test_F3_06_la_descarga_exige_el_scope_de_lectura(
    synced: GoogleRuntime, workdir: WorkDir
) -> None:
    with synced.session_factory() as s:
        repo = GoogleStateRepository(s)
        repo.update(KEY_CONNECTION, scopes=["https://www.googleapis.com/auth/drive.file"])
        s.commit()
    with pytest.raises(GoogleScopeMissingError):
        download(synced, workdir, "IMG000001")


# ================================================================================== miniaturas
def test_F3_03_sniff_por_contenido_no_por_content_type() -> None:
    assert sniff_image(JPEG) == "image/jpeg"
    assert sniff_image(PNG) == "image/png"
    assert sniff_image(WEBP) == "image/webp"
    assert sniff_image(HTML_AS_IMAGE) is None
    assert sniff_image(b"GIF89a" + b"0" * 20) is None
    assert sniff_image(b"<svg xmlns='http://www.w3.org/2000/svg'/>") is None


def thumb(rt: GoogleRuntime, file_id: str = "IMG000001") -> object:
    return asyncio.run(DriveThumbnailService(rt).get(file_id))


def test_F3_03_miniatura_se_valida_por_contenido_y_se_cachea_con_ttl(
    synced: GoogleRuntime, fake: FakeGoogle, clock: FixedClock
) -> None:
    fake.thumbnails["IMG000001"] = PNG + b"mini"  # el servidor la sirve como text/html
    first = thumb(synced)
    assert first.content_type == "image/png"  # type: ignore[attr-defined]
    hits = len(fake.calls("lh3.googleusercontent.com"))
    assert hits == 1
    assert thumb(synced).data == PNG + b"mini"  # type: ignore[attr-defined]
    assert len(fake.calls("lh3.googleusercontent.com")) == hits  # sirvió desde caché
    clock.advance(timedelta(hours=7))  # TTL de 6 h vencido
    thumb(synced)
    assert len(fake.calls("lh3.googleusercontent.com")) == hits + 1
    cached = list((synced.thumbnail_dir).glob("*"))
    assert cached and all("IMG000001" not in p.name for p in cached)  # nombre = hash


def test_F3_03_miniatura_que_no_es_imagen_se_rechaza_y_no_se_cachea(
    synced: GoogleRuntime, fake: FakeGoogle
) -> None:
    fake.thumbnails["IMG000001"] = HTML_AS_IMAGE
    with pytest.raises(GoogleApiError):
        thumb(synced)
    assert not synced.thumbnail_dir.exists() or not list(synced.thumbnail_dir.glob("*.bin"))


def test_F3_03_miniatura_con_enlace_a_host_no_permitido_se_rechaza(
    synced: GoogleRuntime, fake: FakeGoogle
) -> None:
    fake.inject(
        lambda r: r.url.path.endswith("/IMG000001") and "thumbnailLink" in str(r.url),
        lambda r: httpx.Response(
            200, json={"thumbnailLink": "https://evil.example.com/x=s220", "trashed": False}
        ),
    )
    with pytest.raises(GoogleApiError):
        thumb(synced)
    assert not fake.calls("evil.example.com")


def test_F3_03_miniatura_sin_thumbnaillink_es_404(synced: GoogleRuntime, fake: FakeGoogle) -> None:
    with pytest.raises(DriveNotFoundError):
        thumb(synced, "IMG000003")  # sin miniatura en Drive


def test_F3_03_miniatura_de_id_fuera_del_inventario_no_hace_http(
    synced: GoogleRuntime, fake: FakeGoogle
) -> None:
    before = len(fake.requests)
    with pytest.raises(OutsideRootError):
        thumb(synced, "AJENO00001")
    assert len(fake.requests) == before


def test_F3_03_miniatura_demasiado_grande_se_corta(synced: GoogleRuntime, fake: FakeGoogle) -> None:
    fake.thumbnails["IMG000001"] = JPEG + b"0" * (3 * 1024 * 1024)
    with pytest.raises(Exception):  # noqa: B017 - BlockedRequestError por tope
        thumb(synced)


# =============================================================================== carpetas campaña
def campaign(rt: GoogleRuntime, year: int = 2026, month: int = 11) -> object:
    return asyncio.run(DriveCampaignFolders(rt).ensure(year, month))


def test_F3_05_nombre_de_mes() -> None:
    assert month_folder_name(1) == "01 - Enero"
    assert month_folder_name(11) == "11 - Noviembre"
    assert month_folder_name(12) == "12 - Diciembre"


def test_F3_05_crea_campanas_anio_mes_y_es_idempotente(
    ready: GoogleRuntime, fake: FakeGoogle
) -> None:
    first = campaign(ready)
    assert first.path == "Campañas/2026/11 - Noviembre" and first.created is True  # type: ignore[attr-defined]
    posts = len(fake.calls("/drive/v3/files", "POST"))
    assert posts == 3
    folders = {f["name"]: f for f in fake.files.values() if f["mimeType"].endswith("folder")}
    assert folders["11 - Noviembre"]["parents"] == [folders["2026"]["id"]]
    assert folders["2026"]["parents"] == [folders["Campañas"]["id"]]
    assert folders["Campañas"]["parents"] == [ROOT]
    again = campaign(ready)
    assert again.created is False and again.folder_id == first.folder_id  # type: ignore[attr-defined]
    assert len(fake.calls("/drive/v3/files", "POST")) == posts  # nada nuevo
    with ready.session_factory() as s:
        assert audit_actions(s).count("drive.campaign_folder_created") == 1


def test_F3_05_reutiliza_carpetas_existentes_aunque_no_haya_cache_local(
    ready: GoogleRuntime, fake: FakeGoogle
) -> None:
    fake.add_folder("CAMPANAS01", "Campañas", ROOT)
    fake.add_folder("ANIO202601", "2026", "CAMPANAS01")
    result = campaign(ready, 2026, 3)
    assert result.created is True  # type: ignore[attr-defined]
    assert len(fake.calls("/drive/v3/files", "POST")) == 1  # solo el mes
    names = [f["name"] for f in fake.files.values() if f["name"] == "Campañas"]
    assert len(names) == 1


def test_F3_05_dos_solicitudes_simultaneas_no_duplican(
    ready: GoogleRuntime, fake: FakeGoogle
) -> None:
    async def both() -> list[object]:
        return list(
            await asyncio.gather(
                DriveCampaignFolders(ready).ensure(2026, 12),
                DriveCampaignFolders(ready).ensure(2026, 12),
            )
        )

    a, b = asyncio.run(both())
    assert a.folder_id == b.folder_id  # type: ignore[attr-defined]
    assert sum(1 for f in fake.files.values() if f["name"] == "12 - Diciembre") == 1


def test_F3_05_valida_anio_mes_y_scope_drive_file(ready: GoogleRuntime, fake: FakeGoogle) -> None:
    for year, month in ((1999, 1), (2026, 0), (2026, 13)):
        with pytest.raises(ValidationAppError):
            campaign(ready, year, month)
    with ready.session_factory() as s:
        GoogleStateRepository(s).update(
            KEY_CONNECTION, scopes=["https://www.googleapis.com/auth/drive.readonly"]
        )
        s.commit()
    with pytest.raises(GoogleScopeMissingError):
        campaign(ready)
    assert not fake.calls("/drive/v3/files", "POST")


def test_F3_05_las_carpetas_creadas_quedan_dentro_del_arbol_y_se_sincronizan(
    ready: GoogleRuntime, fake: FakeGoogle
) -> None:
    result = campaign(ready)
    fake.add_file("IMG000060", "gancho.jpg", result.folder_id, JPEG + b"60")  # type: ignore[attr-defined]
    sync = asyncio.run(DriveSyncService(ready).sync(force_full=True))
    assert sync.nuevos == 4  # 3 del ejemplo + la de la carpeta de campaña
