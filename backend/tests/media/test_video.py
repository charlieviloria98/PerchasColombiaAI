"""MediaAdapter con video (FFmpeg real): perfiles, seguridad de subprocesos, timeouts."""

from __future__ import annotations

import hashlib
import subprocess
import sys
import time
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

import pytest

from app.media import (
    PROFILES,
    AdaptStatus,
    MediaAdapter,
    MediaInspector,
    MediaKind,
    MediaTimeoutError,
    MediaTools,
    PadStyle,
    WorkDir,
    get_profile,
)
from app.media.imaging import base_python
from app.media.process import ProcessResult, _kill_tree, run_process
from tests.media.helpers import (
    assert_content_intact,
    extract_frame,
    ffprobe_json,
    make_marked_image,
    mp4_atoms,
    save_image,
)

VIDEO_PROFILES = [k for k, p in PROFILES.items() if p.kind is MediaKind.VIDEO]
APP_MEDIA = Path(__file__).resolve().parents[2] / "app" / "media"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stream(data: dict[str, object], kind: str) -> dict[str, str] | None:
    streams = data["streams"]
    assert isinstance(streams, list)
    return next((s for s in streams if s["codec_type"] == kind), None)


def all_tags(data: dict[str, object]) -> str:
    """Etiquetas (claves y valores) de formato y pistas, en un solo texto."""
    found: list[str] = []
    fmt = data["format"]
    assert isinstance(fmt, dict)
    found += [f"{k}={v}" for k, v in fmt.get("tags", {}).items()]
    streams = data["streams"]
    assert isinstance(streams, list)
    for s in streams:
        found += [f"{k}={v}" for k, v in s.get("tags", {}).items()]
    return " ".join(found)


def fps_of(video: dict[str, str]) -> float:
    num, den = video["avg_frame_rate"].split("/")
    return float(num) / float(den)


# ------------------------------------------------------------------ perfiles
@pytest.mark.parametrize("key", VIDEO_PROFILES)
def test_cada_perfil_de_video(
    tools: MediaTools, video_adapter: MediaAdapter, videos: dict[str, Path], key: str
) -> None:
    prof = get_profile(key)
    result = video_adapter.adapt(videos["basic"], key)
    assert result.status is AdaptStatus.ADAPTED, result.reason
    assert result.output_path is not None and result.output_path.suffix == ".mp4"
    assert result.mime_type == "video/mp4"
    assert result.size_bytes is not None and result.size_bytes <= prof.max_bytes
    data = ffprobe_json(tools, result.output_path)
    video, audio = stream(data, "video"), stream(data, "audio")
    assert video is not None and audio is not None
    assert video["codec_name"] == "h264" and video["pix_fmt"] == "yuv420p"
    assert audio["codec_name"] == "aac"
    w, h = int(video["width"]), int(video["height"])
    assert w % 2 == 0 and h % 2 == 0
    assert prof.min_aspect - 0.003 <= w / h <= prof.max_aspect + 0.003
    if prof.max_width:
        assert w <= prof.max_width
    assert min(w, h) >= prof.min_short_side
    if prof.max_fps:
        assert fps_of(video) <= prof.max_fps + 0.5
    if prof.min_fps:
        assert fps_of(video) >= prof.min_fps - 0.5
    assert result.duration_s is not None
    assert prof.min_duration_s <= result.duration_s
    atoms = mp4_atoms(result.output_path)
    assert atoms.index("moov") < atoms.index("mdat")  # faststart
    assert result.sha256 == sha(result.output_path)
    assert (result.width, result.height) == (w, h)


def test_reempaqueta_sin_recodificar_y_borra_metadatos_de_ubicacion(
    tools: MediaTools, video_adapter: MediaAdapter, videos: dict[str, Path]
) -> None:
    source_json = str(ffprobe_json(tools, videos["meta"])).lower()
    assert "secreto" in source_json and "04.6097" in source_json  # precondición: trae PII
    result = video_adapter.adapt(videos["meta"], "instagram_reel")
    assert result.ok and result.output_path is not None
    assert "reempaquetado_sin_recodificar" in result.operations
    tags = all_tags(ffprobe_json(tools, result.output_path))
    assert tags, "debe quedar al menos handler_name/major_brand"
    for needle in ("secreto", "04.6097", "074.0817", "location", "com.apple", "xyz", "title"):
        assert needle not in tags.lower(), needle
    raw = result.output_path.read_bytes()
    assert b"Secreto" not in raw and b"04.6097" not in raw


def test_F4_05_recodificado_tambien_sin_metadatos(
    tools: MediaTools, video_adapter: MediaAdapter, videos: dict[str, Path]
) -> None:
    result = video_adapter.adapt(videos["hevc"], "tiktok_video")
    assert result.ok and result.output_path is not None
    assert "h264_aac_mp4" in result.operations
    data = ffprobe_json(tools, result.output_path)
    video = stream(data, "video")
    assert video is not None and video["codec_name"] == "h264"
    assert "location" not in all_tags(data).lower()
    fmt = data["format"]
    assert isinstance(fmt, dict)
    assert not (set(fmt.get("tags", {})) - {"major_brand", "minor_version", "compatible_brands"})


def test_video_sin_audio(
    tools: MediaTools, video_adapter: MediaAdapter, videos: dict[str, Path]
) -> None:
    result = video_adapter.adapt(videos["noaudio"], "instagram_reel")
    assert result.ok and result.output_path is not None
    data = ffprobe_json(tools, result.output_path)
    assert stream(data, "audio") is None
    assert stream(data, "video") is not None
    result2 = video_adapter.adapt(videos["noaudio"], "whatsapp_status_video")
    assert result2.ok


@pytest.mark.parametrize("style", list(PadStyle))
def test_video_extremo_se_rellena_sin_recortar(
    tools: MediaTools, workdir: WorkDir, videos: dict[str, Path], style: PadStyle, tmp_path: Path
) -> None:
    adapter = MediaAdapter(workdir, tools=tools, pad_style=style)
    result = adapter.adapt(videos["wide"], "whatsapp_status_video")  # 640x96 -> 9:16
    assert result.ok and result.output_path is not None and result.content_box is not None
    assert result.padded
    assert result.width is not None and result.height is not None
    assert result.width * 16 == result.height * 9
    x0, y0, x1, y1 = result.content_box
    assert (x1 - x0) / (y1 - y0) == pytest.approx(640 / 96, rel=0.03)  # sin deformar
    src_png = extract_frame(tools, videos["wide"], tmp_path / "src.png")
    out_png = extract_frame(tools, result.output_path, tmp_path / "out.png")
    assert_content_intact(src_png, out_png, result.content_box, check_edges=False)


def test_fps_se_ajustan_al_perfil(
    tools: MediaTools, video_adapter: MediaAdapter, videos: dict[str, Path]
) -> None:
    low = video_adapter.adapt(videos["low_fps"], "instagram_reel")
    high = video_adapter.adapt(videos["high_fps"], "instagram_reel")
    assert low.ok and high.ok and low.output_path and high.output_path
    video_low = stream(ffprobe_json(tools, low.output_path), "video")
    video_high = stream(ffprobe_json(tools, high.output_path), "video")
    assert video_low is not None and video_high is not None
    assert fps_of(video_low) == pytest.approx(30, abs=0.5)
    assert fps_of(video_high) == pytest.approx(60, abs=0.5)
    assert "fps_ajustados" in low.operations


# --------------------------------------------------------- no adaptable
def test_video_demasiado_corto_no_es_adaptable(
    video_adapter: MediaAdapter, videos: dict[str, Path]
) -> None:
    result = video_adapter.adapt(videos["short"], "instagram_reel")
    assert result.status is AdaptStatus.NOT_ADAPTABLE
    assert result.reason_code == "demasiado_corto"


def test_video_demasiado_largo_para_el_perfil_no_es_adaptable_ni_se_recorta(
    video_adapter: MediaAdapter, videos: dict[str, Path], workdir: WorkDir
) -> None:
    result = video_adapter.adapt(videos["long"], "whatsapp_status_video")  # 40 s > 30 s
    assert result.status is AdaptStatus.NOT_ADAPTABLE
    assert result.reason_code == "demasiado_largo"
    assert "no se recorta" in (result.reason or "")
    assert "WhatsApp" in (result.reason or "")
    assert result.output_path is None
    assert list(workdir.root.iterdir()) == []
    assert video_adapter.adapt(videos["long"], "facebook_video").ok  # otra red si cabe


def test_video_con_perfil_de_imagen_es_incompatible(
    video_adapter: MediaAdapter, videos: dict[str, Path]
) -> None:
    result = video_adapter.adapt(videos["basic"], "instagram_feed_image")
    assert not result.ok and result.reason_code == "tipo_incompatible"


def test_compresion_de_video_hasta_cumplir_el_tamano(
    video_adapter: MediaAdapter, videos: dict[str, Path]
) -> None:
    cap = 100_000  # el CRF normal da ~110 kB: obliga a ir por tasa de bits
    prof = replace(get_profile("whatsapp_status_video"), max_bytes=cap)
    result = video_adapter.adapt(videos["basic"], prof)
    assert result.ok, result.reason
    assert result.size_bytes is not None and result.size_bytes <= cap
    assert "compresion_por_tamano" in result.operations


def test_video_que_no_cabe_ni_comprimido_no_es_adaptable(
    video_adapter: MediaAdapter, videos: dict[str, Path], workdir: WorkDir
) -> None:
    prof = replace(get_profile("whatsapp_status_video"), max_bytes=5000)
    result = video_adapter.adapt(videos["basic"], prof)
    assert result.status is AdaptStatus.NOT_ADAPTABLE
    assert result.reason_code == "no_comprimible"
    assert list(workdir.root.iterdir()) == []


def test_el_video_original_nunca_se_modifica(
    video_adapter: MediaAdapter, videos: dict[str, Path]
) -> None:
    src = videos["meta"]
    before = (sha(src), src.stat().st_mtime_ns)
    names = sorted(p.name for p in src.parent.iterdir())
    for key in VIDEO_PROFILES:
        assert video_adapter.adapt(src, key).ok
    assert (sha(src), src.stat().st_mtime_ns) == before
    assert sorted(p.name for p in src.parent.iterdir()) == names


# ------------------------------------------- F4-04 / F4-06: seguridad y fallos
def test_F4_04_ffmpeg_se_invoca_con_lista_blanca_timeout_y_sin_shell(
    tools: MediaTools, workdir: WorkDir, videos: dict[str, Path]
) -> None:
    calls: list[tuple[Sequence[str], float]] = []

    def spy(args: Sequence[str], *, timeout: float) -> ProcessResult:
        if Path(args[0]).stem.lower() == "ffmpeg":
            calls.append((args, timeout))
        return run_process(args, timeout=timeout)

    result = MediaAdapter(workdir, tools=tools, runner=spy).adapt(videos["hevc"], "tiktok_video")
    assert result.ok
    args, timeout = calls[0]
    assert isinstance(args, list) and all(isinstance(a, str) for a in args)
    assert Path(args[0]).is_absolute()
    joined = " ".join(args)
    for fragment in (
        "-nostdin",
        "-protocol_whitelist file",
        "-format_whitelist mov,mp4,m4a,3gp,3g2,mj2",
        "-f mov -i",
        "-map_metadata -1",
        "-map_chapters -1",
        "-movflags +faststart",
    ):
        assert fragment in joined, fragment
    assert args.index("-f") < args.index("-i")
    assert timeout == pytest.approx(min(3 * 4 + 60, 1200), abs=2)
    # Entrada y salida con el protocolo file: explícito y rutas absolutas; la salida va dentro
    # del directorio de trabajo.
    src_arg, out_arg = args[args.index("-i") + 1], args[-1]
    assert src_arg.startswith("file:") and out_arg.startswith("file:")
    assert Path(src_arg.removeprefix("file:")).is_absolute()
    assert Path(out_arg.removeprefix("file:")).resolve().is_relative_to(workdir.root)


def test_F4_04_el_codigo_no_usa_shell() -> None:
    text = "\n".join(p.read_text(encoding="utf-8") for p in APP_MEDIA.glob("*.py"))
    assert "shell=True" not in text
    assert "os.system" not in text
    assert "shell=False" in text


def test_F4_06_timeout_simulado_de_ffmpeg_omite_la_red_y_limpia(
    tools: MediaTools, workdir: WorkDir, videos: dict[str, Path]
) -> None:
    def cuelga(args: Sequence[str], *, timeout: float) -> ProcessResult:
        if Path(args[0]).stem.lower() == "ffmpeg":
            raise MediaTimeoutError()
        return run_process(args, timeout=timeout)

    result = MediaAdapter(workdir, tools=tools, runner=cuelga).adapt(videos["hevc"], "tiktok_video")
    assert result.status is AdaptStatus.NOT_ADAPTABLE
    assert result.reason_code == "tiempo_agotado"
    assert "demasiado" in (result.reason or "")
    assert list(workdir.root.iterdir()) == []


def test_F4_06_ffmpeg_que_falla_omite_la_red(
    tools: MediaTools, workdir: WorkDir, videos: dict[str, Path]
) -> None:
    def falla(args: Sequence[str], *, timeout: float) -> ProcessResult:
        if Path(args[0]).stem.lower() == "ffmpeg":
            return ProcessResult(1, b"", b"Conversion failed! C:\\secreto")
        return run_process(args, timeout=timeout)

    result = MediaAdapter(workdir, tools=tools, runner=falla).adapt(videos["hevc"], "tiktok_video")
    assert not result.ok and result.reason_code == "herramienta_multimedia"
    assert "secreto" not in (result.reason or "")
    assert list(workdir.root.iterdir()) == []


def test_F4_04_video_de_2_horas_no_llega_a_ffmpeg(workdir: WorkDir, tmp_path: Path) -> None:
    fake = MediaTools(Path("ffmpeg"), Path("ffprobe"), verify_integrity=False)
    src = tmp_path / "largo.mp4"
    src.write_bytes(b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2" + b"\x00" * 64)
    seen: list[str] = []

    def runner(args: Sequence[str], *, timeout: float) -> ProcessResult:
        seen.append(Path(args[0]).stem)
        payload = (
            b'{"format":{"format_name":"mov,mp4,m4a,3gp,3g2,mj2","duration":"7200"},'
            b'"streams":[{"codec_type":"video","codec_name":"h264","width":640,"height":480}]}'
        )
        return ProcessResult(0, payload, b"")

    result = MediaAdapter(workdir, tools=fake, runner=runner).adapt(src, "tiktok_video")
    assert result.reason_code == "demasiado_largo"
    assert seen == ["ffprobe"]


def test_F4_04_timeout_real_lanza_error_y_no_espera_al_proceso() -> None:
    start = time.monotonic()
    with pytest.raises(MediaTimeoutError):
        # Intérprete base: el lanzador del venv crea un 2.º proceso y el Job solo admite 1.
        run_process([str(base_python()), "-I", "-c", "import time; time.sleep(120)"], timeout=1)
    assert time.monotonic() - start < 30


@pytest.mark.skipif(sys.platform != "win32", reason="usa tasklist de Windows")
def test_F4_04_matar_el_arbol_no_deja_huerfanos(tmp_path: Path) -> None:
    """Determinista: espera a que el nieto exista (sin depender de la velocidad de arranque)."""
    pidfile = tmp_path / "hijo.pid"
    code = (
        "import subprocess, sys, time;"
        "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)']);"
        "open(sys.argv[1], 'w').write(str(p.pid));"
        "time.sleep(120)"
    )
    proc = subprocess.Popen([sys.executable, "-c", code, str(pidfile)])  # noqa: S603
    try:
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            if pidfile.exists() and pidfile.read_text().strip():
                break
            assert proc.poll() is None, "el proceso padre terminó antes de crear al hijo"
            time.sleep(0.1)
        else:
            pytest.fail("el proceso hijo no llegó a arrancar")
        pid = int(pidfile.read_text())
        _kill_tree(proc)
        proc.wait(timeout=30)

        def vivo() -> bool:
            out = subprocess.run(  # noqa: S603
                ["tasklist", "/FI", f"PID eq {pid}", "/NH", "/FO", "CSV"],  # noqa: S607
                capture_output=True,
                check=False,
            ).stdout.decode("utf-8", errors="replace")
            return f'"{pid}"' in out

        for _ in range(60):
            if not vivo():
                break
            time.sleep(0.25)
        assert not vivo(), "quedó un proceso huérfano"
    finally:
        proc.kill()


def test_video_inspector_acepta_salida_y_conserva_original(
    tools: MediaTools, video_adapter: MediaAdapter, videos: dict[str, Path], src_dir: Path
) -> None:
    jpg = save_image(src_dir / "i.jpg", make_marked_image((300, 300)))
    assert video_adapter.adapt(jpg, "tiktok_video").reason_code == "tipo_incompatible"
    result = video_adapter.adapt(videos["basic"], "facebook_video")
    assert result.output_path is not None
    info = MediaInspector(tools).inspect(result.output_path)
    assert info.kind is MediaKind.VIDEO and info.video_codec == "h264"
