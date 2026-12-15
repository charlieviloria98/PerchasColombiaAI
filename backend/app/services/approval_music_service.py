"""Música de fondo de una publicación pendiente (``PUT /api/approvals/{id}/musica``).

Reglas:

* Solo videos con su copia adaptada lista, y solo mientras el dueño puede editar el trabajo
  (``OWNER_EDITABLE``), igual que el texto.
* La música vive por RED: ``posts.extra.redes[red].musica`` guarda la canción, el volumen, si se
  conserva el sonido original y la huella de la copia SIN música (``base_sha256``). La huella de
  la copia con música pasa a ``posts.extra.redes[red].adaptacion.sha256``: la huella de lo que se
  aprueba cambia (componente «el archivo»).
* Poner, cambiar o quitar la música NUNCA aprueba: si el trabajo ya estaba aprobado vuelve a
  ``PENDIENTE_APROBACION`` y el paquete asistido de Drive se retira.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from typing import Any, Final

from sqlalchemy import String, cast, select
from sqlalchemy.orm import Session

from app.approvals.runtime import ApprovalRuntime
from app.automation.approvals import ApprovalManager
from app.automation.state_machine import OWNER_EDITABLE
from app.core.errors import ConflictError, NotFoundError, ValidationAppError
from app.models.enums import JobType
from app.models.publishing import Job, Post, PostTarget
from app.music.mixing import BackgroundMusicPort

logger = logging.getLogger(__name__)

UNAVAILABLE_MESSAGE: Final[str] = (
    "La música de fondo no está disponible en esta instalación (falta el procesador de video)."
)

#: Mezclas simultáneas en todo el programa (CPU y disco, entre todos los clientes).
_MIX_SLOTS = threading.BoundedSemaphore(2)


@dataclass(frozen=True)
class MusicChoice:
    cancion_id: str | None
    volumen: int
    conservar_audio: bool


def music_of(extra: object, red: str) -> dict[str, Any] | None:
    """La música aplicada a esa red (``posts.extra.redes[red].musica``) o ``None``."""
    redes = extra.get("redes") if isinstance(extra, dict) else None
    meta = redes.get(red) if isinstance(redes, dict) else None
    music = meta.get("musica") if isinstance(meta, dict) else None
    return music if isinstance(music, dict) else None


class ApprovalMusicService:
    def __init__(
        self,
        session: Session,
        *,
        manager: ApprovalManager,
        runtime: ApprovalRuntime,
        session_ref: str | None = None,
    ) -> None:
        self._session = session
        self._manager = manager
        self._runtime = runtime
        self._session_ref = session_ref

    @property
    def _music(self) -> BackgroundMusicPort:
        music = self._runtime.music
        if music is None:
            raise ConflictError(UNAVAILABLE_MESSAGE, code="musica_no_disponible")
        return music

    def apply(self, job_id: str, choice: MusicChoice) -> str:
        """Pone, cambia o quita la música de esa red. Devuelve el mensaje para el dueño."""
        music = self._music
        # Un cambio a la vez por cliente y pocos en total. Sin esperas: una petición en cola
        # ocuparía un hilo que comparten todos los clientes.
        if not music.turn.acquire(blocking=False):
            raise _busy()
        try:
            if not _MIX_SLOTS.acquire(blocking=False):
                raise _busy()
            try:
                return self._apply(music, job_id, choice)
            finally:
                _MIX_SLOTS.release()
        finally:
            music.turn.release()

    def _apply(self, music: BackgroundMusicPort, job_id: str, choice: MusicChoice) -> str:
        job, target, post = self._load(job_id)
        if job.status not in OWNER_EDITABLE:
            ApprovalManager.ensure_editable(job)  # lanza el 409 adecuado
        red = target.platform.value
        red_meta = _red_meta(post.extra, red)
        adapt = red_meta.get("adaptacion")
        current_sha = adapt.get("sha256") if isinstance(adapt, dict) else None
        applied = music_of(post.extra, red)
        base_sha = applied.get("base_sha256") if applied is not None else current_sha
        if not isinstance(base_sha, str) or not isinstance(current_sha, str):
            raise ConflictError(
                "Esta publicación todavía no tiene el video preparado para la red.",
                code="sin_copia_adaptada",
            )

        if choice.cancion_id is None:
            if applied is None:
                return "Esta publicación no tenía música de fondo."
            if not music.is_video(base_sha):
                raise ConflictError(
                    "La copia sin música ya no está disponible en este equipo. Puede elegir otra "
                    "canción, o rechazar la publicación y volver a prepararla.",
                    code="copia_no_disponible",
                )
            new_sha, new_music = base_sha, None
            song_name = None
        else:
            if not music.is_video(base_sha):
                if applied is None and not music.is_video(current_sha):
                    raise ValidationAppError(
                        "La música de fondo solo se puede poner en videos.", code="no_es_video"
                    )
                raise ConflictError(
                    "La copia del video ya no está disponible en este equipo; rechace la "
                    "publicación y vuelva a prepararla.",
                    code="copia_no_disponible",
                )
            song = music.library.require(choice.cancion_id)
            perfil = red_meta.get("perfil")
            mixed = music.mix(
                base_sha,
                song,
                profile_key=perfil if isinstance(perfil, str) else None,
                volume=choice.volumen,
                keep_original=choice.conservar_audio,
            )
            new_sha = mixed.sha256
            song_name = song.nombre
            new_music = {
                "cancion_id": song.id,
                "nombre": song.nombre,
                "volumen": choice.volumen,
                "conservar_audio": choice.conservar_audio,
                "base_sha256": base_sha,
                "bytes": mixed.bytes,
            }

        try:
            was_approved = self._manager.set_music(
                job_id,
                expected_sha=current_sha,
                new_sha=new_sha,
                music=new_music,
                session_ref=self._session_ref,
                audit_payload={
                    "cancion": choice.cancion_id,
                    "volumen": choice.volumen if choice.cancion_id else None,
                    "conservar_audio": choice.conservar_audio if choice.cancion_id else None,
                },
            )
        except Exception:
            self._discard_unused(music, new_sha, keep=base_sha)
            raise
        self._session.expire_all()
        self._discard_unused(music, current_sha, keep=base_sha)
        try:
            self._runtime.packages.retire(job_id)
        except Exception:
            logger.warning("No se pudo retirar el paquete asistido de Drive")
        if song_name is None:
            done = "Quitamos la música de fondo."
        else:
            done = f"Pusimos «{song_name}» de fondo."
        if was_approved:
            return f"{done} Como la publicación ya estaba aprobada, debe aprobarla de nuevo."
        return f"{done} Revise el video y recuerde aprobar la publicación para que salga."

    # ------------------------------------------------------------------ internos
    def _load(self, job_id: str) -> tuple[Job, PostTarget, Post]:
        found = self._session.execute(
            select(Job, PostTarget, Post)
            .join(PostTarget, PostTarget.id == Job.post_target_id)
            .join(Post, Post.id == PostTarget.post_id)
            .where(Job.id == job_id, Job.job_type == JobType.PUBLICAR)
            .execution_options(populate_existing=True)
        ).first()
        if found is None:
            raise NotFoundError("No se encontró esa publicación.")
        job, target, post = found
        return job, target, post

    def _discard_unused(self, music: BackgroundMusicPort, sha256: str, *, keep: str) -> None:
        """Borra una copia con música que ya no usa ninguna publicación (no llena el disco)."""
        if sha256 == keep:
            return
        self._session.rollback()  # lee lo último que se guardó
        used = self._session.scalar(
            select(Post.id).where(cast(Post.extra, String).contains(sha256)).limit(1)
        )
        if used is None:
            music.discard(sha256)


def _busy() -> ConflictError:
    return ConflictError(
        "Ya se está poniendo música en otro video. Espere un momento e inténtelo de nuevo.",
        code="musica_ocupada",
    )


def _red_meta(extra: object, red: str) -> dict[str, Any]:
    redes = extra.get("redes") if isinstance(extra, dict) else None
    meta = redes.get(red) if isinstance(redes, dict) else None
    return meta if isinstance(meta, dict) else {}
