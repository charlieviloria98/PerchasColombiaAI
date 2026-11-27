"""``install.ps1 -Comprobar``: solo lectura; informa de Node, FFmpeg, panel y accesos directos."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "install.ps1"

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="PowerShell de Windows")


def _run(env_extra: dict[str, str]) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, **env_extra}
    return subprocess.run(  # noqa: S603
        [  # noqa: S607
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(SCRIPT),
            "-Comprobar",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=100,
        check=False,
    )


def test_comprobar_no_crea_nada_y_avisa_de_los_accesos_directos(tmp_path: Path) -> None:
    desktop = tmp_path / "escritorio"
    desktop.mkdir()
    tools = tmp_path / "ffmpeg"
    tools.mkdir()
    (tools / "ffmpeg.exe").write_bytes(b"")
    (tools / "ffprobe.exe").write_bytes(b"")
    result = _run({"PERCHAS_DESKTOP_DIR": str(desktop), "PERCHAS_FFMPEG_DIR": str(tools)})
    assert result.returncode == 1  # faltan los accesos directos
    assert "[FALTA] Accesos directos" in result.stdout
    assert "FFmpeg y FFprobe en" in result.stdout
    assert list(desktop.iterdir()) == []  # solo lectura


def test_comprobar_con_accesos_directos_presentes(tmp_path: Path) -> None:
    desktop = tmp_path / "escritorio"
    desktop.mkdir()
    for name in ("Perchas Colombia AI.lnk", "Pausar Perchas.lnk"):
        (desktop / name).write_bytes(b"")
    result = _run({"PERCHAS_DESKTOP_DIR": str(desktop)})
    assert "[OK] Accesos directos" in result.stdout
    assert "[FALTA] Accesos directos" not in result.stdout
