from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from app.media import MediaAdapter, MediaToolError, MediaTools, WorkDir
from app.media.process import sha256_file
from tests.media.helpers import make_video


@pytest.fixture(scope="session")
def tools() -> MediaTools:
    """FFmpeg real con su huella fijada en la propia sesión (P-02)."""
    try:
        found = MediaTools.find()
    except MediaToolError:
        pytest.skip("FFmpeg/FFprobe no están en el PATH")
    return MediaTools.locate(
        expected_sha256={
            "ffmpeg": sha256_file(found.ffmpeg),
            "ffprobe": sha256_file(found.ffprobe),
        }
    )


@pytest.fixture
def src_dir(tmp_path: Path) -> Path:
    d = tmp_path / "origen"
    d.mkdir()
    return d


@pytest.fixture
def workdir(tmp_path: Path) -> Iterator[WorkDir]:
    with WorkDir.session(tmp_path / "trabajo") as wd:
        yield wd


@pytest.fixture
def adapter(workdir: WorkDir) -> MediaAdapter:
    """Adaptador sin FFmpeg (suficiente para imágenes)."""
    return MediaAdapter(workdir)


@pytest.fixture
def video_adapter(workdir: WorkDir, tools: MediaTools) -> MediaAdapter:
    return MediaAdapter(workdir, tools=tools)


@pytest.fixture(scope="session")
def videos(tools: MediaTools, tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """Videos de prueba generados con ffmpeg (lavfi testsrc/sine), una sola vez."""
    d = tmp_path_factory.mktemp("videos")
    return {
        "basic": make_video(tools, d / "basico.mp4"),
        "noaudio": make_video(tools, d / "sinaudio.mp4", audio=False),
        "meta": make_video(tools, d / "meta.mov", metadata=True),
        "wide": make_video(tools, d / "ancho.mp4", size="640x96"),
        "low_fps": make_video(tools, d / "fps12.mp4", rate=12),
        "high_fps": make_video(tools, d / "fps100.mp4", size="160x120", rate=100),
        "short": make_video(tools, d / "corto.mp4", duration=2),
        "long": make_video(tools, d / "largo.mp4", size="160x120", rate=5, duration=40),
        "hevc": make_video(tools, d / "hevc.mp4", vcodec="libx265"),
    }
