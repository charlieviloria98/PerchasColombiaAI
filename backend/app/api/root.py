"""Sirve el panel compilado (``frontend/dist``) en ``/`` con respaldo SPA (ADR-016, ADR-018).

Todo pasa por el middleware de seguridad (Host, sesión y cabeceras, incluida la CSP estricta sin
``unsafe-inline``: el ``index.html`` de Vite no lleva scripts ni estilos incrustados).

Reglas:
* ``/api/*`` NUNCA cae en el respaldo SPA: lo desconocido es 404 JSON.
* Un archivo existente se sirve tal cual; los ``assets/`` con hash, con caché larga e inmutable;
  ``index.html`` y el resto, con revalidación.
* Una ruta sin extensión que no es archivo es una ruta del panel: se devuelve ``index.html``.
  Un recurso con extensión que no existe es 404 (nunca HTML disfrazado).
* Sin listado de directorios, sin ``..``, rutas absolutas, dos puntos, barras invertidas,
  enlaces fuera de la carpeta ni coincidencias por mayúsculas (nombre exacto, también en Windows).
* Si falta el panel compilado: página clara con instrucciones (503).
"""

from __future__ import annotations

import mimetypes
from pathlib import Path
from typing import Final, cast

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.errors import error_body

router = APIRouter(tags=["panel"])

ASSET_CACHE: Final[str] = "public, max-age=31536000, immutable"
REVALIDATE_CACHE: Final[str] = "no-cache"
MISSING_PANEL_HTML: Final[str] = (
    '<!doctype html><html lang="es"><head><meta charset="utf-8">'
    "<title>Perchas Colombia AI</title></head><body>"
    "<h1>Falta compilar el panel</h1>"
    "<p>Falta compilar el panel: ejecute install.ps1 y vuelva a abrir Perchas.</p>"
    "</body></html>"
)
_EXTRA_TYPES: Final[dict[str, str]] = {
    ".js": "text/javascript",
    ".mjs": "text/javascript",
    ".css": "text/css",
    ".svg": "image/svg+xml",
    ".woff2": "font/woff2",
    ".woff": "font/woff",
    ".json": "application/json",
    ".webmanifest": "application/manifest+json",
    ".ico": "image/x-icon",
}
_BAD_CHARS: Final[tuple[str, ...]] = ("\\", ":", "\x00")


def _not_found() -> JSONResponse:
    return JSONResponse(error_body("no_encontrado", "No se encontró el recurso."), status_code=404)


def _safe_file(root: Path, rel: str) -> Path | None:
    """Archivo regular DENTRO de ``root`` con el nombre exacto pedido, o ``None``."""
    if not rel or any(c in rel for c in _BAD_CHARS) or any(ord(c) < 32 for c in rel):
        return None
    parts = rel.split("/")
    if any(
        part in ("", ".", "..") or part.startswith(".") or part != part.strip(" .")
        for part in parts
    ):
        return None
    try:
        candidate = (root / rel).resolve(strict=True)
    except (OSError, RuntimeError, ValueError):
        return None
    if not candidate.is_file() or not candidate.is_relative_to(root):
        return None
    # Nombre exacto (Windows ignora mayúsculas; aquí no): coincide con el real del disco.
    if candidate.relative_to(root).as_posix() != rel:
        return None
    return candidate


def _file_response(path: Path, rel: str) -> FileResponse:
    suffix = path.suffix.lower()
    media_type = _EXTRA_TYPES.get(suffix) or mimetypes.guess_type(path.name)[0]
    response = FileResponse(path, media_type=media_type or "application/octet-stream")
    response.headers["Cache-Control"] = (
        ASSET_CACHE if rel.startswith("assets/") else REVALIDATE_CACHE
    )
    return response


def serve_panel(request: Request, rel: str) -> Response:
    if rel == "api" or rel.startswith("api/"):
        return _not_found()
    panel_dir: Path = request.app.state.settings.panel_path
    try:
        root = panel_dir.resolve(strict=True)
    except (OSError, RuntimeError):
        root = None
    index = _safe_file(root, "index.html") if root is not None else None
    last = rel.rsplit("/", 1)[-1]
    if rel and "." in last:  # un recurso: existe o es 404, nunca el respaldo SPA
        found = _safe_file(root, rel) if root is not None else None
        return _file_response(found, rel) if found is not None else _not_found()
    if index is None:
        return HTMLResponse(
            MISSING_PANEL_HTML, status_code=503, headers={"Cache-Control": "no-store"}
        )
    plain = bool(rel) and not rel.startswith("/") and not any(c in rel for c in _BAD_CHARS)
    if plain and root is not None and (root / rel).is_dir():
        return _not_found()  # un directorio real (p. ej. /assets) no se lista ni se redirige
    return _file_response(index, "index.html")


@router.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
def root(request: Request) -> Response:
    return serve_panel(request, "")


def install_panel_fallback(app: FastAPI) -> None:
    """Un 404 de GET/HEAD fuera de ``/api`` es una ruta del panel (respaldo SPA).

    Se hace con el manejador del 404 (y no con una ruta comodín) para que ninguna ruta añadida
    después quede tapada y para conservar el 405 y el 404 JSON del resto de la API.
    """
    previous = app.exception_handlers.get(StarletteHTTPException)

    async def handler(request: Request, exc: Exception) -> Response:
        http_exc = cast(StarletteHTTPException, exc)
        path = str(request.scope.get("path", ""))
        if (
            http_exc.status_code == 404
            and request.method in ("GET", "HEAD")
            and not (path == "/api" or path.startswith("/api/"))
        ):
            return await run_in_threadpool(serve_panel, request, path[1:])
        if previous is None:
            return _not_found()
        result = previous(request, exc)
        return result if isinstance(result, Response) else await result

    app.add_exception_handler(StarletteHTTPException, handler)
