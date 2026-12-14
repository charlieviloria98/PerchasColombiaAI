"""HTML de la pantalla de inicio de sesión (``/login``), servida por el backend sin sesión.

Sin scripts ni estilos en línea (CSP ``default-src 'none'``): solo la hoja ``/auth/login.css``.
El mensaje de error sale de una lista FIJA por código; nunca se refleja texto de la URL.
"""

from __future__ import annotations

import html
from pathlib import Path
from typing import Final
from urllib.parse import quote

from app.auth.google_login import LOGIN_ERROR_MESSAGES

CSS_FILE: Final[Path] = Path(__file__).resolve().parent / "static" / "login.css"
PUBLIC_PRIVACY_URL: Final[str] = (
    "https://charlieviloria98.github.io/perchas-colombia-legal/privacidad.html"
)
INFO_CODES: Final[frozenset[str]] = frozenset({"sesion_cerrada"})

_LOGO: Final[str] = (
    '<svg width="40" height="40" viewBox="0 0 32 32" role="img" aria-label="Perchas Colombia AI">'
    '<rect class="lm-bg" width="32" height="32" rx="9"/>'
    '<path class="lm-p" d="M12 24.5V8.5h5.2a4.6 4.6 0 0 1 0 9.2H12"/>'
    '<path class="lm-hilo" d="M12 24.5c3.2.4 6.6-.2 9.6-2"/>'
    '<circle class="lm-nudo" cx="22.6" cy="21.9" r="1.3"/></svg>'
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


#: Ícono de la pestaña en línea (``img-src data:`` lo permite): sin él, el navegador pediría
#: ``/favicon.ico`` sin sesión y recibiría 401.
_FAVICON: Final[str] = "data:image/svg+xml," + quote(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect width="32" height="32" rx="9" fill="#1f3a5f"/>'
    '<path d="M12 24.5V8.5h5.2a4.6 4.6 0 0 1 0 9.2H12" fill="none" stroke="#fff" '
    'stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>'
    '<path d="M12 24.5c3.2.4 6.6-.2 9.6-2" fill="none" stroke="#e58ab6" stroke-width="1.6" '
    'stroke-linecap="round" stroke-dasharray="2.2 2"/></svg>',
    safe="",
)


def render_login_page(error_code: str | None) -> str:
    notice = ""
    if error_code and error_code in LOGIN_ERROR_MESSAGES:
        kind = "info" if error_code in INFO_CODES else "error"
        role = "status" if kind == "info" else "alert"
        notice = (
            f'<p class="notice notice-{kind}" role="{role}">'
            f"{html.escape(LOGIN_ERROR_MESSAGES[error_code])}</p>"
        )
    return (
        '<!doctype html><html lang="es"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta name="referrer" content="no-referrer">'
        "<title>Iniciar sesión · Perchas Colombia AI</title>"
        f'<link rel="icon" href="{_FAVICON}">'
        '<link rel="stylesheet" href="/auth/login.css"></head><body>'
        '<main class="card" aria-labelledby="titulo">'
        f'<div class="brand">{_LOGO}<span><span class="brand-name">Perchas Colombia</span>'
        '<span class="brand-tag">Asistente AI</span></span></div>'
        '<h1 id="titulo">Inicie sesión</h1>'
        '<p class="lead">Entre con la cuenta de Google que el administrador autorizó para su '
        "empresa.</p>"
        f"{notice}"
        '<p class="consent">Al continuar, acepta la Política de privacidad y que Perchas guarde '
        "su correo, su nombre y la fecha de su último acceso para controlar quién entra.</p>"
        f'<a class="google" href="/api/auth/google/start">{_GOOGLE_G}'
        "<span>Continuar con Google</span></a>"
        '<p class="help">Solo pueden entrar los correos registrados por el administrador. '
        "Perchas solo recibe de Google su nombre y su correo; no accede a su Gmail ni a sus "
        f'archivos al iniciar sesión. <a href="{PUBLIC_PRIVACY_URL}" rel="noopener noreferrer">'
        "Política de privacidad</a></p>"
        "</main></body></html>"
    )


def login_css() -> bytes:
    return CSS_FILE.read_bytes()
