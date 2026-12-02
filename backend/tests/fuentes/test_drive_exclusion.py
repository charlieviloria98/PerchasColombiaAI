"""«Fuentes autorizadas» no es contenido: la sincronización de Drive no la toma como categoría."""

from __future__ import annotations

import asyncio

from sqlalchemy import select

from app.fuentes.constants import FUENTES_FOLDER
from app.fuentes.runtime import FuentesRuntime
from app.models.content import ContentCategory, MediaFile
from app.services.drive_catalog import DriveCatalogService
from app.services.drive_sync import DriveSyncService
from app.services.drive_tree import ASSISTED_FOLDER_NAMES, is_assisted_folder
from tests.composio.fake_drive import FakeDrive
from tests.fuentes.fakes import make_jpeg
from tests.google.helpers import F_BORD, ROOT


def test_la_carpeta_de_fuentes_se_trata_como_asistida_solo_en_primer_nivel() -> None:
    assert FUENTES_FOLDER.casefold() in ASSISTED_FOLDER_NAMES
    assert {"para whatsapp", "para tiktok"} <= ASSISTED_FOLDER_NAMES  # lo anterior se conserva
    assert is_assisted_folder("Fuentes autorizadas", True)
    assert is_assisted_folder("  FUENTES AUTORIZADAS ", True)
    assert not is_assisted_folder("Fuentes autorizadas", False)


def test_la_sincronizacion_completa_la_excluye(ready: FuentesRuntime, drive: FakeDrive) -> None:
    drive.add_folder(F_BORD, "01_Bordados", ROOT)
    drive.add_file("IMG000001", "gorra.jpg", F_BORD, make_jpeg(), width=1200, height=1000)
    drive.add_folder("FFUENTES01", "Fuentes autorizadas", ROOT)
    drive.add_folder("FFUENTES02", "Instagram - ana", "FFUENTES01")
    drive.add_file("IMGFUENTE1", "2027-02-14 Instagram abc.jpg", "FFUENTES02", make_jpeg(90))
    runtime = ready.google
    asyncio.run(DriveCatalogService(runtime).select_root(ROOT, actor="panel", session_ref="t"))
    asyncio.run(DriveSyncService(runtime).sync(force_full=True))
    with runtime.session_factory() as session:
        files = {m.drive_file_id for m in session.scalars(select(MediaFile))}
        categories = {c.name for c in session.scalars(select(ContentCategory))}
    assert "IMG000001" in files and "IMGFUENTE1" not in files
    assert not any("fuentes" in name.lower() for name in categories)
