"""ACL de Windows: verificación de la carpeta de datos y endurecimiento de archivos (T-16, F1-12).

Usa ``icacls /save`` (SDDL, independiente del idioma de Windows) y ``whoami`` con rutas
absolutas de System32. Sin dependencias externas.
"""

from __future__ import annotations

import logging
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

logger = logging.getLogger(__name__)

# Principales "amplios": si tienen acceso, otros usuarios del PC pueden leer los datos.
BROAD_TRUSTEES: Final[frozenset[str]] = frozenset(
    {
        "WD",  # Todos (Everyone)
        "BU",  # Usuarios (BUILTIN\Users)
        "AU",  # Usuarios autenticados
        "IU",  # Interactivo
        "NU",  # Red
        "AN",  # Anónimo
        "LG",  # Invitados locales
        "S-1-1-0",
        "S-1-5-11",
        "S-1-5-32-545",
        "S-1-5-32-546",
    }
)
# Principales de confianza además del usuario actual.
TRUSTED_TRUSTEES: Final[frozenset[str]] = frozenset(
    {"SY", "BA", "CO", "OW", "S-1-5-18", "S-1-5-32-544", "S-1-3-0", "S-1-3-4"}
)
_ACE_RE = re.compile(r"\(([^()]*)\)")


@dataclass(frozen=True)
class AclReport:
    """Resultado de revisar una ACL."""

    broad: tuple[str, ...] = field(default_factory=tuple)  # acceso para todos/usuarios
    unknown: tuple[str, ...] = field(default_factory=tuple)  # otras cuentas con acceso

    @property
    def ok(self) -> bool:
        return not self.broad and not self.unknown


def _system32(exe: str) -> str:
    return str(Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / exe)


def analyze_sddl(sddl: str, current_user_sid: str) -> AclReport:
    """Analiza un SDDL: lista los principales con permiso de acceso que no son de confianza."""
    dacl = sddl.split("S:", 1)[0]
    broad: list[str] = []
    unknown: list[str] = []
    for ace in _ACE_RE.findall(dacl):
        parts = ace.split(";")
        if len(parts) < 6 or parts[0] not in {"A", "OA"}:
            continue  # solo ACE de tipo "permitir"; las condicionales/denegar no amplían acceso
        trustee = parts[5].strip().upper()
        if trustee == current_user_sid.upper() or trustee in TRUSTED_TRUSTEES:
            continue
        bucket = broad if trustee in BROAD_TRUSTEES else unknown
        if trustee not in bucket:
            bucket.append(trustee)
    return AclReport(broad=tuple(broad), unknown=tuple(unknown))


def current_user_sid() -> str:
    """SID del usuario actual (vía ``whoami /user``)."""
    result = subprocess.run(  # noqa: S603 - ruta absoluta, sin shell ni entrada externa
        [_system32("whoami.exe"), "/user", "/fo", "csv", "/nh"],
        capture_output=True,
        text=True,
        timeout=15,
        check=True,
    )
    match = re.search(r"S-1-5-[\d-]+", result.stdout)
    if not match:
        raise RuntimeError("No se pudo determinar el SID del usuario actual")
    return match.group(0)


def read_sddl(path: Path) -> str:
    """DACL de ``path`` en formato SDDL (``icacls /save``)."""
    fd, tmp_name = tempfile.mkstemp(prefix="perchas-acl-", suffix=".txt")
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        subprocess.run(  # noqa: S603 - ruta absoluta, argumentos fijos
            [_system32("icacls.exe"), str(path), "/save", str(tmp), "/c"],
            capture_output=True,
            timeout=30,
            check=True,
        )
        text = tmp.read_bytes().decode("utf-16-le", errors="replace")
    finally:
        tmp.unlink(missing_ok=True)
    for line in text.splitlines():
        if line.startswith("D:"):
            return line.strip()
    raise RuntimeError("icacls no devolvió una DACL")


def check_directory_acl(path: Path) -> AclReport:
    """Revisa la ACL de ``path``. Solo Windows."""
    if sys.platform != "win32":
        raise RuntimeError("La verificación de ACL solo está disponible en Windows")
    return analyze_sddl(read_sddl(path), current_user_sid())


def restrict_to_current_user(path: Path) -> None:
    """Deja ``path`` accesible solo para el usuario actual (sin herencia). Solo Windows."""
    if sys.platform != "win32":
        raise RuntimeError("El endurecimiento de ACL solo está disponible en Windows")
    sid = current_user_sid()
    subprocess.run(  # noqa: S603 - ruta absoluta, argumentos controlados por el código
        [_system32("icacls.exe"), str(path), "/inheritance:r", "/grant:r", f"*{sid}:F"],
        capture_output=True,
        timeout=30,
        check=True,
    )


def warn_unknown_trustees(report: AclReport, path: Path) -> bool:
    """T-16 / B-09: avisa (WARNING en el log y en la consola) si otras cuentas concretas tienen
    acceso a ``path``. No aborta: puede ser una cuenta legítima del propio dueño."""
    if not report.unknown:
        return False
    message = (
        f"Aviso de seguridad: otras cuentas tienen permiso sobre {path} "
        f"({', '.join(report.unknown)}). Si no las reconoces, ejecuta "
        ".\\scripts\\install.ps1 para dejar la carpeta solo para tu usuario."
    )
    logger.warning(message)
    print(message, file=sys.stderr)
    return True


def acl_problem_message(report: AclReport, path: Path) -> str:
    """Mensaje en español para el usuario."""
    names = ", ".join((*report.broad, *report.unknown))
    return (
        f"La carpeta de datos {path} tiene permisos demasiado abiertos ({names}). "
        "Otros usuarios del PC podrían leer la base de datos y los registros. "
        "Ejecuta .\\scripts\\install.ps1 para corregirlo."
    )
