"""HTML de la pantalla de inicio de sesión (``/login``), servida por el backend sin sesión.

Marca REDXORIA (docs/DISENO-REDXORIA.md, sección 8.1). Sin scripts ni estilos en línea (CSP
``default-src 'none'``): solo la hoja ``/auth/login.css`` y las fuentes de ``/auth/fonts/``.
El mensaje de error sale de una lista FIJA por código; nunca se refleja texto de la URL.
"""

from __future__ import annotations

import html
from functools import cache
from pathlib import Path
from typing import Final
from urllib.parse import quote

from app.auth.google_login import LOGIN_ERROR_MESSAGES

STATIC_DIR: Final[Path] = Path(__file__).resolve().parent / "static"
CSS_FILE: Final[Path] = STATIC_DIR / "login.css"
FONTS_DIR: Final[Path] = STATIC_DIR / "fonts"
#: Lista blanca EXACTA de fuentes que sirve ``/auth/fonts/{archivo}`` (nada más se lee del disco).
LOGIN_FONT_FILES: Final[frozenset[str]] = frozenset(
    {"geist-latin-wght-normal.woff2", "instrument-serif-latin-400-normal.woff2"}
)
PUBLIC_PRIVACY_URL: Final[str] = (
    "https://charlieviloria98.github.io/perchas-colombia-legal/privacidad.html"
)
PUBLIC_TERMS_URL: Final[str] = (
    "https://charlieviloria98.github.io/perchas-colombia-legal/terminos.html"
)
INFO_CODES: Final[frozenset[str]] = frozenset({"sesion_cerrada"})
BRAND: Final[str] = "REDXORIA"

#: Logotipo: cuadrado rojo con una «X» de dos trazos (uno atenuado). Decorativo junto al texto.
_LOGO: Final[str] = (
    '<svg class="logo" width="40" height="40" viewBox="0 0 32 32" aria-hidden="true" '
    'focusable="false"><rect class="lm-bg" width="32" height="32" rx="9"/>'
    '<path class="lm-x" d="M10 10L22 22"/><path class="lm-x lm-x2" d="M22 10L10 22"/></svg>'
)

# Logotipo «G» oficial de Google (colores de la marca, sin texto).
_GOOGLE_G: Final[str] = (
    '<svg width="20" height="20" viewBox="0 0 48 48" aria-hidden="true" focusable="false">'
    '<path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0'
    ' 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z"/>'
    '<path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26'
    ' 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z"/>'
    '<path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19'
    'C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z"/>'
    '<path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16'
    ' 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z"/></svg>'
)

#: Íconos de los avisos (error: triángulo; información: círculo con «i»). Decorativos.
_ICON_ERROR: Final[str] = (
    '<svg class="notice-icon" width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" '
    'focusable="false"><path d="M8 1.75 15 14.25H1L8 1.75Z"/><path d="M8 6.25v3.5M8 12v.01"/>'
    "</svg>"
)
_ICON_INFO: Final[str] = (
    '<svg class="notice-icon" width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" '
    'focusable="false"><circle cx="8" cy="8" r="6.5"/><path d="M8 7.25v4M8 4.75v.01"/></svg>'
)


#: Ícono de la pestaña en línea (``img-src data:`` lo permite): sin él, el navegador pediría
#: ``/favicon.ico`` sin sesión y recibiría 401.
_FAVICON: Final[str] = "data:image/svg+xml," + quote(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect width="32" height="32" rx="9" fill="#E5484D"/>'
    '<path d="M10 10L22 22" stroke="#fff" stroke-width="2.6" stroke-linecap="round"/>'
    '<path d="M22 10L10 22" stroke="#fff" stroke-opacity=".55" stroke-width="2.6" '
    'stroke-linecap="round"/></svg>',
    safe="",
)


def _notice(error_code: str | None) -> str:
    if not error_code or error_code not in LOGIN_ERROR_MESSAGES:
        return ""
    if error_code in INFO_CODES:
        kind, role, live, icon = "info", "status", "polite", _ICON_INFO
    else:
        kind, role, live, icon = "error", "alert", "assertive", _ICON_ERROR
    return (
        f'<p class="notice notice-{kind}" role="{role}" aria-live="{live}">{icon}'
        f"<span>{html.escape(LOGIN_ERROR_MESSAGES[error_code])}</span></p>"
    )


def render_login_page(error_code: str | None) -> str:
    notice = _notice(error_code)
    return (
        '<!doctype html><html lang="es"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta name="referrer" content="no-referrer">'
        '<meta name="color-scheme" content="dark light">'
        f"<title>Iniciar sesión · {BRAND}</title>"
        f'<link rel="icon" href="{_FAVICON}">'
        '<link rel="preload" href="/auth/fonts/geist-latin-wght-normal.woff2" as="font" '
        'type="font/woff2" crossorigin>'
        '<link rel="stylesheet" href="/auth/login.css"></head><body class="login">'
        '<div class="halo" aria-hidden="true"></div>'
        '<div class="grid-dots" aria-hidden="true"></div>'
        '<div class="page">'
        '<main class="card" aria-labelledby="titulo">'
        f'<div class="brand">{_LOGO}<span class="brand-word">{BRAND}</span></div>'
        '<h1 id="titulo">Inicie sesión</h1>'
        '<p class="lead">Entre con la cuenta de Google que su administrador autorizó.</p>'
        f"{notice}"
        f'<a class="google" href="/api/auth/google/start">{_GOOGLE_G}'
        "<span>Continuar con Google</span></a>"
        f'<p class="consent">Al continuar, acepta la Política de privacidad y que {BRAND} guarde '
        "su correo, su nombre y la fecha de su último acceso para controlar quién entra.</p>"
        f'<p class="help">Solo entran los correos que su administrador registró. {BRAND} solo '
        "recibe de Google su nombre y su correo; no accede a su Gmail ni a sus archivos al "
        "iniciar sesión.</p>"
        "</main>"
        '<footer class="legal">'
        f'<a href="{PUBLIC_TERMS_URL}" rel="noopener noreferrer">Términos</a>'
        '<span aria-hidden="true">·</span>'
        f'<a href="{PUBLIC_PRIVACY_URL}" rel="noopener noreferrer">Política de privacidad</a>'
        '<span aria-hidden="true">·</span>'
        f"<span>© 2026 {BRAND}</span>"
        "</footer>"
        "</div></body></html>"
    )


def login_css() -> bytes:
    return CSS_FILE.read_bytes()


def login_font(name: str) -> bytes | None:
    """Bytes de una fuente de la lista blanca, o ``None``. Nunca arma rutas con otros nombres.

    B-2: los bytes se guardan en memoria al primer uso (la lista blanca es fija y pequeña).
    """
    if name not in LOGIN_FONT_FILES:
        return None
    return _read_login_font(name)


@cache
def _read_login_font(name: str) -> bytes | None:
    path = FONTS_DIR / name
    return path.read_bytes() if path.is_file() else None
