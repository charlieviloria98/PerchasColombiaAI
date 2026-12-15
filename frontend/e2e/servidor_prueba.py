"""Servidor de PRUEBA para las pruebas de navegador (Playwright). No es parte de la aplicación.

Arranca el backend real (``app.main.create_app``) en MODO SIMULADOR, sin red externa:
  * directorio de datos y puerto recibidos por entorno (PERCHAS_DATA_DIR, PERCHAS_PORT);
  * almacén de secretos EN MEMORIA (no toca el Administrador de credenciales);
  * el token de arranque se entrega por el MISMO mecanismo que la app (FileBootstrapSink:
    <datos>/run/bootstrap.token, de un solo uso, 120 s). La seguridad (Host, Origin, CSRF,
    sesión, CSP) no se modifica;
  * como el backend de esta versión sirve un marcador en "/" y no el panel, se sirve aquí el
    build del frontend (carpeta dist) con la misma app y, por tanto, bajo las mismas cabeceras;
  * siembra 3 archivos de Drive simulados (imagen local generada) y una fuente local de medios,
    para poder crear publicaciones manuales sin Google. Google y Composio quedan desconectados.

Uso:  python servidor_prueba.py <carpeta_dist>
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from fastapi import Request
from fastapi import Response
from fastapi.responses import FileResponse, JSONResponse

from app.core.config import get_settings
from app.core.bootstrap_delivery import FileBootstrapSink
from app.core.secrets import InMemorySecretStore
from app.main import create_app
from app.tenancy.build import build_tenant_host
from app.tenancy.secrets import FallbackSecretStore
from app.models.content import MediaFile
from app.models.enums import MediaType
from app.integrations.google.constants import KEY_DRIVE_ROOT
from app.repositories.google_state_repository import GoogleStateRepository
from app.services.drive_tree import DriveTree, FolderNode
from app.storage.migrate import upgrade_to_head
from app.wiring.install import WiringOptions

import uvicorn


class _LocalSource:
    """Entrega una imagen (o el video de prueba) local para cualquier archivo del inventario simulado."""

    def __init__(self, path: Path, video: Path | None = None) -> None:
        self._path = path
        self._video = video

    def fetch(self, drive_file_id: str) -> Path | None:
        if drive_file_id.startswith("e2e-vid"):
            return self._video
        return self._path if drive_file_id.startswith("e2e-") else None


def _make_video_and_song(video: Path, song: Path) -> bool:
    """Video corto (con sonido) y una canción MP3 generados con FFmpeg. Sin FFmpeg: no hay video."""
    import subprocess

    from app.media.errors import MediaToolError
    from app.media.process import MediaTools

    from app.media.toolpin import write_pins

    try:
        found = MediaTools.find()
    except MediaToolError:
        return False
    # Como hace install.ps1: huella de FFmpeg en la carpeta de datos (temporal) de la prueba.
    write_pins({"ffmpeg": found.ffmpeg, "ffprobe": found.ffprobe})
    ffmpeg = str(found.ffmpeg)
    video.parent.mkdir(parents=True, exist_ok=True)
    song.parent.mkdir(parents=True, exist_ok=True)
    base = [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y"]
    subprocess.run(  # noqa: S603 - FFmpeg local, argumentos fijos
        [*base, "-f", "lavfi", "-i", "testsrc=size=720x1280:rate=25:duration=5",
         "-f", "lavfi", "-i", "sine=frequency=330:duration=5",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(video)],
        check=True, timeout=120,
    )  # fmt: skip
    subprocess.run(  # noqa: S603
        [*base, "-f", "lavfi", "-i", "sine=frequency=523:duration=3",
         "-c:a", "libmp3lame", str(song)],
        check=True, timeout=60,
    )  # fmt: skip
    return True


def _make_jpeg(path: Path) -> None:
    from PIL import Image

    path.parent.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", (1200, 1000), (200, 40, 40))
    for x in range(0, 1200, 40):
        for y in range(0, 1000, 40):
            image.paste((x % 255, y % 255, (x + y) % 255), (x, y, x + 20, y + 20))
    image.save(path, "JPEG", quality=88)


def main(dist: Path) -> None:
    settings = get_settings()
    platform_store = InMemorySecretStore()
    app = create_app(
        settings,
        bootstrap_sink=FileBootstrapSink(settings.bootstrap_token_path),
        secret_store=platform_store,
        start_automation=True,
        integrations=WiringOptions(start_jobs=False),
    )
    upgrade_to_head(app.state.engine)
    source_path = settings.tmp_dir / "fuentes" / "e2e.jpg"
    _make_jpeg(source_path)
    # Música de fondo: un video de prueba y una canción (la prueba 08 la sube desde e2e/cancion.mp3).
    video_path = settings.tmp_dir / "fuentes" / "e2e-video.mp4"
    has_video = _make_video_and_song(video_path, settings.data_dir / "e2e" / "cancion.mp3")
    app.state.planning.media_source = _LocalSource(source_path, video_path if has_video else None)
    with app.state.session_factory() as db:
        for n in range(1, 4):
            db.add(
                MediaFile(
                    drive_file_id=f"e2e-img-{n}",
                    name=f"bordado-{n}.jpg",
                    media_type=MediaType.IMAGEN,
                    md5=f"{n}" * 32,
                    mime_type="image/jpeg",
                    width=1200,
                    height=1000,
                )
            )
        if has_video:
            db.add(
                MediaFile(
                    drive_file_id="e2e-vid-1",
                    name="video-taller.mp4",
                    media_type=MediaType.VIDEO,
                    md5="9" * 32,
                    mime_type="video/mp4",
                    width=720,
                    height=1280,
                )
            )
        db.commit()
    # Inventario de Drive simulado (arbol y carpeta raiz) para que /api/drive/files liste los archivos.
    with app.state.session_factory() as db:
        tree = DriveTree(
            root_id="e2e-root",
            root_name="Perchas (simulado)",
            folders={
                "e2e-bordados": FolderNode(
                    name="01_Bordados", parent="e2e-root", path="01_Bordados", top="e2e-bordados"
                )
            },
            files={
                **{f"e2e-img-{n}": {"p": "e2e-bordados"} for n in range(1, 4)},
                "e2e-vid-1": {"p": "e2e-bordados"},
            },
        )
        repo = GoogleStateRepository(db)
        tree.save(repo)
        repo.put(KEY_DRIVE_ROOT, {"id": "e2e-root", "nombre": "Perchas (simulado)"})
        db.commit()

    # Se sirve el build del panel (salvo E2E_PANEL=backend: entonces lo sirve el propio backend).
    # /api y /bootstrap siguen siendo los reales.
    index = dist / "index.html"
    root = dist.resolve()

    async def panel(request: Request, path: str = "") -> Response:
        if path.startswith("api/") or path == "api":
            return JSONResponse({"error": {"code": "no_encontrado", "message": "No existe."}}, 404)
        candidate = (dist / path).resolve()
        if path and candidate.is_file() and root in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(index)

    if os.environ.get("E2E_PANEL") != "backend":
        # "/" se coloca ANTES del marcador del backend; el comodín va al final (tras /api y /bootstrap).
        app.add_api_route("/", panel, methods=["GET"], include_in_schema=False)
        app.router.routes.insert(0, app.router.routes.pop())
        app.add_api_route("/{path:path}", panel, methods=["GET"], include_in_schema=False)

    print(f"E2E_SERVIDOR_LISTO puerto={settings.port}", flush=True)
    # Etapa 2: igual que en producción, cada cliente tiene su propia instancia y base.
    host = build_tenant_host(
        app,
        settings=settings,
        secret_store_for=lambda _cid: FallbackSecretStore(InMemorySecretStore(), platform_store),
        integrations=WiringOptions(start_jobs=False),
    )
    uvicorn.run(host, host=settings.host, port=settings.port, log_config=None, access_log=False)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
