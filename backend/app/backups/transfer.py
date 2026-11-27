"""Destinos sugeridos e importación de respaldos (``.pcbk``) desde otro equipo o una USB.

La importación NO confía en nada del archivo subido: el nombre lo genera la app, se copia por
trozos con tope de tamaño, se comprueba la firma del contenedor cifrado y su cabecera, y se
registra para restaurarlo después con la frase de paso y el código (F7-04), como cualquier otro.
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import string
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Final

from sqlalchemy.orm import Session, sessionmaker

from app.backups.crypto import MAGIC, MAX_HEADER_BYTES
from app.backups.destination import (
    DRIVE_REMOVABLE,
    FILE_SUFFIX,
    drive_kind,
    new_backup_path,
)
from app.core.audit import AuditService
from app.core.clock import Clock
from app.core.errors import ValidationAppError
from app.models.ai_analytics import Backup
from app.models.enums import BackupStatus
from app.schemas.backups import BackupItem

#: Tope del archivo importado (el respaldo de un negocio pequeño pesa pocos MB).
MAX_IMPORT_BYTES: Final[int] = 256 * 1024 * 1024
CHUNK: Final[int] = 1024 * 1024
FOLDER_NAME: Final[str] = "Respaldos Perchas"


@dataclass(frozen=True)
class Suggested:
    ruta: str
    etiqueta: str


def suggested_destinations(
    documents: Path | None = None,
    *,
    drives: Callable[[], list[str]] | None = None,
) -> list[Suggested]:
    """Carpeta Documentos/Respaldos Perchas (si Documentos existe) y unidades extraíbles."""
    found: list[Suggested] = []
    docs = documents if documents is not None else Path.home() / "Documents"
    if docs.is_dir():
        folder = docs / FOLDER_NAME
        with contextlib.suppress(OSError):
            folder.mkdir(exist_ok=True)
        if folder.is_dir():
            found.append(Suggested(str(folder), "Documentos / Respaldos Perchas"))
    letters = drives() if drives is not None else _removable_drives()
    for root in letters:
        found.append(Suggested(root, f"Unidad extraíble {root.rstrip(chr(92))}"))
    return found


def _removable_drives() -> list[str]:
    if os.name != "nt":
        return []
    roots = []
    for letter in string.ascii_uppercase:
        root = f"{letter}:\\"
        if drive_kind(root) == DRIVE_REMOVABLE and os.path.isdir(root):
            roots.append(root)
    return roots


def _check_header(head: bytes) -> None:
    """Firma ``PCBKUP01`` + largo + cabecera JSON de la forma esperada (sin descifrar)."""
    if not head.startswith(MAGIC):
        raise ValidationAppError("El archivo no es un respaldo de Perchas (firma no válida).")
    offset = len(MAGIC)
    header_len = int.from_bytes(head[offset : offset + 2], "big")
    if not 0 < header_len <= MAX_HEADER_BYTES:
        raise ValidationAppError("El archivo no es un respaldo de Perchas (cabecera no válida).")
    try:
        header = json.loads(head[offset + 2 : offset + 2 + header_len].decode("ascii"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValidationAppError("El archivo no es un respaldo de Perchas.") from exc
    if not isinstance(header, dict) or header.get("cipher") != "AES-256-GCM":
        raise ValidationAppError("El archivo no es un respaldo de Perchas.")


def import_backup(
    *,
    source: BinaryIO,
    filename: str | None,
    content_type: str | None,
    backups_dir: Path,
    tmp_dir: Path,
    factory: sessionmaker[Session],
    clock: Clock,
    audit_key: bytes | None,
    session_ref: str | None,
    max_bytes: int | None = None,
) -> BackupItem:
    """Copia el archivo a la carpeta de respaldos con nombre propio y lo registra."""
    max_bytes = MAX_IMPORT_BYTES if max_bytes is None else max_bytes
    name = (filename or "").strip().replace("\\", "/").rsplit("/", 1)[-1]
    if not name.lower().endswith(FILE_SUFFIX):
        raise ValidationAppError(f"Solo se aceptan archivos de respaldo {FILE_SUFFIX}.")
    if content_type and content_type.split(";")[0].strip().lower() not in (
        "application/octet-stream",
        "application/x-perchas-backup",
        "binary/octet-stream",
    ):
        raise ValidationAppError("El tipo de archivo no es el de un respaldo.")
    tmp_dir.mkdir(parents=True, exist_ok=True)
    backups_dir.mkdir(parents=True, exist_ok=True)
    tmp = tmp_dir / f"import-{os.urandom(6).hex()}.part"
    total = 0
    try:
        with tmp.open("xb") as out:
            while chunk := source.read(CHUNK):
                total += len(chunk)
                if total > max_bytes:
                    raise ValidationAppError(
                        f"El archivo supera el tamaño máximo ({max_bytes // (1024 * 1024)} MB)."
                    )
                out.write(chunk)
        if total < len(MAGIC) + 2 + 12 + 16:
            raise ValidationAppError("El archivo está vacío o incompleto.")
        with tmp.open("rb") as handle:
            _check_header(handle.read(len(MAGIC) + 2 + MAX_HEADER_BYTES))
        digest = _sha256_file(tmp)
        dest = new_backup_path(backups_dir, clock.now())
        with tmp.open("rb") as src, dest.open("xb") as dst:
            shutil.copyfileobj(src, dst, CHUNK)
    finally:
        tmp.unlink(missing_ok=True)
    now = clock.now()
    with factory() as session:
        row = Backup(
            path=str(dest),
            size_bytes=total,
            sha256=digest,
            status=BackupStatus.COMPLETADO,
            completed_at=now,
            created_at=now,
            updated_at=now,
        )
        session.add(row)
        session.flush()
        AuditService(session, clock, audit_key).record(
            actor="panel",
            action="backup.import",
            entity_type="backups",
            entity_id=str(row.id),
            payload={"sesion": session_ref, "tamano": total, "sha256": digest},
        )
        session.commit()
        return BackupItem(id=row.id, creado_en=now.isoformat(), tamano_bytes=total, valido=None)


def _sha256_file(path: Path) -> str:
    import hashlib

    h = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(CHUNK):
            h.update(chunk)
    return h.hexdigest()


__all__ = ["MAX_IMPORT_BYTES", "Suggested", "import_backup", "suggested_destinations"]
