"""MediaInspector: validación por contenido (F4-02, F4-03, F4-04, T-26..T-32)."""

from __future__ import annotations

import json
import struct
import time
import zlib
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from app.media import MediaInspector, MediaKind, MediaLimits, MediaRejectedError, MediaTools
from app.media.process import ProcessResult
from tests.media.helpers import make_marked_image, save_image

#: Ejecutables simulados (los runners de prueba no ejecutan nada): sin verificación de huella.
FAKE_TOOLS = MediaTools(ffmpeg=Path("ffmpeg"), ffprobe=Path("ffprobe"), verify_integrity=False)
FAKE_MP4 = b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2" + b"\x00" * 64


def png_declaring(width: int, height: int) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(kind + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(b"\x00" * 16))
        + chunk(b"IEND", b"")
    )


def probe_payload(**over: Any) -> dict[str, Any]:
    video = {
        "codec_type": "video",
        "codec_name": "h264",
        "width": 640,
        "height": 480,
        "avg_frame_rate": "30/1",
        "pix_fmt": "yuv420p",
    }
    video.update(over.pop("video", {}))
    fmt = {"format_name": "mov,mp4,m4a,3gp,3g2,mj2", "duration": "10.0"}
    fmt.update(over.pop("format", {}))
    streams = [video, *over.pop("extra_streams", [])]
    return {"format": fmt, "streams": streams}


def fake_runner(payload: dict[str, Any], rc: int = 0) -> Any:
    def run(args: Sequence[str], *, timeout: float) -> ProcessResult:
        return ProcessResult(rc, json.dumps(payload).encode(), b"")

    return run


def fake_video(tmp_path: Path, name: str = "v.mp4") -> Path:
    path = tmp_path / name
    path.write_bytes(FAKE_MP4)
    return path


# --------------------------------------------------------------- imágenes
@pytest.mark.parametrize(
    ("fmt", "ext", "expected"),
    [("JPEG", "jpg", "jpeg"), ("PNG", "png", "png"), ("WEBP", "webp", "webp")],
)
def test_detecta_imagen_por_contenido(src_dir: Path, fmt: str, ext: str, expected: str) -> None:
    path = save_image(src_dir / f"a.{ext}", make_marked_image((200, 100)), fmt)
    info = MediaInspector().inspect(path)
    assert (info.kind, info.format, info.width, info.height) == (
        MediaKind.IMAGE,
        expected,
        200,
        100,
    )
    assert info.extension_matches


def test_extension_falsa_png_como_jpg_se_decide_por_contenido(src_dir: Path) -> None:
    path = save_image(src_dir / "foto.jpg", make_marked_image((100, 100)), "PNG")
    info = MediaInspector().inspect(path)
    assert info.format == "png"
    assert info.extension_matches is False


@pytest.mark.parametrize(
    ("content", "fragment"),
    [
        (b"MZ\x90\x00\x03\x00\x00\x00" + b"\x00" * 100, "ejecutable de Windows"),
        (b"%!PS-Adobe-3.0 EPSF-3.0\n" + b"0" * 100, "PostScript"),
        (b"GIF89a\x01\x00\x01\x00" + b"\x00" * 50, "GIF"),
        (b"%PDF-1.7\n" + b"0" * 50, "PDF"),
        (b"<svg xmlns='http://www.w3.org/2000/svg'></svg>", "SVG"),
        (b"L\x00\x00\x00\x01\x14\x02\x00" + b"\x00" * 60, ".lnk"),
        (b"II*\x00\x08\x00\x00\x00" + b"\x00" * 50, "TIFF"),
        (b"\x00" * 64, "no es una imagen"),
    ],
)
def test_F4_extension_jpg_con_contenido_no_permitido_se_rechaza(
    src_dir: Path, content: bytes, fragment: str
) -> None:
    path = src_dir / "foto.jpg"
    path.write_bytes(content)
    with pytest.raises(MediaRejectedError) as exc:
        MediaInspector().inspect(path)
    assert exc.value.code == "formato_no_permitido"
    assert fragment in str(exc.value)


def test_archivo_vacio_y_ruta_inexistente(src_dir: Path) -> None:
    empty = src_dir / "vacio.jpg"
    empty.write_bytes(b"")
    with pytest.raises(MediaRejectedError, match="vacío"):
        MediaInspector().inspect(empty)
    with pytest.raises(MediaRejectedError, match="no existe"):
        MediaInspector().inspect(src_dir / "nada.jpg")
    with pytest.raises(MediaRejectedError, match="no es un archivo"):
        MediaInspector().inspect(src_dir)


def test_jpeg_truncado_se_rechaza(src_dir: Path) -> None:
    good = save_image(src_dir / "ok.jpg", make_marked_image((400, 400)), "JPEG")
    bad = src_dir / "cortado.jpg"
    bad.write_bytes(good.read_bytes()[: good.stat().st_size // 2])
    with pytest.raises(MediaRejectedError) as exc:
        MediaInspector().inspect(bad)
    assert exc.value.code == "imagen_danada"


def test_F4_03_bomba_png_de_1kb_se_rechaza_rapido(src_dir: Path) -> None:
    path = src_dir / "bomba.png"
    path.write_bytes(png_declaring(31000, 31000))  # declara ~961 Mpx
    assert path.stat().st_size < 1024
    start = time.monotonic()
    with pytest.raises(MediaRejectedError) as exc:
        MediaInspector().inspect(path)
    assert time.monotonic() - start < 2
    assert exc.value.code in {"bomba_descompresion", "demasiados_pixeles"}
    assert "bomba" in str(exc.value) or "megapíxeles" in str(exc.value)


def test_F4_03_imagen_sobre_tope_de_pixeles_sin_error_de_pillow(src_dir: Path) -> None:
    """Entre 40 y 80 Mpx Pillow solo avisa: el aviso se trata como error."""
    path = src_dir / "grande.png"
    Image.new("L", (7000, 7000)).save(path)  # 49 Mpx, comprime a muy poco
    with pytest.raises(MediaRejectedError) as exc:
        MediaInspector().inspect(path)
    assert exc.value.code in {"bomba_descompresion", "demasiados_pixeles"}


def test_F4_03_pillow_queda_endurecido() -> None:
    from PIL import ImageFile

    MediaInspector()
    assert Image.MAX_IMAGE_PIXELS == 40_000_000
    assert ImageFile.LOAD_TRUNCATED_IMAGES is False


def test_F4_02_imagen_demasiado_pesada(src_dir: Path) -> None:
    path = save_image(src_dir / "p.jpg", make_marked_image((300, 300)), "JPEG")
    with pytest.raises(MediaRejectedError) as exc:
        MediaInspector(limits=MediaLimits(max_image_bytes=100)).inspect(path)
    assert exc.value.code == "demasiado_grande"
    assert "MB" in str(exc.value)


def test_imagen_animada_se_rechaza(src_dir: Path) -> None:
    path = src_dir / "anim.webp"
    frames = [Image.new("RGB", (64, 64), c) for c in ("red", "blue")]
    frames[0].save(path, "WEBP", save_all=True, append_images=frames[1:], duration=100)
    with pytest.raises(MediaRejectedError) as exc:
        MediaInspector().inspect(path)
    assert exc.value.code == "animada"


def test_archivo_fuera_de_las_carpetas_permitidas(src_dir: Path, tmp_path: Path) -> None:
    path = save_image(src_dir / "a.jpg", make_marked_image((64, 64)))
    inspector = MediaInspector(allowed_roots=[tmp_path / "otra"])
    with pytest.raises(MediaRejectedError) as exc:
        inspector.inspect(path)
    assert exc.value.code == "ruta_no_permitida"
    assert MediaInspector(allowed_roots=[src_dir]).inspect(path).width == 64


# ------------------------------------------------------------------ videos
def test_F4_04_hls_disfrazado_de_mp4_con_file_se_rechaza(src_dir: Path) -> None:
    path = src_dir / "video.mp4"
    path.write_text("#EXTM3U\n#EXTINF:1,\nfile:///C:/Windows/win.ini\n", encoding="utf-8")
    with pytest.raises(MediaRejectedError) as exc:
        MediaInspector(FAKE_TOOLS).inspect(path)  # ni siquiera llega a ffprobe
    assert exc.value.code == "formato_no_permitido"
    assert "HLS" in str(exc.value)


def test_F4_04_hls_disfrazado_con_http_se_rechaza(src_dir: Path) -> None:
    path = src_dir / "video.mp4"
    path.write_text("#EXTM3U\n#EXTINF:1,\nhttp://169.254.169.254/latest\n", encoding="utf-8")
    with pytest.raises(MediaRejectedError):
        MediaInspector(FAKE_TOOLS).inspect(path)


def test_F4_04_contenedor_fuera_de_lista_blanca_se_rechaza(tmp_path: Path) -> None:
    runner = fake_runner(probe_payload(format={"format_name": "hls"}))
    with pytest.raises(MediaRejectedError) as exc:
        MediaInspector(FAKE_TOOLS, runner=runner).inspect(fake_video(tmp_path))
    assert exc.value.code == "contenedor_no_permitido"


def test_F4_02_video_de_2_horas_se_rechaza_por_duracion(tmp_path: Path) -> None:
    runner = fake_runner(probe_payload(format={"duration": "7200"}))
    with pytest.raises(MediaRejectedError) as exc:
        MediaInspector(FAKE_TOOLS, runner=runner).inspect(fake_video(tmp_path))
    assert exc.value.code == "demasiado_largo"
    assert "120.0 min" in str(exc.value)


@pytest.mark.parametrize(
    ("over", "code"),
    [
        ({"video": {"codec_name": "mpeg4"}}, "codec_no_permitido"),
        (
            {"extra_streams": [{"codec_type": "audio", "codec_name": "pcm_s16le"}]},
            "codec_no_permitido",
        ),
        ({"video": {"width": 8000, "height": 4000}}, "resolucion_excedida"),
        ({"video": {"avg_frame_rate": "240/1"}}, "fps_excedidos"),
        ({"format": {"duration": "N/A"}}, "medio_rechazado"),
    ],
)
def test_F4_02_limites_de_video(tmp_path: Path, over: dict[str, Any], code: str) -> None:
    runner = fake_runner(probe_payload(**over))
    with pytest.raises(MediaRejectedError) as exc:
        MediaInspector(FAKE_TOOLS, runner=runner).inspect(fake_video(tmp_path))
    assert exc.value.code == code


def test_F4_02_video_pesado_se_rechaza_antes_de_sondear(tmp_path: Path) -> None:
    def explota(args: Sequence[str], *, timeout: float) -> ProcessResult:
        raise AssertionError("no debe llamar a ffprobe")

    with pytest.raises(MediaRejectedError) as exc:
        MediaInspector(FAKE_TOOLS, limits=MediaLimits(max_video_bytes=10), runner=explota).inspect(
            fake_video(tmp_path)
        )
    assert exc.value.code == "demasiado_grande"


def test_F4_04_ffprobe_se_invoca_con_lista_blanca_y_timeout(tmp_path: Path) -> None:
    calls: list[tuple[Sequence[str], float]] = []

    def spy(args: Sequence[str], *, timeout: float) -> ProcessResult:
        calls.append((args, timeout))
        return ProcessResult(0, json.dumps(probe_payload()).encode(), b"")

    info = MediaInspector(FAKE_TOOLS, runner=spy).inspect(fake_video(tmp_path))
    args, timeout = calls[0]
    assert isinstance(args, list)
    assert timeout == 30.0
    joined = " ".join(args)
    for fragment in (
        "-v error",
        "-protocol_whitelist file",
        "-format_whitelist mov,mp4,m4a,3gp,3g2,mj2",
        "-f mov",
        "-show_format -show_streams -of json",
    ):
        assert fragment in joined
    assert (info.kind, info.video_codec, info.fps, info.duration_s) == (
        MediaKind.VIDEO,
        "h264",
        30.0,
        10.0,
    )


def test_rotacion_intercambia_dimensiones(tmp_path: Path) -> None:
    payload = probe_payload(video={"side_data_list": [{"rotation": -90}]})
    info = MediaInspector(FAKE_TOOLS, runner=fake_runner(payload)).inspect(fake_video(tmp_path))
    assert (info.width, info.height, info.rotation) == (480, 640, 270)


def test_ffprobe_falla_video_invalido(tmp_path: Path) -> None:
    with pytest.raises(MediaRejectedError) as exc:
        MediaInspector(FAKE_TOOLS, runner=fake_runner({}, rc=1)).inspect(fake_video(tmp_path))
    assert exc.value.code == "video_invalido"


def test_video_real_se_inspecciona(tools: MediaTools, videos: dict[str, Path]) -> None:
    info = MediaInspector(tools).inspect(videos["basic"])
    assert info.kind is MediaKind.VIDEO
    assert (info.width, info.height) == (320, 240)
    assert info.video_codec == "h264"
    assert info.audio_codec == "aac"
    assert info.duration_s is not None
    assert 3.5 < info.duration_s < 4.5
    assert info.has_audio
    assert MediaInspector(tools).inspect(videos["noaudio"]).has_audio is False


def test_mp4_con_cabecera_valida_pero_contenido_basura(tools: MediaTools, tmp_path: Path) -> None:
    with pytest.raises(MediaRejectedError) as exc:
        MediaInspector(tools).inspect(fake_video(tmp_path))
    assert exc.value.code == "video_invalido"


# --------------------------------------------------------------- M-03 (auditoría)
def test_F4_04_ffprobe_lleva_codec_whitelist_y_sondeo_acotado(tmp_path: Path) -> None:
    calls: list[Sequence[str]] = []

    def spy(args: Sequence[str], *, timeout: float) -> ProcessResult:
        calls.append(args)
        return ProcessResult(0, json.dumps(probe_payload()).encode(), b"")

    MediaInspector(FAKE_TOOLS, runner=spy).inspect(fake_video(tmp_path))
    args = list(calls[0])
    assert args[args.index("-codec_whitelist") + 1] == "aac,h264,hevc,mp3,vp9"
    assert "-probesize" in args and "-analyzeduration" in args
    assert args.index("-codec_whitelist") < args.index("-i")


def test_F4_04_pista_extra_codec_no_permitido_rechazada(tmp_path: Path) -> None:
    payload = probe_payload(extra_streams=[{"codec_type": "video", "codec_name": "prores"}])
    with pytest.raises(MediaRejectedError) as exc:
        MediaInspector(FAKE_TOOLS, runner=fake_runner(payload)).inspect(fake_video(tmp_path))
    assert exc.value.code == "pistas_extra"


def test_F4_04_dos_pistas_de_audio_se_rechazan(tmp_path: Path) -> None:
    audio = {"codec_type": "audio", "codec_name": "aac"}
    payload = probe_payload(extra_streams=[audio, dict(audio)])
    with pytest.raises(MediaRejectedError) as exc:
        MediaInspector(FAKE_TOOLS, runner=fake_runner(payload)).inspect(fake_video(tmp_path))
    assert exc.value.code == "pistas_extra"


def test_F4_04_audio_extra_con_codec_no_permitido_se_rechaza(tmp_path: Path) -> None:
    payload = probe_payload(extra_streams=[{"codec_type": "audio", "codec_name": "ac3"}])
    with pytest.raises(MediaRejectedError) as exc:
        MediaInspector(FAKE_TOOLS, runner=fake_runner(payload)).inspect(fake_video(tmp_path))
    assert exc.value.code == "codec_no_permitido"


def test_F4_04_pistas_de_datos_y_subtitulos_se_toleran(tmp_path: Path) -> None:
    payload = probe_payload(
        extra_streams=[
            {"codec_type": "audio", "codec_name": "aac"},
            {"codec_type": "data", "codec_name": "none"},
            {"codec_type": "subtitle", "codec_name": "mov_text"},
        ]
    )
    info = MediaInspector(FAKE_TOOLS, runner=fake_runner(payload)).inspect(fake_video(tmp_path))
    assert info.audio_codec == "aac"


def test_F4_04_ffmpeg_lleva_codec_whitelist_y_mapea_solo_lo_aceptado(tmp_path: Path) -> None:
    from app.media import MediaAdapter, WorkDir

    calls: list[list[str]] = []

    def spy(args: Sequence[str], *, timeout: float) -> ProcessResult:
        calls.append(list(args))
        return ProcessResult(1, b"", b"")

    src = fake_video(tmp_path)
    inspect_ok = fake_runner(probe_payload(video={"codec_name": "hevc"}))

    def runner(args: Sequence[str], *, timeout: float) -> ProcessResult:
        return (
            inspect_ok(args, timeout=timeout)
            if "-show_streams" in args
            else spy(args, timeout=timeout)
        )

    with WorkDir.session(tmp_path / "w") as wd:
        MediaAdapter(wd, tools=FAKE_TOOLS, runner=runner).adapt(src, "tiktok_video")
    args = calls[0]
    assert args[args.index("-codec_whitelist") + 1] == "aac,h264,hevc,mp3,vp9"
    assert args.index("-codec_whitelist") < args.index("-i")
    maps = [args[k + 1] for k, a in enumerate(args) if a == "-map"]
    assert set(maps) <= {"[v]", "0:v:0", "0:a:0?"}  # nunca "0" (todas las pistas)
    assert "0:a:0?" in args and "-dn" in args and "-sn" in args
