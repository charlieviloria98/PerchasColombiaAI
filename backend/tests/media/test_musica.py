"""Música de fondo con FFmpeg real: limpieza de canciones, biblioteca y mezcla con el video."""

from __future__ import annotations

import dataclasses
import io
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy.orm import sessionmaker

from app.core.clock import FixedClock
from app.core.errors import ConflictError, NotFoundError, ValidationAppError
from app.media import MediaTools
from app.media.music import MusicProcessor, detect_audio_format
from app.media.process import sha256_file
from app.media.results import AdaptationResult, AdaptStatus
from app.music.library import MusicLibrary, Song
from app.music.mixing import BackgroundMusic
from app.wiring.media_store import AdaptedMediaStore
from tests.media.helpers import ffprobe_json, make_video, run_ffmpeg

NOW = datetime(2027, 2, 15, 11, 0, tzinfo=UTC)


@pytest.fixture(scope="module")
def songs(tools: MediaTools, tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    d = tmp_path_factory.mktemp("canciones")
    run_ffmpeg(
        tools,
        [
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=3",
            "-c:a",
            "libmp3lame",
            str(d / "a.mp3"),
        ],
    )
    run_ffmpeg(
        tools,
        ["-f", "lavfi", "-i", "sine=frequency=660:duration=3", "-c:a", "aac", str(d / "b.m4a")],
    )
    run_ffmpeg(
        tools,
        [
            "-f",
            "lavfi",
            "-i",
            "color=red:size=32x32:duration=1",
            "-frames:v",
            "1",
            str(d / "tapa.jpg"),
        ],
    )
    run_ffmpeg(
        tools,
        ["-i", str(d / "a.mp3"), "-i", str(d / "tapa.jpg"), "-map", "0", "-map", "1", "-c", "copy",
         "-id3v2_version", "3", "-metadata", "title=Secreto", "-disposition:v", "attached_pic",
         str(d / "con_tapa.mp3")],
    )  # fmt: skip
    run_ffmpeg(
        tools,
        ["-i", str(d / "b.m4a"), "-i", str(d / "tapa.jpg"), "-map", "0", "-map", "1", "-c", "copy",
         "-disposition:v", "attached_pic", str(d / "con_tapa.m4a")],
    )  # fmt: skip
    return {
        "mp3": d / "a.mp3",
        "m4a": d / "b.m4a",
        "mp3_tapa": d / "con_tapa.mp3",
        "m4a_tapa": d / "con_tapa.m4a",
        "jpg": d / "tapa.jpg",
    }


@pytest.fixture
def library(tools: MediaTools, tmp_path: Path) -> MusicLibrary:
    return MusicLibrary(tmp_path / "musica", MusicProcessor(tools), FixedClock(NOW))


def _upload(library: MusicLibrary, path: Path, name: str | None = None) -> Song:
    return library.add(io.BytesIO(path.read_bytes()), name or path.name)


# ================================================================== detección por bytes
def test_detecta_el_tipo_de_cancion_por_su_contenido() -> None:
    assert detect_audio_format(b"ID3\x04\x00") == "mp3"
    assert detect_audio_format(b"\xff\xfb\x90\x00") == "mp3"
    assert detect_audio_format(b"\x00\x00\x00\x1cftypM4A \x00\x00") == "m4a"
    assert detect_audio_format(b"\x00\x00\x00\x14ftypqt  ") is None
    assert detect_audio_format(b"MZ\x90\x00") is None
    assert detect_audio_format(b"%PDF-1.7") is None


# ================================================================== biblioteca
@pytest.mark.parametrize("key", ["mp3", "m4a", "mp3_tapa", "m4a_tapa"])
def test_sube_mp3_y_m4a_y_les_quita_la_caratula_y_las_etiquetas(
    library: MusicLibrary, songs: dict[str, Path], tools: MediaTools, key: str
) -> None:
    song = _upload(library, songs[key], "Mi canción.mp3")
    assert song.nombre == "Mi canción"
    assert song.formato == ("mp3" if key.startswith("mp3") else "m4a")
    assert 2.5 < song.duracion_s < 3.5
    assert song.path.name == f"{song.id}.{song.formato}"
    info = ffprobe_json(tools, song.path)
    assert [s["codec_type"] for s in info["streams"]] == ["audio"]
    assert "Secreto" not in str(info.get("format", {}).get("tags", {}))
    assert [s.id for s in library.list()] == [song.id]


def test_la_misma_cancion_no_se_guarda_dos_veces(
    library: MusicLibrary, songs: dict[str, Path]
) -> None:
    first = _upload(library, songs["mp3"], "uno.mp3")
    second = _upload(library, songs["mp3"], "dos.mp3")
    assert first.id == second.id and len(library.list()) == 1


@pytest.mark.parametrize("key", ["jpg"])
def test_rechaza_lo_que_no_es_una_cancion(
    library: MusicLibrary, songs: dict[str, Path], key: str
) -> None:
    with pytest.raises(ValidationAppError, match="MP3 o M4A"):
        _upload(library, songs[key])
    assert library.list() == []
    assert not any(library.root.glob("subida-*")) and not any(library.root.glob("limpia-*"))


def test_rechaza_un_mp3_falso_y_uno_vacio(library: MusicLibrary) -> None:
    with pytest.raises(ValidationAppError):
        library.add(io.BytesIO(b"ID3" + b"\x00" * 4000), "falso.mp3")
    with pytest.raises(ValidationAppError, match="vacío"):
        library.add(io.BytesIO(b""), "vacio.mp3")
    assert library.list() == []


def test_rechaza_una_cancion_demasiado_grande(tools: MediaTools, tmp_path: Path) -> None:
    from app.media.music import MusicLimits

    small = MusicLibrary(
        tmp_path / "musica",
        MusicProcessor(tools, limits=MusicLimits(max_bytes=1000)),
        FixedClock(NOW),
    )
    with pytest.raises(ValidationAppError, match="pesa más"):
        small.add(io.BytesIO(b"ID3" + b"\x00" * 5000), "grande.mp3")


def test_quitar_una_cancion(library: MusicLibrary, songs: dict[str, Path]) -> None:
    song = _upload(library, songs["m4a"])
    library.delete(song.id)
    assert library.list() == [] and not song.path.exists()
    with pytest.raises(NotFoundError):
        library.delete(song.id)
    assert library.get("../../etc") is None


def test_un_metadato_manipulado_no_lleva_fuera_de_la_carpeta(
    library: MusicLibrary, songs: dict[str, Path]
) -> None:
    song = _upload(library, songs["mp3"])
    meta = library.root / f"{song.id}.json"
    meta.write_text(meta.read_text(encoding="utf-8").replace('"mp3"', '"../x"'), encoding="utf-8")
    assert library.get(song.id) is None


# ================================================================== mezcla
@pytest.fixture
def store(tmp_path: Path) -> AdaptedMediaStore:
    return AdaptedMediaStore(tmp_path / "adaptadas", FixedClock(NOW), sessionmaker())


def _register(store: AdaptedMediaStore, video: Path) -> str:
    copy = store.root / "base.mp4"
    copy.write_bytes(video.read_bytes())
    digest = sha256_file(copy)
    store.register(
        AdaptationResult(
            status=AdaptStatus.ADAPTED,
            profile_key="facebook_video",
            output_path=copy,
            sha256=digest,
            mime_type="video/mp4",
        )
    )
    return digest


@pytest.mark.parametrize(("audio", "keep"), [(True, True), (True, False), (False, True)])
def test_pone_la_cancion_en_el_video_sin_recodificar_la_imagen(
    tools: MediaTools,
    tmp_path: Path,
    store: AdaptedMediaStore,
    library: MusicLibrary,
    songs: dict[str, Path],
    audio: bool,
    keep: bool,
) -> None:
    video = make_video(tools, tmp_path / "v.mp4", duration=6, audio=audio)
    base = _register(store, video)
    song = _upload(library, songs["mp3"])  # 3 s: se repite hasta cubrir los 6 s
    music = BackgroundMusic(store, library, MusicProcessor(tools))
    result = music.mix(base, song, profile_key="facebook_video", volume=40, keep_original=keep)
    assert result.sha256 != base
    found = store.find(result.sha256)
    assert found is not None and found.kind == "video"
    info = ffprobe_json(tools, found.path)
    kinds = sorted(s["codec_type"] for s in info["streams"])
    assert kinds == ["audio", "video"]
    audio_stream = next(s for s in info["streams"] if s["codec_type"] == "audio")
    assert audio_stream["codec_name"] == "aac"
    assert abs(float(info["format"]["duration"]) - 6.0) < 0.3
    base_video = next(
        s for s in ffprobe_json(tools, video)["streams"] if s["codec_type"] == "video"
    )
    new_video = next(s for s in info["streams"] if s["codec_type"] == "video")
    assert new_video["codec_name"] == base_video["codec_name"]
    assert (new_video["width"], new_video["height"]) == (base_video["width"], base_video["height"])
    assert store.find(base) is not None  # la copia sin música se conserva
    assert not list(store.root.glob("*-*-*-*-*.mp4"))  # sin temporales


def test_m4a_tambien_se_mezcla(
    tools: MediaTools,
    tmp_path: Path,
    store: AdaptedMediaStore,
    library: MusicLibrary,
    songs: dict[str, Path],
) -> None:
    base = _register(store, make_video(tools, tmp_path / "v.mp4", duration=4))
    song = _upload(library, songs["m4a_tapa"])
    music = BackgroundMusic(store, library, MusicProcessor(tools))
    result = music.mix(base, song, profile_key=None, volume=100, keep_original=False)
    assert music.is_video(result.sha256)


def test_sin_la_copia_base_no_se_mezcla(
    tools: MediaTools, store: AdaptedMediaStore, library: MusicLibrary, songs: dict[str, Path]
) -> None:
    song = _upload(library, songs["mp3"])
    music = BackgroundMusic(store, library, MusicProcessor(tools))
    with pytest.raises(ConflictError):
        music.mix("e" * 64, song, profile_key=None, volume=50, keep_original=True)
    assert not music.is_video("e" * 64)


def test_si_el_video_con_musica_supera_el_tamano_no_se_registra(
    tools: MediaTools,
    tmp_path: Path,
    store: AdaptedMediaStore,
    library: MusicLibrary,
    songs: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.media import profiles

    base = _register(store, make_video(tools, tmp_path / "v.mp4", duration=4))
    song = _upload(library, songs["mp3"])
    tiny = dataclasses.replace(profiles.PROFILES["facebook_video"], max_bytes=1000)
    monkeypatch.setitem(profiles.PROFILES, "facebook_video", tiny)
    music = BackgroundMusic(store, library, MusicProcessor(tools))
    before = sorted(p.name for p in store.root.iterdir())
    with pytest.raises(ValidationAppError, match="tamaño"):
        music.mix(base, song, profile_key="facebook_video", volume=50, keep_original=True)
    assert sorted(p.name for p in store.root.iterdir()) == before
