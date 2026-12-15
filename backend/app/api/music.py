"""``/api/musica``: biblioteca de canciones para la música de fondo de los videos.

Sesión obligatoria; subir y quitar exigen además Origin y CSRF (``SecurityMiddleware``). La
subida es multipart (campo ``archivo``) y tiene su propio tope de cuerpo.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, Path, Request, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy.orm import Session

from app.api.health import get_clock
from app.approvals.runtime import AuditKeyDep, SessionRefDep
from app.core.audit import AuditService
from app.core.clock import Clock
from app.core.errors import ConflictError
from app.music.library import MAX_SONGS, MusicLibrary, Song
from app.schemas.music import SongList, SongOut
from app.storage.db import get_session

router = APIRouter(prefix="/api/musica", tags=["musica"])

UPLOAD_PATH = "/api/musica"
UPLOAD_BODY_LIMIT = 31 * 1024 * 1024  # 30 MB de canción + el sobre multipart

SongIdPath = Annotated[str, Path(pattern=r"^[0-9a-f]{64}$")]


def get_library(request: Request) -> MusicLibrary:
    library: MusicLibrary | None = getattr(request.app.state, "music_library", None)
    if library is None:
        raise ConflictError(
            "La música de fondo no está disponible en esta instalación.",
            code="musica_no_disponible",
        )
    return library


LibraryDep = Annotated[MusicLibrary, Depends(get_library)]


def _out(song: Song) -> SongOut:
    return SongOut(
        id=song.id,
        nombre=song.nombre,
        formato=song.formato,
        duracion_s=song.duracion_s,
        bytes=song.bytes,
        subida_en=song.subida_en,
        audio_url=f"/api/musica/{song.id}/audio",
    )


def _audit(
    db: Session,
    clock: Clock,
    key: bytes | None,
    action: str,
    song_id: str,
    session_ref: str | None,
) -> None:
    AuditService(db, clock, key).record(
        actor="panel",
        action=action,
        entity_type="cancion",
        entity_id=song_id,
        payload={"sesion": session_ref},
    )
    db.commit()


@router.get("", response_model=SongList)
def list_songs(library: LibraryDep) -> SongList:
    return SongList(
        items=[_out(s) for s in library.list()],
        max_bytes=library.max_bytes,
        max_canciones=MAX_SONGS,
    )


@router.post("", response_model=SongOut, status_code=201)
def upload_song(
    archivo: Annotated[UploadFile, File()],
    library: LibraryDep,
    db: Annotated[Session, Depends(get_session)],
    clock: Annotated[Clock, Depends(get_clock)],
    audit_key: AuditKeyDep,
    session_ref: SessionRefDep,
) -> SongOut:
    """Sube una canción MP3 o M4A. Se guarda solo el audio, sin carátula ni etiquetas."""
    song = library.add(archivo.file, archivo.filename)
    _audit(db, clock, audit_key, "musica.subir", song.id, session_ref)
    return _out(song)


@router.get("/{song_id}/audio")
def song_audio(song_id: SongIdPath, library: LibraryDep) -> FileResponse:
    song = library.require(song_id)
    return FileResponse(
        song.path,
        media_type=song.mime_type,
        headers={"Cache-Control": "no-store"},
    )


@router.delete("/{song_id}", status_code=204)
def delete_song(
    song_id: SongIdPath,
    library: LibraryDep,
    db: Annotated[Session, Depends(get_session)],
    clock: Annotated[Clock, Depends(get_clock)],
    audit_key: AuditKeyDep,
    session_ref: SessionRefDep,
) -> Response:
    """Quita la canción de la biblioteca. Los videos donde ya se puso no cambian."""
    library.delete(song_id)
    _audit(db, clock, audit_key, "musica.quitar", song_id, session_ref)
    return Response(status_code=204)
