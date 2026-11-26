"""Utilidades de prueba: genera imágenes y videos en tiempo de ejecución."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageDraw, ImageStat

from app.media.process import MediaTools

RED = (255, 0, 0)
BLUE = (0, 0, 255)
GREEN = (0, 160, 0)
YELLOW = (255, 220, 0)


def make_marked_image(size: tuple[int, int]) -> Image.Image:
    """Imagen con un marco de color distinto en cada borde (detecta recortes)."""
    w, h = size
    im = Image.new("RGB", size, (200, 200, 200))
    draw = ImageDraw.Draw(im)
    t = max(2, min(w, h) // 20)
    draw.rectangle([0, 0, w - 1, t - 1], fill=RED)
    draw.rectangle([0, h - t, w - 1, h - 1], fill=BLUE)
    draw.rectangle([0, 0, t - 1, h - 1], fill=GREEN)
    draw.rectangle([w - t, 0, w - 1, h - 1], fill=YELLOW)
    draw.line([(t, t), (w - t, h - t)], fill=(0, 0, 0), width=t)
    return im


def close_to(pixel: tuple[int, ...], expected: tuple[int, int, int], tol: int = 80) -> bool:
    return all(abs(a - b) <= tol for a, b in zip(pixel[:3], expected, strict=True))


def assert_content_intact(
    src: Path, out_path: Path, box: tuple[int, int, int, int], *, check_edges: bool = True
) -> None:
    """El contenido ORIGINAL completo debe estar dentro de ``box`` en la salida."""
    with Image.open(src) as s, Image.open(out_path) as o:
        src_im = s.convert("RGB")
        out_im = o.convert("RGB")
    x0, y0, x1, y1 = box
    crop = out_im.crop(box)
    ref = src_im.resize(crop.size, Image.Resampling.LANCZOS)
    diff = ImageChops.difference(crop, ref)
    mean = sum(ImageStat.Stat(diff).mean) / 3
    assert mean < 14, f"el contenido cambió dentro de la caja (diferencia media {mean:.1f})"
    if check_edges:
        cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
        assert close_to(out_im.getpixel((cx, y0 + 2)), RED), "falta el borde superior"
        assert close_to(out_im.getpixel((cx, y1 - 3)), BLUE), "falta el borde inferior"
        assert close_to(out_im.getpixel((x0 + 2, cy)), GREEN), "falta el borde izquierdo"
        assert close_to(out_im.getpixel((x1 - 3, cy)), YELLOW), "falta el borde derecho"


def save_image(path: Path, im: Image.Image, fmt: str = "JPEG", **kwargs: Any) -> Path:
    im.save(path, fmt, **kwargs)
    return path


def run_ffmpeg(tools: MediaTools, args: list[str]) -> None:
    subprocess.run(  # noqa: S603
        [str(tools.ffmpeg), "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *args],
        check=True,
        timeout=180,
        stdin=subprocess.DEVNULL,
        capture_output=True,
    )


def make_video(
    tools: MediaTools,
    path: Path,
    *,
    size: str = "320x240",
    duration: float = 4,
    rate: int = 25,
    audio: bool = True,
    vcodec: str = "libx264",
    metadata: bool = False,
) -> Path:
    args = ["-f", "lavfi", "-i", f"testsrc=size={size}:rate={rate}:duration={duration}"]
    if audio:
        args += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={duration}"]
    args += ["-c:v", vcodec, "-pix_fmt", "yuv420p"]
    if vcodec == "libx265":
        args += ["-tag:v", "hvc1", "-x265-params", "log-level=none"]
    if audio:
        args += ["-c:a", "aac", "-shortest"]
    if metadata:
        loc = "+04.6097-074.0817/"
        args += [
            "-metadata",
            "title=Secreto",
            "-metadata",
            f"location={loc}",
            "-metadata",
            f"com.apple.quicktime.location.ISO6709={loc}",
            "-movflags",
            "use_metadata_tags",
        ]
    run_ffmpeg(tools, [*args, str(path)])
    return path


def ffprobe_json(tools: MediaTools, path: Path) -> dict[str, Any]:
    out = subprocess.run(  # noqa: S603
        [
            str(tools.ffprobe),
            "-v",
            "error",
            "-show_format",
            "-show_streams",
            "-of",
            "json",
            str(path),
        ],
        check=True,
        capture_output=True,
        timeout=60,
        stdin=subprocess.DEVNULL,
    )
    data: dict[str, Any] = json.loads(out.stdout)
    return data


def mp4_atoms(path: Path) -> list[str]:
    """Nombres de las cajas de primer nivel de un MP4."""
    atoms: list[str] = []
    with path.open("rb") as fh:
        while True:
            head = fh.read(8)
            if len(head) < 8:
                break
            size = int.from_bytes(head[:4], "big")
            atoms.append(head[4:8].decode("latin-1"))
            if size == 1:
                size = int.from_bytes(fh.read(8), "big")
                fh.seek(size - 16, 1)
            elif size == 0:
                break
            else:
                fh.seek(size - 8, 1)
    return atoms


def extract_frame(tools: MediaTools, video: Path, out_png: Path) -> Path:
    run_ffmpeg(tools, ["-i", str(video), "-frames:v", "1", str(out_png)])
    return out_png
