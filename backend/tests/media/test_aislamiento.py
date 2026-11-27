"""P-01 / P-02: Pillow y FFmpeg aislados en Job Objects, huella SHA-256 y firewall."""

from __future__ import annotations

import ctypes
import json
import logging
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from app.media import (
    AdaptStatus,
    MediaAdapter,
    MediaInspector,
    MediaLimits,
    MediaTimeoutError,
    MediaToolError,
    MediaTools,
    WorkDir,
    imaging,
    toolpin,
)
from app.media import image_worker as proto
from app.media.imaging import ImageSandbox, base_python, parse_adapt, parse_info, parse_response
from app.media.process import ProcessResult, run_process
from app.media.sandbox import (
    JOB_OBJECT_LIMIT_ACTIVE_PROCESS,
    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
    JOB_OBJECT_LIMIT_PROCESS_MEMORY,
    minimal_env,
    run_in_job,
)
from app.media.toolpin import MediaIntegrityError
from tests.media.helpers import make_marked_image, save_image

GB = 1024**3
MB = 1024**2
WINDOWS = sys.platform == "win32"
only_windows = pytest.mark.skipif(not WINDOWS, reason="Job Objects y firewall solo en Windows")
REPO = Path(__file__).resolve().parents[3]
FIREWALL_SCRIPT = REPO / "scripts" / "Configurar-Firewall-FFmpeg.ps1"

#: Hijo que se describe a sí mismo: ¿está en un Job? ¿con qué límites? (sin importar ``app``).
JOB_PROBE = r"""
import ctypes, json, sys
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.GetCurrentProcess.restype = ctypes.c_void_p
k32.IsProcessInJob.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_int)]
k32.QueryInformationJobObject.argtypes = [
    ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p]
class Basic(ctypes.Structure):
    _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("LimitFlags", ctypes.c_uint32),
                ("c", ctypes.c_size_t), ("d", ctypes.c_size_t),
                ("ActiveProcessLimit", ctypes.c_uint32), ("e", ctypes.c_size_t),
                ("PriorityClass", ctypes.c_uint32), ("f", ctypes.c_uint32)]
class Ext(ctypes.Structure):
    _fields_ = [("Basic", Basic), ("Io", ctypes.c_uint64 * 6),
                ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                ("p", ctypes.c_size_t), ("q", ctypes.c_size_t)]
inside = ctypes.c_int(0)
k32.IsProcessInJob(k32.GetCurrentProcess(), None, ctypes.byref(inside))
info = Ext()
ok = k32.QueryInformationJobObject(None, 9, ctypes.byref(info), ctypes.sizeof(info), None)
print(json.dumps({"in_job": bool(inside.value), "query_ok": bool(ok),
                  "flags": info.Basic.LimitFlags, "active": info.Basic.ActiveProcessLimit,
                  "memory": info.ProcessMemoryLimit}))
"""


def py(*code: str) -> list[str]:
    """Intérprete base aislado (el lanzador del venv crearía un 2.º proceso)."""
    return [str(base_python()), "-I", "-S", *code]


def probe_job(runner: Any, **kwargs: Any) -> dict[str, Any]:
    result = runner(py("-c", JOB_PROBE), **kwargs)
    assert result.returncode == 0, result.stderr
    data: dict[str, Any] = json.loads(result.stdout)
    return data


def assert_job(data: dict[str, Any], memory: int) -> None:
    assert data["in_job"] is True and data["query_ok"] is True
    assert data["memory"] == memory
    assert data["active"] == 1
    for flag in (
        JOB_OBJECT_LIMIT_PROCESS_MEMORY,
        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
        JOB_OBJECT_LIMIT_ACTIVE_PROCESS,
    ):
        assert data["flags"] & flag, hex(flag)


# --------------------------------------------------------- Job Object (P-01/P-02)
@only_windows
def test_P01_P02_el_proceso_queda_dentro_del_job_con_sus_limites() -> None:
    assert_job(probe_job(run_in_job, timeout=60, memory_limit_bytes=GB), GB)
    # FFmpeg/FFprobe: run_process usa por defecto un Job de 2 GB.
    assert_job(probe_job(run_process, timeout=60), 2 * GB)


@only_windows
def test_P01_el_trabajador_de_imagenes_usa_su_job_de_1_gb(
    src_dir: Path, workdir: WorkDir, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Se espía la llamada real del adaptador: intérprete base aislado, 1 GB y 30 s."""
    seen: list[tuple[list[str], dict[str, Any]]] = []
    real = imaging.run_in_job

    def spy(args: Sequence[str], **kwargs: Any) -> ProcessResult:
        seen.append((list(args), kwargs))
        assert_job(probe_job(real, timeout=60, memory_limit_bytes=kwargs["memory_limit_bytes"]), GB)
        return real(args, **kwargs)

    monkeypatch.setattr(imaging, "run_in_job", spy)
    source = save_image(src_dir / "a.jpg", make_marked_image((400, 300)))
    assert MediaAdapter(workdir).adapt(source, "instagram_feed_image").ok
    assert len(seen) == 3  # inspección, adaptación e inspección de la copia
    for args, kwargs in seen:
        assert args[:4] == [str(base_python()), "-I", "-S", "-B"]
        assert Path(args[4]) == imaging.WORKER_PATH
        assert kwargs["memory_limit_bytes"] == GB
        assert kwargs["timeout"] == 30.0
        assert set(kwargs["env"]) == {"SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP"}
        assert Path(args[6]).parent == workdir.root  # carpeta de llamada dentro del WorkDir
    assert len(list(workdir.root.iterdir())) == 1  # solo la copia; las carpetas se borraron


@only_windows
def test_P01_el_job_no_permite_lanzar_otros_procesos() -> None:
    code = "import subprocess; subprocess.run([r'C:\\Windows\\System32\\whoami.exe'])"
    result = run_in_job(py("-c", code), timeout=60, memory_limit_bytes=GB)
    assert result.returncode != 0
    assert b"1816" in result.stderr  # ERROR_NOT_ENOUGH_QUOTA: límite de procesos activos


@only_windows
def test_P01_el_job_corta_la_memoria_a_1_gb() -> None:
    """Modo de prueba que reserva memoria: 1,5 GB en un Job de 1 GB fallan."""
    code = "x = bytearray(1536 * 1024 * 1024); print('reservado')"
    result = run_in_job(py("-c", code), timeout=60, memory_limit_bytes=GB)
    assert result.returncode != 0
    assert b"MemoryError" in result.stderr and b"reservado" not in result.stdout
    ok = run_in_job(py("-c", "x = bytearray(256 * 1024 * 1024)"), timeout=60, memory_limit_bytes=GB)
    assert ok.returncode == 0


@only_windows
def test_P01_imagen_que_excede_la_memoria_no_es_adaptable_y_el_backend_sigue(
    src_dir: Path, workdir: WorkDir
) -> None:
    # 36 Mpx (dentro del tope de píxeles): decodificar exige ~108 MB; el Job permite 64 MB.
    source = save_image(src_dir / "grande.jpg", Image.new("RGB", (6000, 6000), (90, 120, 200)))
    tight = MediaAdapter(workdir, limits=MediaLimits(image_memory_bytes=64 * MB))
    result = tight.adapt(source, "instagram_feed_image")
    assert result.status is AdaptStatus.NOT_ADAPTABLE
    assert result.reason_code in {"memoria_excedida", "imagen_no_procesable"}
    assert "memoria" in (result.reason or "")
    assert list(workdir.root.iterdir()) == []
    # El backend sigue en pie y la misma imagen se adapta con el límite real (1 GB).
    assert MediaAdapter(workdir).adapt(source, "instagram_feed_image").ok


@only_windows
def test_P01_tiempo_maximo_del_trabajador(src_dir: Path, workdir: WorkDir) -> None:
    source = save_image(src_dir / "a.jpg", make_marked_image((400, 300)))
    slow = MediaAdapter(workdir, limits=MediaLimits(image_timeout_s=0.001))
    start = time.monotonic()
    result = slow.adapt(source, "instagram_feed_image")
    assert time.monotonic() - start < 20
    assert result.status is AdaptStatus.NOT_ADAPTABLE
    assert result.reason_code == "tiempo_agotado"
    assert list(workdir.root.iterdir()) == []


@only_windows
def test_P01_P02_al_vencer_el_tiempo_se_mata_el_job_sin_huerfanos(tmp_path: Path) -> None:
    pidfile = tmp_path / "pid"
    code = f"import os, time; open(r'{pidfile}', 'w').write(str(os.getpid())); time.sleep(120)"
    start = time.monotonic()
    with pytest.raises(MediaTimeoutError):
        run_in_job(py("-c", code), timeout=2, memory_limit_bytes=GB)
    assert time.monotonic() - start < 20
    pid = int(pidfile.read_text())
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = ctypes.c_void_p
    k32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    for _ in range(40):
        handle = k32.OpenProcess(0x1000, False, pid)
        if not handle:
            return  # ya no existe
        code_out = ctypes.c_uint32()
        k32.GetExitCodeProcess(handle, ctypes.byref(code_out))
        k32.CloseHandle(handle)
        if code_out.value != 259:  # STILL_ACTIVE
            return
        time.sleep(0.25)
    pytest.fail("el proceso siguió vivo tras el tiempo máximo")


def test_P01_entorno_minimo_sin_secretos(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PERCHAS_ANTHROPIC_API_KEY", "sk-secreta")
    env = minimal_env()
    assert set(env) == {"SYSTEMROOT", "WINDIR", "PATH"}
    assert "sk-secreta" not in json.dumps(env)


# ------------------------------------------------- protocolo JSON (malicioso)
BAD_REQUESTS: list[Any] = [
    b"no es json",
    b"\xff\xfe",
    b"[" * 30_000 + b"]" * 30_000,
    b"x" * (proto.MAX_REQUEST_BYTES + 10),
    {"v": 2, "op": "inspeccionar", "max_pixels": 1, "min_side": 1},
    {"v": 1, "op": "leer_archivo", "ruta": "C:\\Windows\\win.ini"},
    {"v": 1, "op": "inspeccionar", "max_pixels": 1, "min_side": 1, "ruta": "C:\\x"},
    {"v": 1, "op": "inspeccionar", "max_pixels": "40000000", "min_side": 16},
    {"v": 1, "op": "inspeccionar", "max_pixels": True, "min_side": 16},
    {"v": 1, "op": "inspeccionar", "max_pixels": 10**12, "min_side": 16},
    {"v": 1, "op": "inspeccionar", "max_pixels": 40.5, "min_side": 16},
]


def adapt_request(**over: Any) -> dict[str, Any]:
    req: dict[str, Any] = {
        "v": 1,
        "op": "adaptar",
        "max_pixels": 40_000_000,
        "src_w": 100,
        "src_h": 100,
        "max_bytes": 10**6,
        "pad": "desenfoque",
        "background": [1, 2, 3],
        "qualities": [70, 90],
        "attempts": [
            {"canvas_w": 100, "canvas_h": 100, "content_w": 100, "content_h": 100, "x": 0, "y": 0}
        ],
    }
    req.update(over)
    return req


BAD_ADAPT = [
    adapt_request(pad="../../etc"),
    adapt_request(background=[1, 2]),
    adapt_request(background=[1, 2, 300]),
    adapt_request(qualities=[]),
    adapt_request(qualities=[100]),
    adapt_request(attempts=[]),
    adapt_request(attempts=[{"canvas_w": 1}]),
    adapt_request(
        attempts=[
            {"canvas_w": 50, "canvas_h": 50, "content_w": 100, "content_h": 100, "x": 0, "y": 0}
        ]
    ),
    adapt_request(
        attempts=[
            {
                "canvas_w": 30_000,
                "canvas_h": 30_000,
                "content_w": 10,
                "content_h": 10,
                "x": 0,
                "y": 0,
            }
        ]
    ),
    adapt_request(attempts=[adapt_request()["attempts"][0]] * 20),
    adapt_request(output="C:\\Windows\\System32\\evil.jpg"),
]


@pytest.mark.parametrize("payload", BAD_REQUESTS + BAD_ADAPT)
def test_P01_el_trabajador_rechaza_peticiones_maliciosas(payload: Any) -> None:
    raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    with pytest.raises(proto._RejectedError) as exc:
        proto.parse_request(raw)
    assert exc.value.code == "peticion_invalida"


def test_P01_peticiones_validas_se_aceptan() -> None:
    assert proto.parse_request(json.dumps(adapt_request()).encode())["op"] == "adaptar"
    ok = {"v": 1, "op": "inspeccionar", "max_pixels": 40_000_000, "min_side": 16}
    assert proto.parse_request(json.dumps(ok).encode())["op"] == "inspeccionar"


@only_windows
def test_P01_trabajador_real_con_peticion_maliciosa_no_produce_nada(tmp_path: Path) -> None:
    folder = tmp_path / "llamada"
    folder.mkdir()
    save_image(folder / proto.INPUT_NAME, make_marked_image((64, 64)), "PNG")
    request = adapt_request(src_w=64, src_h=64, ruta="C:\\Windows\\win.ini")
    (folder / proto.REQUEST_NAME).write_text(json.dumps(request), encoding="utf-8")
    args = py("-B", str(imaging.WORKER_PATH), str(imaging.pillow_site_dir()), str(folder))
    result = run_in_job(args, timeout=60, memory_limit_bytes=GB, cwd=folder)
    assert result.returncode == 2
    response = json.loads((folder / proto.RESPONSE_NAME).read_text(encoding="ascii"))
    assert response == {"v": 1, "ok": False, "code": "peticion_invalida"}
    assert not (folder / proto.OUTPUT_NAME).exists()


GOOD_INFO = {
    "format": "jpeg",
    "width": 10,
    "height": 10,
    "mode": "RGB",
    "has_icc": False,
    "has_alpha": False,
    "has_exif": False,
    "orientation": 1,
}
BAD_RESPONSES: list[bytes] = [
    b"",
    b"basura",
    '{"v": 1, "ok": true, "info": "ñ"}'.encode(),
    b"[" * 10_000,
    b" " * (proto.MAX_RESPONSE_BYTES + 1),
    json.dumps({"v": 2, "ok": True, "info": GOOD_INFO}).encode(),
    json.dumps({"v": 1, "ok": 1, "info": GOOD_INFO}).encode(),
    json.dumps({"v": 1, "ok": False, "code": "<script>"}).encode(),
    json.dumps({"v": 1, "ok": False, "code": "imagen_danada", "mensaje": "C:\\secreto"}).encode(),
    json.dumps({"v": 1, "ok": False, "code": "demasiados_pixeles", "width": -1}).encode(),
    json.dumps({"v": True, "ok": True, "info": GOOD_INFO}).encode(),
]


@pytest.mark.parametrize("raw", BAD_RESPONSES)
def test_P01_el_backend_rechaza_respuestas_maliciosas(raw: bytes) -> None:
    with pytest.raises(MediaToolError):
        parse_response(raw)


@pytest.mark.parametrize(
    "info",
    [
        {**GOOD_INFO, "width": 10**12},
        {**GOOD_INFO, "width": "10"},
        {**GOOD_INFO, "format": "gif"},
        {**GOOD_INFO, "mode": "RGB; rm -rf"},
        {**GOOD_INFO, "has_icc": "no"},
        {**GOOD_INFO, "orientation": 9},
        {**GOOD_INFO, "extra": 1},
        {k: v for k, v in GOOD_INFO.items() if k != "mode"},
    ],
)
def test_P01_info_de_imagen_maliciosa_se_rechaza(info: dict[str, Any]) -> None:
    with pytest.raises(MediaToolError):
        parse_info({"v": 1, "ok": True, "info": info})
    assert parse_info({"v": 1, "ok": True, "info": GOOD_INFO}).width == 10


@pytest.mark.parametrize(
    "data",
    [
        {"v": 1, "ok": True, "attempt": 5, "quality": 90, "ops": []},
        {"v": 1, "ok": True, "attempt": 0, "quality": 33, "ops": []},
        {"v": 1, "ok": True, "attempt": 0, "quality": 90, "ops": ["borrar_disco"]},
        {"v": 1, "ok": True, "attempt": 0, "quality": 90, "ops": "icc_a_srgb"},
        {"v": 1, "ok": True, "attempt": 0, "quality": 90, "ops": [], "ruta": "C:\\x"},
    ],
)
def test_P01_resultado_de_adaptacion_malicioso_se_rechaza(data: dict[str, Any]) -> None:
    with pytest.raises(MediaToolError):
        parse_adapt(data, attempts=1, qualities=[70, 90])


def test_P01_trabajador_comprometido_no_tumba_el_backend(
    src_dir: Path, workdir: WorkDir, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un trabajador que responde basura (o miente) deja el archivo como no adaptable."""

    def liar(args: Sequence[str], **kwargs: Any) -> ProcessResult:
        folder = Path(kwargs["cwd"])
        info = {**GOOD_INFO, "width": 10**9}
        (folder / proto.RESPONSE_NAME).write_text(
            json.dumps({"v": 1, "ok": True, "info": info}), encoding="ascii"
        )
        return ProcessResult(0, b"", b"")

    monkeypatch.setattr(imaging, "run_in_job", liar)
    source = save_image(src_dir / "a.jpg", make_marked_image((400, 300)))
    result = MediaAdapter(workdir).adapt(source, "instagram_feed_image")
    assert result.status is AdaptStatus.NOT_ADAPTABLE
    assert result.reason_code == "herramienta_multimedia"
    assert list(workdir.root.iterdir()) == []


def test_P01_trabajador_que_muere_sin_responder(
    src_dir: Path, workdir: WorkDir, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(imaging, "run_in_job", lambda *_a, **_k: ProcessResult(-1, b"", b""))
    source = save_image(src_dir / "a.jpg", make_marked_image((400, 300)))
    result = MediaAdapter(workdir).adapt(source, "instagram_feed_image")
    assert result.reason_code == "imagen_no_procesable"
    assert list(workdir.root.iterdir()) == []


def test_P01_el_backend_no_decodifica_imagenes(
    src_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Si el proceso del backend intentara abrir la imagen con Pillow, la prueba falla."""

    def forbidden(*_a: object, **_k: object) -> None:
        raise AssertionError("Pillow se usó en el proceso del backend")

    monkeypatch.setattr(Image, "open", forbidden)
    source = save_image(src_dir / "a.png", make_marked_image((200, 100)), "PNG")
    info = MediaInspector().inspect(source)
    assert (info.width, info.height, info.format) == (200, 100, "png")


def test_P01_inspector_sin_workdir_limpia_su_carpeta_temporal(src_dir: Path) -> None:
    source = save_image(src_dir / "a.jpg", make_marked_image((64, 64)))
    sandbox = ImageSandbox(MediaLimits())
    before = set(Path(tempfile.gettempdir()).glob("perchas-img-*"))
    assert sandbox.inspect(source).width == 64
    assert set(Path(tempfile.gettempdir()).glob("perchas-img-*")) == before


# ------------------------------------------------------- huella SHA-256 (P-02)
@pytest.fixture
def fake_bin(tmp_path: Path) -> Path:
    folder = tmp_path / "bin"
    folder.mkdir()
    suffix = ".exe" if WINDOWS else ""
    for name in ("ffmpeg", "ffprobe"):
        (folder / f"{name}{suffix}").write_bytes(f"binario {name}".encode())
    toolpin.forget_verifications()
    return folder


def _exe(folder: Path, name: str) -> Path:
    return folder / (f"{name}.exe" if WINDOWS else name)


def test_P02_hash_incorrecto_no_se_ejecuta_y_se_registra(
    fake_bin: Path, caplog: pytest.LogCaptureFixture
) -> None:
    events: list[toolpin.IntegrityEvent] = []
    remove = toolpin.add_integrity_listener(events.append)
    try:
        with (
            caplog.at_level(logging.ERROR, logger="app.media.integrity"),
            pytest.raises(MediaIntegrityError) as exc,
        ):
            MediaTools.locate(
                extra_dir=fake_bin,
                expected_sha256={
                    "ffmpeg": "0" * 64,
                    "ffprobe": toolpin.sha256_file(_exe(fake_bin, "ffprobe")),
                },
            )
    finally:
        remove()
    assert exc.value.code == "herramienta_no_verificada"
    assert events and events[0].tool == "ffmpeg" and "SHA-256" in events[0].reason
    assert "integridad_ffmpeg" in caplog.text


def test_P02_binario_cambiado_despues_de_verificar_no_llega_a_ejecutarse(
    fake_bin: Path, tmp_path: Path
) -> None:
    hashes = {n: toolpin.sha256_file(_exe(fake_bin, n)) for n in ("ffmpeg", "ffprobe")}
    tools = MediaTools.locate(extra_dir=fake_bin, expected_sha256=hashes)
    assert tools.executable("ffprobe") == _exe(fake_bin, "ffprobe").resolve()
    _exe(fake_bin, "ffprobe").write_bytes(b"binario sustituido por un atacante")
    calls: list[Sequence[str]] = []

    def runner(args: Sequence[str], *, timeout: float) -> ProcessResult:
        calls.append(args)
        return ProcessResult(0, b"{}", b"")

    video = tmp_path / "v.mp4"
    video.write_bytes(b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2" + b"\x00" * 64)
    with pytest.raises(MediaIntegrityError):
        MediaInspector(tools, runner=runner).inspect(video)
    with WorkDir.session(tmp_path / "trabajo") as wd:
        result = MediaAdapter(wd, tools=tools, runner=runner).adapt(video, "tiktok_video")
    assert result.reason_code == "herramienta_no_verificada"
    assert calls == []


def test_P02_sin_huella_no_se_ejecuta(fake_bin: Path, tmp_path: Path) -> None:
    unpinned = MediaTools.find(extra_dir=fake_bin)
    with pytest.raises(MediaIntegrityError):
        unpinned.executable("ffmpeg")
    with pytest.raises(MediaIntegrityError):
        MediaTools.locate(pin_file=tmp_path / "no-existe.json")


def test_P02_archivo_de_huellas_registrar_y_comprobar(
    fake_bin: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pin_file = tmp_path / "datos" / "config" / toolpin.PIN_FILE_NAME
    args = ["--archivo", str(pin_file), "--dir-ffmpeg", str(fake_bin)]
    assert toolpin.main(["--comprobar", *args]) == 1  # aún no existe
    assert toolpin.main(["--registrar", *args]) == 0
    data = json.loads(pin_file.read_text(encoding="utf-8"))
    assert data["version"] == 1
    assert Path(data["herramientas"]["ffmpeg"]["ruta"]) == _exe(fake_bin, "ffmpeg").resolve()
    tools = MediaTools.locate(pin_file=pin_file)
    assert tools.ffmpeg_sha256 == toolpin.sha256_file(_exe(fake_bin, "ffmpeg"))
    assert toolpin.main(["--comprobar", *args]) == 0
    _exe(fake_bin, "ffmpeg").write_bytes(b"otro binario")
    assert toolpin.main(["--comprobar", *args]) == 1
    assert "ERROR" in capsys.readouterr().err


@pytest.mark.parametrize(
    "content",
    [
        "no json",
        json.dumps({"version": 9, "herramientas": {}}),
        json.dumps({"version": 1, "herramientas": {"ffmpeg": {"ruta": "x", "sha256": "0"}}}),
        json.dumps(
            {
                "version": 1,
                "herramientas": {
                    "ffmpeg": {"ruta": "relativo\\ffmpeg.exe", "sha256": "a" * 64},
                    "ffprobe": {"ruta": "C:\\ffprobe.exe", "sha256": "a" * 64},
                },
            }
        ),
    ],
)
def test_P02_archivo_de_huellas_invalido(tmp_path: Path, content: str) -> None:
    pin_file = tmp_path / "huellas.json"
    pin_file.write_text(content, encoding="utf-8")
    with pytest.raises(MediaIntegrityError):
        toolpin.load_pins(pin_file)


# ----------------------------------------------- -protocol_whitelist file (P-02)
FAKE_TOOLS = MediaTools(Path("ffmpeg"), Path("ffprobe"), verify_integrity=False)


def test_P02_ffprobe_y_ffmpeg_solo_abren_archivos_locales(tmp_path: Path) -> None:
    seen: list[list[str]] = []
    probe = {
        "format": {"format_name": "mov,mp4,m4a,3gp,3g2,mj2", "duration": "5"},
        "streams": [
            {
                "codec_type": "video",
                "codec_name": "hevc",
                "width": 640,
                "height": 480,
                "avg_frame_rate": "30/1",
                "pix_fmt": "yuv420p",
            }
        ],
    }

    def runner(args: Sequence[str], *, timeout: float) -> ProcessResult:
        seen.append(list(args))
        return ProcessResult(0 if args[0] == "ffprobe" else 1, json.dumps(probe).encode(), b"")

    video = tmp_path / "v.mp4"
    video.write_bytes(b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2" + b"\x00" * 64)
    with WorkDir.session(tmp_path / "trabajo") as wd:
        MediaAdapter(wd, tools=FAKE_TOOLS, runner=runner).adapt(video, "tiktok_video")
    assert {a[0] for a in seen} == {"ffprobe", "ffmpeg"}
    for args in seen:
        k = args.index("-protocol_whitelist")
        assert args[k + 1] == "file" and k < args.index("-i")
        assert args[args.index("-i") + 1].startswith("file:")
        if args[0] == "ffmpeg":
            assert args[-1].startswith("file:")


# --------------------------------------------------------- firewall (P-02)
def test_P02_script_de_firewall_bloquea_entrada_y_salida() -> None:
    text = FIREWALL_SCRIPT.read_text(encoding="utf-8")
    assert text.isascii()  # PowerShell 5.1 lee los .ps1 sin BOM como ANSI
    for fragment in (
        "-Action Block",
        "'Outbound', 'Inbound'",
        "Test-IsAdmin",
        "[switch]$Comprobar",
    ):
        assert fragment in text, fragment
    assert "ffmpeg-sha256.json" in text


@only_windows
def test_P02_firewall_comprobar_no_cambia_nada(fake_bin: Path) -> None:
    powershell = shutil.which("powershell")
    if powershell is None:
        pytest.skip("powershell no disponible")

    def rules() -> str:
        out = subprocess.run(  # noqa: S603
            [
                powershell,
                "-NoProfile",
                "-Command",
                "Get-NetFirewallRule -Name 'PerchasColombiaAI-*' -ErrorAction SilentlyContinue"
                " | Sort-Object Name | Format-Table -HideTableHeaders Name,Enabled,Action,Direction"
                " | Out-String",
            ],
            capture_output=True,
            check=False,
            timeout=120,
        )
        return out.stdout.decode("utf-8", errors="replace")

    before = rules()
    result = subprocess.run(  # noqa: S603
        [
            powershell,
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(FIREWALL_SCRIPT),
            "-Comprobar",
            "-RutaFFmpeg",
            str(_exe(fake_bin, "ffmpeg")),
            "-RutaFFprobe",
            str(_exe(fake_bin, "ffprobe")),
        ],
        capture_output=True,
        check=False,
        timeout=120,
    )
    output = result.stdout.decode("utf-8", errors="replace")
    assert result.returncode == 1, output  # rutas falsas: sus reglas no existen
    assert output.count("[FALTA]") == 4 and "Comprobar" in output
    assert rules() == before
