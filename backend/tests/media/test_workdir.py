"""WorkDir: confinamiento, nombres UUID, cuotas y limpieza (F4-01, F4-02, T-26, T-29)."""

from __future__ import annotations

import os
import re
import shutil
import unicodedata
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import NamedTuple

import pytest

from app.core.clock import FixedClock
from app.media import (
    MediaAdapter,
    MediaLimits,
    MediaRejectedError,
    PathConfinementError,
    WorkDir,
    sanitize_display_name,
    sweep_orphans,
)
from tests.media.helpers import make_marked_image, save_image

UUID_JPG = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\.jpg$")

MALICIOUS_NAMES = [
    r"..\..\AppData\Roaming\Microsoft\evil.lnk",
    r"C:\x",
    r"\\servidor\recurso\foto.jpg",
    "foto.jpg:stream",
    "CON.jpg",
    "NUL",
    "foto.jpg.",
    "foto.jpg ",
    "a" * 300 + ".jpg",
    "\u202egpj.exe",
    "../../etc/passwd",
    "/etc/passwd",
    "foto\x00.jpg",
    "COM1",
    r"%APPDATA%\evil.jpg",
]


@pytest.mark.parametrize("name", MALICIOUS_NAMES)
def test_F4_01_nombre_malicioso_de_drive_nunca_forma_parte_de_la_ruta(
    tmp_path: Path, src_dir: Path, workdir: WorkDir, adapter: MediaAdapter, name: str
) -> None:
    source = save_image(src_dir / "origen.jpg", make_marked_image((400, 300)))
    result = adapter.adapt(source, "instagram_feed_image", original_name=name)
    assert result.ok
    assert result.output_path is not None
    assert result.output_path.parent == workdir.root
    assert result.output_path.resolve().is_relative_to(workdir.root)
    assert UUID_JPG.match(result.output_path.name)
    # El nombre original solo es texto saneado.
    assert result.source_name is not None
    assert len(result.source_name) <= 255
    assert not re.search("[\u0000-\u001f\u202a-\u202e]", result.source_name)
    assert unicodedata.is_normalized("NFC", result.source_name)
    # Nada se escribió fuera del directorio de trabajo.
    assert sorted(p.name for p in tmp_path.iterdir()) == ["origen", "trabajo"]
    assert [p.name for p in src_dir.iterdir()] == ["origen.jpg"]


@pytest.mark.parametrize(
    "escape",
    [r"..\..\evil.lnk", "../../etc/passwd", r"C:\Windows\win.ini", "/etc/passwd", ".."],
)
def test_F4_01_resolve_inside_rechaza_rutas_que_escapan(workdir: WorkDir, escape: str) -> None:
    if os.name != "nt" and ("\\" in escape):
        pytest.skip("la barra invertida y las unidades C:\\ solo son separadores en Windows")
    with pytest.raises(PathConfinementError):
        workdir.resolve_inside(workdir.root / escape if not Path(escape).is_absolute() else escape)


def test_F4_01_resolve_inside_acepta_rutas_internas(workdir: WorkDir) -> None:
    assert workdir.resolve_inside(workdir.root / "x.jpg") == workdir.root / "x.jpg"


@pytest.mark.parametrize("ext", ["exe", "lnk", "jpg/../x", "..\\x", "", "svg", "gif"])
def test_F4_01_new_path_solo_acepta_extensiones_de_la_lista_blanca(
    workdir: WorkDir, ext: str
) -> None:
    with pytest.raises(MediaRejectedError):
        workdir.new_path(ext)


@pytest.mark.parametrize("ext", ["jpg", "png", "webp", "mp4", "mov", ".JPG"])
def test_F4_01_new_path_genera_uuid(workdir: WorkDir, ext: str) -> None:
    path = workdir.new_path(ext)
    assert path.parent == workdir.root
    assert re.match(r"^[0-9a-f-]{36}\.(jpg|png|webp|mp4|mov)$", path.name)
    assert workdir.new_path(ext) != path


def test_sanitize_display_name() -> None:
    name = sanitize_display_name("Cafe\u0301\u202e\x07\u200b.jpg" + "x" * 400)
    assert name.startswith("Caf\u00e9.jpg")
    assert len(name) == 255
    assert "\u202e" not in name


# ----------------------------------------------------------------- limpieza
def test_context_manager_borra_el_directorio_de_la_sesion(tmp_path: Path) -> None:
    with WorkDir.session(tmp_path / "t") as wd:
        (wd.root / wd.new_path("jpg").name).write_bytes(b"x")
        root = wd.root
        assert root.is_dir()
    assert not root.exists()


def test_context_manager_borra_aun_con_excepcion(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError), WorkDir.session(tmp_path / "t") as wd:
        wd.new_path("png").write_bytes(b"x")
        root = wd.root
        raise RuntimeError("fallo")
    assert not root.exists()


def test_cleanup_de_directorio_no_propio_solo_borra_nombres_uuid(tmp_path: Path) -> None:
    wd = WorkDir(tmp_path / "t")
    mine = wd.new_path("jpg")
    mine.write_bytes(b"x")
    other = wd.root / "importante.txt"
    other.write_text("no tocar")
    wd.cleanup()
    assert not mine.exists()
    assert other.exists()


class _Entries(NamedTuple):
    old_dir: Path
    old_file: Path
    new_file: Path
    foreign: Path


def test_sweep_orphans_borra_solo_uuid_antiguos(tmp_path: Path) -> None:
    clock = FixedClock(datetime(2026, 11, 26, 12, 0, tzinfo=UTC))
    base = tmp_path / "tmp"
    base.mkdir()
    old_dir = base / "0f8fad5b-d9cb-469f-a165-70867728950e"
    old_dir.mkdir()
    (old_dir / "a.jpg").write_bytes(b"x")
    old_file = base / "7c9e6679-7425-40de-944b-e07fc1f90ae7.mp4"
    old_file.write_bytes(b"x")
    new_file = base / "16fd2706-8baf-433b-82eb-8c7fada847da.jpg"
    new_file.write_bytes(b"x")
    foreign = base / "notas.txt"
    foreign.write_text("mio")
    old = clock.now().timestamp() - 3 * 24 * 3600
    for p in (old_dir, old_file, foreign):
        os.utime(p, (old, old))
    recent = clock.now().timestamp() - 3600
    os.utime(new_file, (recent, recent))

    removed = sweep_orphans(base, max_age=timedelta(hours=24), clock=clock)

    assert sorted(p.name for p in removed) == sorted([old_dir.name, old_file.name])
    assert not old_dir.exists()
    assert not old_file.exists()
    assert new_file.exists()
    assert foreign.exists()
    assert sweep_orphans(tmp_path / "no_existe") == []


def test_sweep_orphans_usa_antiguedad_configurable(tmp_path: Path) -> None:
    clock = FixedClock(datetime(2026, 11, 26, tzinfo=UTC))
    f = tmp_path / "16fd2706-8baf-433b-82eb-8c7fada847da.jpg"
    f.write_bytes(b"x")
    t = clock.now().timestamp() - 7200
    os.utime(f, (t, t))
    assert sweep_orphans(tmp_path, max_age=timedelta(hours=3), clock=clock) == []
    assert sweep_orphans(tmp_path, max_age=timedelta(hours=1), clock=clock) == [f]


# ------------------------------------------------------------------- cuotas
class _Usage(NamedTuple):
    total: int
    used: int
    free: int


def test_F4_02_poco_espacio_libre_aplaza_el_trabajo(
    src_dir: Path,
    workdir: WorkDir,
    adapter: MediaAdapter,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(shutil, "disk_usage", lambda _p: _Usage(10**12, 10**12 - 10**9, 10**9))
    with pytest.raises(MediaRejectedError, match="espacio libre"):
        workdir.check_capacity(MediaLimits())
    source = save_image(src_dir / "a.jpg", make_marked_image((200, 200)))
    result = adapter.adapt(source, "instagram_feed_image")
    assert not result.ok
    assert "espacio libre" in (result.reason or "")
    assert list(workdir.root.iterdir()) == []


def test_F4_02_cuota_del_directorio_de_trabajo(workdir: WorkDir) -> None:
    workdir.new_path("jpg").write_bytes(b"x" * 100)
    with pytest.raises(MediaRejectedError, match="cuota"):
        workdir.check_capacity(MediaLimits(workdir_quota_bytes=50, min_free_bytes=0))
    workdir.check_capacity(MediaLimits(workdir_quota_bytes=10_000, min_free_bytes=0))


# --------------------------------------------------------------- ruta de FFmpeg (P-02/P-03)
def test_P02_locate_no_ejecuta_ffmpeg_plantado_en_el_directorio_actual(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.media import MediaToolError, MediaTools

    cwd = tmp_path / "cwd"
    cwd.mkdir()
    (cwd / "ffmpeg.exe").write_bytes(b"MZ")
    (cwd / "ffprobe.exe").write_bytes(b"MZ")
    (cwd / "ffmpeg").write_bytes(b"x")
    (cwd / "ffprobe").write_bytes(b"x")
    monkeypatch.chdir(cwd)
    monkeypatch.delenv("PERCHAS_FFMPEG_DIR", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "sin_winget"))
    monkeypatch.setenv("PATH", f"{cwd}{os.pathsep}.{os.pathsep}relativo")
    with pytest.raises(MediaToolError):
        MediaTools.find()  # la búsqueda (la usa el registro de huellas) ignora el cwd


def test_P02_locate_usa_perchas_ffmpeg_dir_con_ruta_absoluta(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.media import MediaTools

    herramientas = tmp_path / "bin"
    herramientas.mkdir()
    suffix = ".exe" if os.name == "nt" else ""
    for name in ("ffmpeg", "ffprobe"):
        (herramientas / f"{name}{suffix}").write_bytes(b"x")
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    (cwd / f"ffmpeg{suffix}").write_bytes(b"x")
    monkeypatch.chdir(cwd)
    monkeypatch.setenv("PERCHAS_FFMPEG_DIR", str(herramientas))
    monkeypatch.setenv("PATH", "")
    tools = MediaTools.find()
    assert tools.ffmpeg.parent == herramientas.resolve()
    assert tools.ffmpeg.is_absolute()
