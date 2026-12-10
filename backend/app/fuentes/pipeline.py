"""Máquina de estados de cada publicación de origen (ADR-025 §7.3).

``DETECTADA -> DESCARGADA -> EN_DRIVE -> TEXTO_LISTO -> EN_COLA`` (o ``DESCARTADA``/``ERROR``).

* Cada paso persiste su avance: un fallo posterior no repite la descarga (las URL de CDN
  caducan y NUNCA se guardan). Solo la fase de descarga necesita que la publicación vuelva a
  aparecer en la respuesta del proveedor.
* La pieza entra con ``media_id=None``: así el planificador nunca la repite (no es un
  ``MediaFile``). La copia adaptada se localiza por la huella en ``posts.extra.redes``.
* La pieza queda ``PENDIENTE_APROBACION`` (ADR-021): nada se publica sin la aprobación del dueño.
* ``posts.extra`` no lleva el usuario, el enlace ni el texto de origen.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Final, Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.automation.config import EffectiveLimits
from app.automation.db import read_session, write_session
from app.automation.queue import JobQueue
from app.automation.slots import ScheduleConfig
from app.core.audit import AuditService
from app.core.clock import Clock
from app.core.real_mode import RealModeFn
from app.fuentes import constants as k
from app.fuentes.copywriter import CATEGORY_LABELS, CopyWriter
from app.fuentes.downloader import DownloadError, MediaDownloader
from app.fuentes.drive_store import SourceDriveStore
from app.fuentes.handles import display_account, folder_account
from app.fuentes.parsers import SourcePost
from app.fuentes.repository import FuentesConfig, FuentesRepository, load_config
from app.fuentes.scheduling import find_free_time
from app.integrations.google.errors import (
    GoogleNotConnectedError,
    GoogleReauthRequiredError,
    GoogleScopeMissingError,
)
from app.media.errors import MediaRejectedError
from app.media.inspector import MediaInfo
from app.models.content import ContentCategory
from app.models.enums import MediaType, Platform
from app.models.fuentes import FuenteAutorizada, FuentePublicacion
from app.planning.adaptation import adapt_for_platforms
from app.planning.config import PLATFORM_ORDER, load_planner_config
from app.planning.ports import MediaAdapterPort
from app.repositories.planning_repository import PlanningRepository
from app.wiring.media_store import AdaptedMediaStore

logger = logging.getLogger(__name__)

#: Errores de conexión de Google: la pieza espera a la reconexión sin gastar intentos.
_GOOGLE_UNUSABLE: Final = (
    GoogleReauthRequiredError,
    GoogleNotConnectedError,
    GoogleScopeMissingError,
)

#: Del más restrictivo al menos (como el planificador): el texto común sale del primero aprobado.
_RESTRICTIVE_FIRST: Final[tuple[Platform, ...]] = (
    Platform.WHATSAPP,
    Platform.FACEBOOK,
    Platform.TIKTOK,
    Platform.INSTAGRAM,
)
_RESUMABLE: Final[tuple[str, ...]] = (k.PUB_DOWNLOADED, k.PUB_IN_DRIVE, k.PUB_TEXT_READY)


class MediaValidator(Protocol):
    """Lo que el pipeline necesita del inspector (``MediaInspector`` lo cumple)."""

    def inspect(self, path: Path) -> MediaInfo: ...


class LocalFileSource:
    """``MediaSourcePort`` para un archivo local ya descargado (el «id» es la ruta)."""

    def fetch(self, drive_file_id: str) -> Path | None:
        path = Path(drive_file_id)
        return path if path.is_file() else None


@dataclass(frozen=True)
class _Ctx:
    """Datos de la publicación y su fuente (copiados: no dependen de una sesión abierta)."""

    pub_id: int
    fuente_id: int
    red: str
    identificador: str
    etiqueta: str | None
    permiso: str
    categoria: str
    destinos: tuple[str, ...]
    id_origen: str
    publicada: datetime | None
    created_at: datetime
    estado: str
    desde: str | None
    intentos: int
    texto: str
    post_id: int | None
    meta: dict[str, Any]


class PiecePipeline:
    def __init__(
        self,
        *,
        factory: sessionmaker[Session],
        clock: Clock,
        downloader: MediaDownloader,
        validator: MediaValidator,
        adapter: Callable[[], MediaAdapterPort],
        media_store: AdaptedMediaStore,
        drive_store: SourceDriveStore,
        copywriter: CopyWriter,
        queue: Callable[[], JobQueue],
        schedule: Callable[[], ScheduleConfig],
        limits: Callable[[], EffectiveLimits],
        real_mode: RealModeFn,
        audit_key_provider: Callable[[], bytes | None] = lambda: None,
    ) -> None:
        self._factory = factory
        self._clock = clock
        self._downloader = downloader
        self._validator = validator
        self._adapter = adapter
        self._store = media_store
        self._drive = drive_store
        self._writer = copywriter
        self._queue = queue
        self._schedule = schedule
        self._limits = limits
        self._real_mode = real_mode
        self._audit_key = audit_key_provider

    # ================================================================== entrada
    def process(self, pub_id: int, source: SourcePost | None, taken: list[datetime]) -> str:
        """Avanza la pieza todo lo posible. Nunca lanza: un error la deja en ``ERROR``."""
        try:
            return self._run(pub_id, source, taken)
        except Exception:
            logger.exception("Fuentes: error inesperado procesando una pieza")
            self._mark(pub_id, k.PUB_ERROR, "inesperado", "Error inesperado.", desde=None)
            return k.PUB_ERROR

    def _run(self, pub_id: int, source: SourcePost | None, taken: list[datetime]) -> str:
        ctx = self._load(pub_id)
        if ctx is None:
            return k.PUB_DISCARDED
        state = ctx.desde if ctx.estado == k.PUB_ERROR and ctx.desde else ctx.estado
        if state in _RESUMABLE and self._clock.now() - ctx.created_at > timedelta(
            days=k.DETECTED_EXPIRY_DAYS
        ):
            return self._discard(pub_id, "caducada", "La copia caducó antes de programarse.")
        needs_download = ctx.estado == k.PUB_DETECTED or (
            ctx.estado == k.PUB_ERROR and ctx.desde in (None, k.PUB_DETECTED)
        )
        if needs_download:
            if source is None or ctx.intentos >= k.MAX_PIECE_ATTEMPTS:
                return ctx.estado
            state = self._download(ctx, source)
        if state == k.PUB_DOWNLOADED:
            state = self._to_drive(self._must_load(pub_id))
        if state == k.PUB_IN_DRIVE:
            state = self._write_text(self._must_load(pub_id))
        if state == k.PUB_TEXT_READY:
            state = self._enqueue(self._must_load(pub_id), taken)
        return state

    # ================================================================== persistencia
    def _load(self, pub_id: int) -> _Ctx | None:
        with read_session(self._factory) as session:
            pub = session.get(FuentePublicacion, pub_id)
            if pub is None:
                return None
            src = session.get(FuenteAutorizada, pub.fuente_id)
            if src is None:
                return None
            meta = dict(pub.meta or {})
            return _Ctx(
                pub_id=pub.id,
                fuente_id=src.id,
                red=src.red,
                identificador=src.identificador,
                etiqueta=src.etiqueta,
                permiso=src.permiso_otorgado_por,
                categoria=src.categoria,
                destinos=tuple(src.redes_destino),
                id_origen=pub.id_origen,
                publicada=pub.publicada_en_origen,
                created_at=pub.created_at,
                estado=pub.estado,
                desde=meta.get("desde"),
                intentos=pub.intentos,
                texto=pub.texto_origen or "",
                post_id=pub.post_id,
                meta=meta,
            )

    def _must_load(self, pub_id: int) -> _Ctx:
        ctx = self._load(pub_id)
        if ctx is None:  # pragma: no cover - la fila no se borra
            raise RuntimeError("La publicación de origen ya no existe.")
        return ctx

    def _update(self, pub_id: int, **fields: Any) -> None:
        with write_session(self._factory) as session:
            pub = session.get(FuentePublicacion, pub_id)
            if pub is None:
                return
            meta_patch = fields.pop("meta_patch", None)
            for name, value in fields.items():
                setattr(pub, name, value)
            if meta_patch:
                pub.meta = {**(pub.meta or {}), **meta_patch}

    def _advance(self, pub_id: int, estado: str, **meta: Any) -> str:
        self._update(pub_id, estado=estado, motivo=None, codigo_motivo=None, meta_patch=meta)
        return estado

    def _discard(self, pub_id: int, codigo: str, motivo: str) -> str:
        self._update(
            pub_id,
            estado=k.PUB_DISCARDED,
            codigo_motivo=codigo,
            motivo=motivo[:300],
            texto_origen=None,
        )
        return k.PUB_DISCARDED

    def _mark(
        self, pub_id: int, estado: str, codigo: str, motivo: str, *, desde: str | None
    ) -> None:
        with write_session(self._factory) as session:
            pub = session.get(FuentePublicacion, pub_id)
            if pub is None:
                return
            pub.estado = estado
            pub.codigo_motivo = codigo
            pub.motivo = motivo[:300]
            pub.intentos += 1
            pub.meta = {**(pub.meta or {}), "desde": desde}

    def _fail(self, ctx: _Ctx, desde: str, codigo: str, motivo: str) -> str:
        self._mark(ctx.pub_id, k.PUB_ERROR, codigo, motivo, desde=desde)
        return k.PUB_ERROR

    # ================================================================== a, b, c: descarga
    def _platforms_for(self, session: Session, ctx: _Ctx) -> list[Platform]:
        enabled = set(load_planner_config(session).enabled_platforms())
        wanted = {Platform(n) for n in ctx.destinos if n in Platform.__members__}
        return [p for p in PLATFORM_ORDER if p in wanted and p in enabled]

    def _download(self, ctx: _Ctx, source: SourcePost) -> str:
        first = source.media[0]
        try:
            file = self._downloader.download(first.url, ctx.red, first.kind)
        except DownloadError as exc:
            if exc.retryable:
                return self._fail(ctx, k.PUB_DETECTED, exc.codigo, exc.motivo)
            return self._discard(ctx.pub_id, exc.codigo, exc.motivo)
        try:
            return self._validate_and_adapt(ctx, file.path, file.sha256, file.is_image)
        finally:
            try:
                file.path.unlink(missing_ok=True)  # h. Limpieza del original temporal
            except OSError:
                logger.warning("Fuentes: no se pudo borrar un temporal")

    def _validate_and_adapt(self, ctx: _Ctx, path: Path, sha256: str, is_image: bool) -> str:
        try:
            self._validator.inspect(path)
        except MediaRejectedError:
            return self._discard(ctx.pub_id, "archivo_no_valido", "El archivo no es válido.")
        with self._factory() as session:
            if FuentesRepository(session).sha_exists(sha256, excluding=ctx.pub_id):
                duplicate = True
            else:
                duplicate = False
            platforms = self._platforms_for(session, ctx)
        if duplicate:
            return self._discard(ctx.pub_id, "repetida", "Ya existe una pieza con este archivo.")
        self._update(ctx.pub_id, sha256_original=sha256)
        if not platforms:
            return self._discard(ctx.pub_id, "sin_redes", "Ninguna red de destino está activa.")
        outcomes = adapt_for_platforms(
            source=LocalFileSource(),
            adapter=self._adapter(),
            drive_file_id=str(path),
            media_type=MediaType.IMAGEN if is_image else MediaType.VIDEO,
            platforms=platforms,
        )
        ok = [p for p in platforms if outcomes[p].ok]
        if not ok:
            first = outcomes[platforms[0]]
            return self._discard(
                ctx.pub_id,
                first.reason_code or "no_adaptable",
                first.reason or "No se pudo adaptar.",
            )
        redes = {
            p.value: {
                "ok": outcomes[p].ok,
                "perfil": outcomes[p].profile_key,
                "adaptacion": outcomes[p].meta if outcomes[p].ok else None,
                "motivo": outcomes[p].reason,
                "codigo": outcomes[p].reason_code,
            }
            for p in platforms
        }
        huellas = {p.value: (outcomes[p].meta or {}).get("sha256") for p in ok if outcomes[p].meta}
        return self._advance(ctx.pub_id, k.PUB_DOWNLOADED, huellas=huellas, redes=redes, desde=None)

    # ================================================================== d: Drive
    def _to_drive(self, ctx: _Ctx) -> str:
        huellas: dict[str, str] = ctx.meta.get("huellas") or {}
        principal = next((p for p in PLATFORM_ORDER if p.value in huellas), None)
        stored = self._store.find(huellas[principal.value]) if principal else None
        if stored is None:
            return self._discard(ctx.pub_id, "caducada", "La copia adaptada caducó.")
        try:
            result = self._drive.store(
                red=ctx.red,
                identificador=ctx.identificador,
                id_origen=ctx.id_origen,
                published_at=ctx.publicada or ctx.created_at,
                path=stored.path,
            )
        except _GOOGLE_UNUSABLE as exc:
            # Sin Google utilizable no es un fallo de la pieza: queda como está (sin gastar un
            # intento) y se reanuda en la próxima lectura, cuando el dueño vuelva a conectar.
            logger.warning("Fuentes: Google no está conectado; la pieza espera (%s)", exc.code)
            return ctx.estado
        except Exception:
            logger.warning("Fuentes: no se pudo guardar la pieza en Drive")
            return self._fail(ctx, k.PUB_DOWNLOADED, "drive", "No se pudo guardar en Drive.")
        return self._advance(
            ctx.pub_id,
            k.PUB_IN_DRIVE,
            drive_file_id=result.file_id,
            drive_folder=result.folder_id,
            desde=None,
        )

    # ================================================================== e: texto
    def _write_text(self, ctx: _Ctx) -> str:
        redes: dict[str, Any] = ctx.meta.get("redes") or {}
        huellas: dict[str, str] = ctx.meta.get("huellas") or {}
        platforms = [p for p in PLATFORM_ORDER if p.value in huellas and redes[p.value]["ok"]]
        prohibited = [
            folder_account(ctx.red, ctx.identificador),
            display_account(ctx.red, ctx.identificador),
            ctx.permiso,
            *([ctx.etiqueta] if ctx.etiqueta else []),
        ]
        try:
            with self._factory() as session:
                result = self._writer.write(
                    session,
                    category=ctx.categoria,
                    platforms=platforms,
                    source_text=ctx.texto,
                    prohibited=prohibited,
                )
        except Exception:
            logger.warning("Fuentes: la IA no pudo escribir el texto de una pieza")
            return self._fail(ctx, k.PUB_IN_DRIVE, "ia", "No se pudo generar el texto.")
        if not result.variants:
            reasons = "; ".join(result.reasons.values()) or "sin texto aprobado"
            return self._discard(ctx.pub_id, "texto_rechazado", reasons)
        variantes = {
            p.value: {"texto": v.text, "cta": v.cta, "hashtags": list(v.hashtags)}
            for p, v in result.variants.items()
        }
        omitidas = {p.value: why for p, why in result.reasons.items()}
        return self._advance(
            ctx.pub_id, k.PUB_TEXT_READY, variantes=variantes, texto_omitido=omitidas, desde=None
        )

    # ================================================================== f, g: hueco y cola
    def _enqueue(self, ctx: _Ctx, taken: list[datetime]) -> str:
        variantes: dict[str, Any] = ctx.meta.get("variantes") or {}
        redes: dict[str, Any] = ctx.meta.get("redes") or {}
        platforms = [p for p in PLATFORM_ORDER if p.value in variantes]
        if ctx.post_id is None:
            created = self._create_post(ctx, platforms, variantes, redes, taken)
            if isinstance(created, str):
                return created
        return self._enqueue_jobs(ctx)

    def _create_post(
        self,
        ctx: _Ctx,
        platforms: Sequence[Platform],
        variantes: dict[str, Any],
        redes: dict[str, Any],
        taken: list[datetime],
    ) -> int | str:
        now = self._clock.now()
        with read_session(self._factory) as session:
            cfg: FuentesConfig = load_config(session)
            slot = find_free_time(
                session, self._schedule(), self._limits(), platforms, now, cfg, taken=taken
            )
        if slot is None:
            return self._fail(ctx, k.PUB_TEXT_READY, "sin_hueco", "No hay un hueco libre.")
        lead = next(p for p in _RESTRICTIVE_FIRST if p in platforms)
        lead_variant = variantes[lead.value]
        caption = f"{lead_variant['texto']}\n\n{lead_variant['cta']}".strip()
        simulated = not all(self._real_mode(p) for p in platforms)
        label = CATEGORY_LABELS.get(ctx.categoria, ctx.categoria)
        extra: dict[str, Any] = {
            "origen": k.EXTRA_ORIGIN,
            "fuente_id": ctx.fuente_id,
            "titulo": f"Fuente autorizada · {label}",
            "simulado": simulated,
            "programada_para": slot.isoformat(),
            "redes": {
                p.value: {
                    "estado": "programada",
                    "perfil": redes[p.value].get("perfil"),
                    "adaptacion": redes[p.value].get("adaptacion"),
                }
                for p in platforms
            },
            "variantes": {p.value: variantes[p.value] for p in platforms},
        }
        with write_session(self._factory) as session:
            repo = PlanningRepository(session)
            category_id = session.scalar(
                select(ContentCategory.id).where(
                    ContentCategory.slug.in_([ctx.categoria, ctx.categoria.replace("_", "-")])
                )
            )
            post = repo.add_post(
                media_id=None,
                campaign_id=None,
                promotion_id=None,
                category_id=category_id,
                caption=caption,
                hashtags=lead_variant["hashtags"],
                extra=extra,
            )
            for platform in platforms:
                repo.add_target(
                    post_id=post.id,
                    platform=platform,
                    scheduled_for=slot,
                    simulated=not self._real_mode(platform),
                )
            pub = session.get(FuentePublicacion, ctx.pub_id)
            if pub is not None:
                pub.post_id = post.id
            AuditService(session, self._clock, self._audit_key()).record(
                actor=k.ACTOR,
                action="fuentes.piece_created",
                entity_type="post",
                entity_id=str(post.id),
                payload={
                    "fuente_id": ctx.fuente_id,
                    "publicacion_id": ctx.pub_id,
                    "redes": [p.value for p in platforms],
                    "programada_para": slot.isoformat(),
                },
            )
            post_id = post.id
        taken.append(slot)
        return post_id

    def _enqueue_jobs(self, ctx: _Ctx) -> str:
        with self._factory() as session:
            pub = session.get(FuentePublicacion, ctx.pub_id)
            post_id = pub.post_id if pub is not None else None
            targets = (
                [
                    (t.id, t.platform, t.scheduled_for)
                    for t in PlanningRepository(session).targets_of(post_id)
                ]
                if post_id is not None
                else []
            )
        if post_id is None or not targets:
            return self._fail(ctx, k.PUB_TEXT_READY, "sin_destinos", "La pieza no tiene destinos.")
        queue = self._queue()
        try:
            for target_id, platform, scheduled in targets:
                if scheduled is None:
                    continue
                key = hashlib.sha256(
                    f"fuente|{ctx.red}|{ctx.id_origen}|{platform.value}".encode()
                ).hexdigest()
                queue.enqueue(
                    idempotency_key=key,
                    run_at=scheduled,
                    post_target_id=target_id,
                    payload={"fuente": {"id": ctx.fuente_id}},
                    actor=k.ACTOR,
                    force_approval=True,
                )
        except Exception:
            logger.exception("Fuentes: no se pudo encolar una pieza")
            return self._fail(ctx, k.PUB_TEXT_READY, "cola", "No se pudo encolar la pieza.")
        self._update(
            ctx.pub_id,
            estado=k.PUB_QUEUED,
            motivo=None,
            codigo_motivo=None,
            texto_origen=None,
            meta_patch={"desde": None},
        )
        return k.PUB_QUEUED
