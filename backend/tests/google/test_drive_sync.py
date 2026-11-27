"""Inventario de Drive, cambios, paginación, backoff y errores (F3-03, F3-06, F3-08, F3-09)."""

from __future__ import annotations

import asyncio
import threading
from typing import Any

import httpx
import pytest
from sqlalchemy import select

from app.integrations.google.api import GoogleApi
from app.integrations.google.constants import KEY_DRIVE_SYNC, SCOPE_DRIVE_READONLY
from app.integrations.google.errors import (
    DriveNotFoundError,
    GoogleApiError,
    GoogleNotConnectedError,
    GooglePermissionError,
    GoogleRateLimitError,
    GoogleReauthRequiredError,
    GoogleScopeMissingError,
    RootNotConfiguredError,
)
from app.integrations.google.runtime import GoogleRuntime
from app.models.content import ContentCategory, MediaFile
from app.models.enums import MediaStatus
from app.repositories.google_state_repository import GoogleStateRepository
from app.services.drive_catalog import DriveCatalogService
from app.services.drive_poller import GooglePoller
from app.services.drive_sync import (
    DriveSyncService,
    SyncBusyError,
    SyncResult,
    classify,
    derive_category,
)
from tests.google.fake_google import FakeGoogle, error_body, md5_of
from tests.google.helpers import F_BORD, F_EST, JPEG, ROOT, audit_actions, connect


def run_sync(runtime: GoogleRuntime, *, full: bool = False) -> SyncResult:
    return asyncio.run(DriveSyncService(runtime).sync(force_full=full))


def select_root(runtime: GoogleRuntime) -> None:
    asyncio.run(DriveCatalogService(runtime).select_root(ROOT, actor="panel", session_ref="abc"))


@pytest.fixture
def ready(runtime: GoogleRuntime) -> GoogleRuntime:
    connect(runtime)
    select_root(runtime)
    return runtime


def rows(runtime: GoogleRuntime) -> dict[str, MediaFile]:
    with runtime.session_factory() as s:
        found = {r.drive_file_id: r for r in s.scalars(select(MediaFile))}
        s.expunge_all()
        return found


def empty_changes(fake: FakeGoogle, page: str = "tok-1", new: str = "tok-2") -> None:
    fake.change_pages[page] = {"changes": [], "newStartPageToken": new}


# ===================================================================== carpeta raíz y exploración
def test_F3_03_la_raiz_la_elige_el_dueno_y_queda_en_settings(
    runtime: GoogleRuntime, fake: FakeGoogle
) -> None:
    connect(runtime)
    assert DriveCatalogService(runtime).root()["id"] is None
    data = asyncio.run(
        DriveCatalogService(runtime).select_root(ROOT, actor="panel", session_ref="abc")
    )
    assert data["id"] == ROOT and data["nombre"] == "Perchas"
    with runtime.session_factory() as s:
        assert "drive.root_selected" in audit_actions(s)


def test_F3_03_la_raiz_debe_ser_una_carpeta(runtime: GoogleRuntime, fake: FakeGoogle) -> None:
    connect(runtime)
    from app.core.errors import ValidationAppError

    with pytest.raises(ValidationAppError):
        asyncio.run(
            DriveCatalogService(runtime).select_root("IMG000001", actor="panel", session_ref=None)
        )


def test_F3_03_explorador_lista_subcarpetas_con_paginacion(
    runtime: GoogleRuntime, fake: FakeGoogle
) -> None:
    connect(runtime)
    fake.page_size_cap = 1  # Google devuelve páginas de 1: obliga a seguir nextPageToken
    rows_, total = asyncio.run(
        DriveCatalogService(runtime).browse(ROOT, include_docs=False, page=1, page_size=50)
    )
    assert total == 2
    assert [r["nombre"] for r in rows_] == ["01_Bordados", "02_Estampados"]
    assert rows_[0]["archivos"] == 1  # solo cuenta archivos directos
    pages = [r for r in fake.calls("/drive/v3/files") if "pageToken" in str(r.url)]
    assert pages, "se pidió la segunda página"


def test_F3_09_toda_consulta_de_listado_lleva_in_parents(
    ready: GoogleRuntime, fake: FakeGoogle
) -> None:
    run_sync(ready)
    queries = [
        r.url.params.get("q", "") for r in fake.calls("/drive/v3/files") if r.method == "GET"
    ]
    listed = [q for q in queries if q]
    assert listed and all(" in parents" in q for q in listed)


# ========================================================================== barrido completo
def test_F3_03_barrido_completo_clasifica_ignora_y_asigna_categoria(
    ready: GoogleRuntime, fake: FakeGoogle
) -> None:
    result = run_sync(ready)
    assert result.modo == "completa"
    assert (result.nuevos, result.ignorados, result.duplicados) == (3, 1, 0)
    inv = rows(ready)
    assert set(inv) == {"IMG000001", "IMG000002", "IMG000003"}  # el PDF no entra
    first = inv["IMG000001"]
    assert first.md5 == md5_of(JPEG + b"1") and first.status == MediaStatus.ACTIVO
    assert first.mime_type == "image/jpeg" and first.size_bytes == len(JPEG) + 1
    with ready.session_factory() as s:
        cats = {c.id: c for c in s.scalars(select(ContentCategory))}
    assert cats[first.category_id or 0].slug == "bordados"
    assert cats[inv["IMG000002"].category_id or 0].slug == "bordados"  # subcarpeta -> 1.er nivel
    assert cats[inv["IMG000003"].category_id or 0].slug == "estampados"
    assert cats[first.category_id or 0].drive_folder_id == F_BORD


def test_F3_03_el_inventario_se_audita_y_guarda_ultima_sincronizacion(
    ready: GoogleRuntime,
) -> None:
    run_sync(ready)
    with ready.session_factory() as s:
        assert "drive.sync" in audit_actions(s)
        state = GoogleStateRepository(s).get(KEY_DRIVE_SYNC)
    assert state["ultima_sincronizacion"] and state["start_page_token"] == "tok-1"
    status = DriveSyncService(ready).status()
    assert status["sincronizando"] is False and status["ultima_sincronizacion"]


def test_F3_03_sin_duplicados_por_md5(ready: GoogleRuntime, fake: FakeGoogle) -> None:
    fake.add_file("IMG000009", "gorra_copia.jpg", F_EST, JPEG + b"1")  # mismo contenido
    result = run_sync(ready)
    assert result.duplicados == 1 and result.nuevos == 3
    assert "IMG000009" not in rows(ready) or rows(ready)["IMG000009"].status != MediaStatus.ACTIVO
    again = run_sync(ready, full=True)
    assert again.nuevos == 0 and again.sin_cambios == 3
    assert sum(1 for r in rows(ready).values() if r.status == MediaStatus.ACTIVO) == 3


def test_F3_03_fileid_unico_resincronizar_no_duplica_filas(
    ready: GoogleRuntime, fake: FakeGoogle
) -> None:
    run_sync(ready)
    run_sync(ready, full=True)
    run_sync(ready, full=True)
    assert len(rows(ready)) == 3


def test_F3_06_no_aptos_por_tamano_declarado_antes_de_descargar(
    ready: GoogleRuntime, fake: FakeGoogle
) -> None:
    fake.add_file("IMG000010", "enorme.jpg", F_EST, JPEG, declared_size=31 * 1024 * 1024)
    result = run_sync(ready)
    assert result.no_aptos == 1
    assert rows(ready)["IMG000010"].status == MediaStatus.NO_APTO
    assert not any(
        "alt=media" in str(r.url) and "IMG000010" in str(r.url) for r in fake.requests
    )  # no se descargó nada para decidirlo


def test_F3_03_eliminados_se_marcan_no_se_borran(ready: GoogleRuntime, fake: FakeGoogle) -> None:
    run_sync(ready)
    del fake.files["IMG000003"]
    result = run_sync(ready, full=True)
    assert result.eliminados == 1
    inv = rows(ready)
    assert inv["IMG000003"].status == MediaStatus.ELIMINADO_EN_DRIVE  # la fila sigue ahí
    # reaparece -> se restaura
    fake.add_file("IMG000003", "estampado.jpg", F_EST, JPEG + b"3")
    result = run_sync(ready, full=True)
    assert result.cambiados == 1
    assert rows(ready)["IMG000003"].status == MediaStatus.ACTIVO


def test_F3_03_barrido_vacio_con_inventario_grande_no_marca_eliminados(
    ready: GoogleRuntime, fake: FakeGoogle
) -> None:
    for n in range(8):
        fake.add_file(f"BULK0000{n}", f"b{n}.jpg", F_EST, JPEG + bytes([n + 10]))
    run_sync(ready)
    fake.files = {k: v for k, v in fake.files.items() if k == ROOT}  # Drive «vacío»
    result = run_sync(ready, full=True)
    assert result.eliminados == 0 and "no se marc" in (result.aviso or "")


# ============================================================================ sondeo (changes)
def test_F3_03_sondeo_incremental_nuevo_cambiado_y_eliminado(
    ready: GoogleRuntime, fake: FakeGoogle
) -> None:
    run_sync(ready)
    new_raw = {
        "id": "IMG000020",
        "name": "nuevo.png",
        "mimeType": "image/png",
        "parents": [F_EST],
        "size": "70",
        "md5Checksum": md5_of(b"nuevo"),
        "modifiedTime": "2026-04-01T10:00:00.000Z",
        "imageMediaMetadata": {"width": 1000, "height": 1000},
    }
    changed_raw = dict(fake.files["IMG000001"])
    changed_raw["md5Checksum"] = md5_of(b"editado")
    changed_raw["modifiedTime"] = "2026-04-02T10:00:00.000Z"
    fake.change_pages["tok-1"] = {
        "changes": [
            {"fileId": "IMG000020", "removed": False, "file": new_raw},
            {"fileId": "IMG000001", "removed": False, "file": changed_raw},
            {"fileId": "IMG000003", "removed": True},
        ],
        "newStartPageToken": "tok-2",
    }
    result = run_sync(ready)
    assert result.modo == "incremental"
    assert (result.nuevos, result.cambiados, result.eliminados) == (1, 1, 1)
    inv = rows(ready)
    assert inv["IMG000020"].status == MediaStatus.ACTIVO
    assert inv["IMG000001"].md5 == md5_of(b"editado")
    assert inv["IMG000003"].status == MediaStatus.ELIMINADO_EN_DRIVE
    with ready.session_factory() as s:
        assert GoogleStateRepository(s).get(KEY_DRIVE_SYNC)["start_page_token"] == "tok-2"


def test_F3_03_changes_list_pagina_con_nextpagetoken(
    ready: GoogleRuntime, fake: FakeGoogle
) -> None:
    run_sync(ready)
    fake.change_pages["tok-1"] = {"changes": [], "nextPageToken": "pg-2"}
    gone = {"fileId": "IMG000003", "removed": True}
    fake.change_pages["pg-2"] = {"changes": [gone], "newStartPageToken": "tok-9"}
    result = run_sync(ready)
    assert result.revisados == 1 and result.eliminados == 1
    with ready.session_factory() as s:
        assert GoogleStateRepository(s).get(KEY_DRIVE_SYNC)["start_page_token"] == "tok-9"


def test_F3_03_archivo_papelera_o_movido_fuera_de_la_raiz_queda_inaccesible(
    ready: GoogleRuntime, fake: FakeGoogle
) -> None:
    run_sync(ready)
    trashed = dict(fake.files["IMG000001"], trashed=True)
    moved = dict(fake.files["IMG000003"], parents=["OTRACARPETA1"])
    fake.change_pages["tok-1"] = {
        "changes": [
            {"fileId": "IMG000001", "removed": False, "file": trashed},
            {"fileId": "IMG000003", "removed": False, "file": moved},
        ],
        "newStartPageToken": "tok-2",
    }
    result = run_sync(ready)
    assert result.eliminados == 2
    assert all(
        r.status == MediaStatus.ELIMINADO_EN_DRIVE
        for k, r in rows(ready).items()
        if k != "IMG000002"
    )


def test_F3_03_cambio_estructural_dispara_barrido_completo(
    ready: GoogleRuntime, fake: FakeGoogle
) -> None:
    run_sync(ready)
    fake.add_folder("FNUEVA001", "03_Dotaciones", ROOT)
    fake.add_file("IMG000030", "uniforme.jpg", "FNUEVA001", JPEG + b"30")
    fake.change_pages["tok-1"] = {
        "changes": [{"fileId": "FNUEVA001", "removed": False, "file": fake.files["FNUEVA001"]}],
        "newStartPageToken": "tok-2",
    }
    result = run_sync(ready)
    assert result.modo == "completa" and result.nuevos == 1


def test_F3_03_si_el_sondeo_falla_se_hace_barrido_completo(
    ready: GoogleRuntime, fake: FakeGoogle
) -> None:
    run_sync(ready)
    fake.change_pages.clear()  # tok-1 ya no existe -> 400 de Google
    result = run_sync(ready)
    assert result.modo == "completa"


def test_F3_03_cambios_fuera_del_arbol_se_ignoran(ready: GoogleRuntime, fake: FakeGoogle) -> None:
    run_sync(ready)
    foreign = {
        "id": "AJENO00001",
        "name": "otro.jpg",
        "mimeType": "image/jpeg",
        "parents": ["OTRACARPETA1"],
        "md5Checksum": md5_of(b"x"),
        "size": "1",
    }
    fake.change_pages["tok-1"] = {
        "changes": [{"fileId": "AJENO00001", "removed": False, "file": foreign}],
        "newStartPageToken": "tok-2",
    }
    result = run_sync(ready)
    assert result.nuevos == 0 and "AJENO00001" not in rows(ready)


# ============================================================================ errores y backoff
def test_F3_03_backoff_ante_429_403_ratelimit_y_5xx_y_luego_exito(
    ready: GoogleRuntime, fake: FakeGoogle, sleeps: list[float]
) -> None:
    def is_list(r: httpx.Request) -> bool:
        return r.url.path == "/drive/v3/files" and r.method == "GET"

    fake.inject(is_list, lambda r: httpx.Response(429, headers={"retry-after": "3"}))
    fake.inject(is_list, lambda r: httpx.Response(403, json=error_body(403, "rateLimitExceeded")))
    fake.inject(is_list, lambda r: httpx.Response(503, json=error_body(503, "backendError")))
    result = run_sync(ready)
    assert result.nuevos == 3  # terminó pese a los tres fallos
    assert len(sleeps) == 3 and sleeps[0] >= 3  # respeta Retry-After
    assert sleeps[1] >= 2 and sleeps[2] >= 4  # exponencial: 2^n + aleatorio
    assert all(s <= 32 for s in sleeps)


def test_F3_03_backoff_agotado_lanza_error_claro_sin_cuerpo_de_google(
    ready: GoogleRuntime, fake: FakeGoogle
) -> None:
    fake.inject(
        lambda r: r.url.path == "/drive/v3/files",
        lambda r: httpx.Response(403, json=error_body(403, "rateLimitExceeded")),
        times=99,
    )
    with pytest.raises(GoogleRateLimitError) as info:
        run_sync(ready)
    assert "mensaje interno" not in info.value.message


def test_F3_03_5xx_persistente_es_error_de_api(ready: GoogleRuntime, fake: FakeGoogle) -> None:
    fake.inject(lambda r: "/drive/v3/" in str(r.url), lambda r: httpx.Response(500), times=99)
    with pytest.raises(GoogleApiError):
        run_sync(ready)
    with ready.session_factory() as s:
        assert GoogleStateRepository(s).get(KEY_DRIVE_SYNC)["error"]


def test_F3_03_401_renueva_el_token_una_vez(ready: GoogleRuntime, fake: FakeGoogle) -> None:
    fake.inject(
        lambda r: r.url.path == "/drive/v3/changes/startPageToken",
        lambda r: httpx.Response(401, json=error_body(401, "authError")),
    )
    result = run_sync(ready)
    assert result.nuevos == 3
    assert len(fake.token_posts) >= 2  # un segundo access token tras el 401


def test_F3_04_401_persistente_pide_reconectar(ready: GoogleRuntime, fake: FakeGoogle) -> None:
    fake.inject(
        lambda r: "/drive/v3/" in str(r.url),
        lambda r: httpx.Response(401, json=error_body(401, "authError")),
        times=99,
    )
    with pytest.raises(GoogleReauthRequiredError):
        run_sync(ready)


def test_F3_04_invalid_grant_durante_el_sondeo_notifica_y_el_job_no_lanza(
    ready: GoogleRuntime, fake: FakeGoogle
) -> None:
    fake.invalid_grant = True
    ready.auth.clear_cache()  # el access token en memoria ya no sirve
    assert DriveSyncService(ready).run_poll_job() is None
    with ready.session_factory() as s:
        from tests.google.helpers import notifications

        assert any(n.title == "Vuelva a conectar Google Drive" for n in notifications(s))


def test_F3_03_404_y_403_se_traducen_a_errores_de_dominio(
    ready: GoogleRuntime, fake: FakeGoogle
) -> None:
    async def get(file_id: str) -> Any:
        async with ready.open_http() as http:
            return await GoogleApi(http, ready.auth, ready.sleep).get_file(file_id)

    with pytest.raises(DriveNotFoundError):
        asyncio.run(get("NOEXISTE001"))
    fake.inject(
        lambda r: "IMG000001" in str(r.url),
        lambda r: httpx.Response(403, json=error_body(403, "forbidden")),
    )
    with pytest.raises(GooglePermissionError):
        asyncio.run(get("IMG000001"))


def test_F3_09_fileid_con_comillas_o_caracteres_raros_se_rechaza(ready: GoogleRuntime) -> None:
    from app.core.errors import ValidationAppError

    async def listing(parent: str) -> Any:
        async with ready.open_http() as http:
            await GoogleApi(http, ready.auth, ready.sleep).list_children_page(parent)

    for bad in ("x' or '1'='1", "a/b/c/d/e", "..%2f..", "id con espacio"):
        with pytest.raises(ValidationAppError):
            asyncio.run(listing(bad))


def test_F3_02_sin_scope_o_sin_raiz_no_se_sincroniza(
    runtime: GoogleRuntime, fake: FakeGoogle
) -> None:
    with pytest.raises(GoogleNotConnectedError):
        run_sync(runtime)
    connect(runtime)
    with pytest.raises(RootNotConfiguredError):
        run_sync(runtime)
    connect(runtime)
    with runtime.session_factory() as s:
        repo = GoogleStateRepository(s)
        conn = repo.get("google.connection")
        conn["scopes"] = ["https://www.googleapis.com/auth/drive.file"]
        repo.put("google.connection", conn)
        s.commit()
    with pytest.raises(GoogleScopeMissingError):
        run_sync(runtime)
    assert SCOPE_DRIVE_READONLY.endswith("drive.readonly")


def test_F3_03_una_sola_sincronizacion_a_la_vez(ready: GoogleRuntime) -> None:
    assert ready.sync_lock.acquire(blocking=False)
    try:
        with pytest.raises(SyncBusyError):
            run_sync(ready)
        assert DriveSyncService(ready).status()["sincronizando"] is True
    finally:
        ready.sync_lock.release()


def test_F3_03_el_trabajo_de_sondeo_para_el_scheduler_no_lanza(
    ready: GoogleRuntime, fake: FakeGoogle
) -> None:
    result = DriveSyncService(ready).run_poll_job()
    assert result is not None and result.nuevos == 3
    empty_changes(fake)
    again = DriveSyncService(ready).run_poll_job()
    assert again is not None and again.modo == "incremental"
    fake.inject(lambda r: "/drive/v3/" in str(r.url), lambda r: httpx.Response(500), times=99)
    assert DriveSyncService(ready).run_poll_job() is None  # error: se registra, no se propaga


def test_F3_03_poller_ejecuta_los_pasos_y_se_registra_en_el_scheduler(
    ready: GoogleRuntime, fake: FakeGoogle
) -> None:
    from apscheduler.schedulers.background import BackgroundScheduler

    from app.services.drive_poller import JOB_ID, register_google_jobs

    summary = GooglePoller(ready).run_once()
    assert summary.drive is True and summary.master_doc is False and summary.calendar is False
    scheduler = BackgroundScheduler()
    poller = register_google_jobs(scheduler, ready, interval_minutes=5)
    job = scheduler.get_job(JOB_ID)
    assert job is not None and job.max_instances == 1 and job.coalesce is True
    assert isinstance(poller, GooglePoller)


# ============================================================================ utilidades puras
@pytest.mark.parametrize(
    ("folder", "mapping", "expected"),
    [
        ("01_Bordados", {}, ("bordados", "Bordados")),
        ("02 - Estampados", {}, ("estampados", "Estampados")),
        ("Camisas y Polos", {}, ("camisas_polos", "Camisas y Polos")),
        ("Línea Premium", {}, ("linea_premium", "Línea Premium")),
        ("Línea Premium", {"Línea Premium": "premium"}, ("premium", "Línea Premium")),
        ("Cosas", {"cosas": "otros_productos"}, ("otros_productos", "Cosas")),
        ("Cosas", {"cosas": "NO VÁLIDO!"}, ("cosas", "Cosas")),
    ],
)
def test_F3_03_categoria_segun_carpeta_de_primer_nivel(
    folder: str, mapping: dict[str, str], expected: tuple[str, str]
) -> None:
    assert derive_category(folder, mapping) == expected


def test_F3_03_mapeo_de_categorias_configurable(ready: GoogleRuntime, fake: FakeGoogle) -> None:
    DriveCatalogService(ready).set_category_map(
        {"01_Bordados": "bordado_premium"}, actor="panel", session_ref=None
    )
    run_sync(ready)
    with ready.session_factory() as s:
        slugs = {c.slug for c in s.scalars(select(ContentCategory))}
    assert "bordado_premium" in slugs and "bordados" not in slugs


def test_F3_03_solo_imagenes_y_videos_compatibles_se_clasifican() -> None:
    from app.integrations.google.api import DriveItem

    def item(mime: str) -> DriveItem:
        return DriveItem("ID00000001", "x", mime)

    assert classify(item("image/jpeg")) == "image"
    assert classify(item("video/mp4")) == "video"
    for other in ("image/svg+xml", "image/gif", "application/pdf", "text/html", "video/x-msvideo"):
        assert classify(item(other)) is None


def test_F3_03_nombres_de_drive_se_guardan_saneados(ready: GoogleRuntime, fake: FakeGoogle) -> None:
    fake.add_file("IMG000040", "../../x‮gpj.exe\x00.jpg", F_EST, JPEG + b"40")
    run_sync(ready)
    name = rows(ready)["IMG000040"].name
    assert "/" not in name and "\\" not in name and "‮" not in name and "\x00" not in name


def test_F3_03_hilos_no_comparten_el_candado_del_inventario(ready: GoogleRuntime) -> None:
    results: list[bool] = []

    def attempt() -> None:
        results.append(ready.sync_lock.acquire(blocking=False))

    ready.sync_lock.acquire()
    t = threading.Thread(target=attempt)
    t.start()
    t.join()
    ready.sync_lock.release()
    assert results == [False]


def test_P22_las_carpetas_asistidas_no_entran_al_inventario(
    ready: GoogleRuntime, fake: FakeGoogle
) -> None:
    """«Para WhatsApp» y «Para TikTok» (primer nivel) se excluyen del barrido y del sondeo."""
    fake.add_folder("FWA000001", "Para WhatsApp", ROOT)
    fake.add_folder("FTT000001", "Para TikTok", ROOT)
    fake.add_file("IMGWA0001", "paquete.jpg", "FWA000001", JPEG + b"wa")
    fake.add_file("IMGTT0001", "paquete2.jpg", "FTT000001", JPEG + b"tt")
    run_sync(ready, full=True)
    found = rows(ready)
    assert "IMGWA0001" not in found and "IMGTT0001" not in found
    assert "IMG000001" in found  # el contenido normal sigue entrando
    with ready.session_factory() as s:
        folders = GoogleStateRepository(s).get("google.drive.folders").get("items", {})
    assert "FWA000001" not in folders and "FTT000001" not in folders
    # Una subcarpeta con ese nombre NO en el primer nivel sigue siendo contenido normal.
    fake.add_folder("FSUBWA001", "Para WhatsApp", F_BORD)
    fake.add_file("IMGSUB001", "x.jpg", "FSUBWA001", JPEG + b"sub")
    run_sync(ready, full=True)
    assert "IMGSUB001" in rows(ready)
