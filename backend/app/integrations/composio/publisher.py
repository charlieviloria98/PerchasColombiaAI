"""``ComposioPublisher``: implementa ``PublisherPort`` para Facebook e Instagram vía Composio.

Reglas (ADR-021, ADR-022, ADR-023, informe de Composio):

* El motor solo invoca al publicador para trabajos APROBADOS (ADR-021): aquí no se reimplementa ni
  se elude la aprobación. Con ``modo_real=false`` este publicador se niega a actuar (T-43).
* Antes de cada envío de escritura se persiste la huella de idempotencia y la marca "envío
  dudoso"; justo después de cada respuesta se persiste el resultado (``creation_id`` de IG
  incluido). Un corte del proceso nunca provoca doble publicación.
* Instagram en dos pasos: crear contenedor -> guardar ``creation_id`` -> publicar. Nunca se repite
  la creación si hay un ``creation_id`` vigente (< 23 h) o si el envío de publicación está en duda.
* "Publicado" solo se devuelve con ``successful=true`` Y el ID verificado en la red con su
  enlace permanente (``INSTAGRAM_GET_IG_MEDIA`` / ``FACEBOOK_GET_POST``).
* Respuesta ambigua -> INCIERTO. Se resuelve con los logs de Composio + lectura en la red; como
  mucho UN reintento y solo si se confirma que lo enviado no existe. Si persiste, se avisa al
  dueño y se pide revisión manual.
* Nunca se envían datos de clientes ni secretos: ``tools.check_arguments`` lo impone.
"""

from __future__ import annotations

import hashlib
import logging
import threading
from datetime import datetime
from typing import Any

from app.integrations.base import (
    AmbiguousPublishError,
    ContainerResult,
    PermanentPublishError,
    PublishError,
    PublisherUnavailableError,
    PublishRequest,
    PublishResult,
    RateLimitedError,
    RealPublishingDisabled,
    RemoteState,
    RemoteStatus,
    TransientPublishError,
)
from app.integrations.composio import constants as c
from app.integrations.composio import tools as t
from app.integrations.composio.accounts import SelectedAccount
from app.integrations.composio.alerts import NAMES
from app.integrations.composio.client import ComposioClient, LogEntry, ToolResult
from app.integrations.composio.errors import (
    ComposioAccountError,
    ComposioAmbiguousError,
    ComposioBalanceError,
    ComposioError,
    ComposioNotConfiguredError,
    ComposioNotSentError,
    ComposioRateLimitedError,
    ComposioRejectedError,
    ComposioToolObsoleteError,
    ComposioUnavailableError,
    UnsafeArgumentsError,
)
from app.integrations.composio.ports import PublishMedia
from app.integrations.composio.runtime import ComposioRuntime, run_sync
from app.integrations.composio.state import PubRecord, PubState, fingerprint
from app.models.enums import Platform

logger = logging.getLogger(__name__)

LABEL = "COMPOSIO"
_EXT = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "video/mp4": "mp4"}
_PROBE_LEN = 40


def _parse_any_time(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    text = value.strip().replace("Z", "+00:00")
    if len(text) > 5 and text[-5] in "+-" and text[-3] != ":":
        text = f"{text[:-2]}:{text[-2:]}"  # +0000 -> +00:00 (formato de Meta)
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else None


class ComposioPublisher:
    """Publicador real de UNA red (Facebook o Instagram) detrás de ``PublisherPort``."""

    is_simulator = False

    def __init__(self, runtime: ComposioRuntime, platform: Platform) -> None:
        if platform not in (Platform.FACEBOOK, Platform.INSTAGRAM):
            raise ValueError("ComposioPublisher solo publica en Facebook e Instagram.")
        self._rt = runtime
        self._platform = platform
        self._lock = threading.RLock()

    # =========================================================== puerto: create_container
    def create_container(self, request: PublishRequest) -> ContainerResult:
        with self._lock:
            account = self._guard(request)
            fp = fingerprint(request.idempotency_key)
            if self._platform is Platform.FACEBOOK:
                return ContainerResult(
                    container_id=f"FB-{fp[:16]}", simulated=False, extra={"fase": "sin_contenedor"}
                )
            record = self._rt.state.get(request.idempotency_key) or self._rt.state.new(
                request.idempotency_key, self._platform.value
            )
            reused = self._reusable_container(record)
            if reused is not None:
                return ContainerResult(
                    container_id=reused, simulated=False, extra={"reutilizado": "si"}
                )
            media = self._media(request)
            text = t.compose_text(request.caption, request.hashtags)
            try:
                creation_id = run_sync(self._create_container_async(record, account, media, text))
            except ComposioError as exc:
                raise self._map(exc) from exc
            return ContainerResult(container_id=creation_id, simulated=False)

    def _reusable_container(self, record: PubRecord) -> str | None:
        """``creation_id`` que NO se debe volver a crear (vigente, o con publicación en duda)."""
        if record.creation_id is None:
            return None
        if record.unresolved or record.state is PubState.PUBLICADO:
            return record.creation_id
        if (
            record.creation_at is not None
            and self._rt.clock.now() - record.creation_at < c.CONTAINER_TTL
        ):
            return record.creation_id
        return None  # caducado (> 23 h) y sin envío en duda: se crea uno nuevo

    async def _create_container_async(
        self, record: PubRecord, account: SelectedAccount, media: PublishMedia, text: str
    ) -> str:
        timeout = c.VIDEO_PUBLISH_TIMEOUT if media.kind == "video" else c.WRITE_TIMEOUT
        async with self._rt.open_client(timeout) as client:
            await self._check_quota(client, account)
            file_obj = await self._upload(client, media, c.IG_CREATE, "instagram")
            if media.kind == "video":
                args = t.ig_create_reel_args(account.target_id, text, file_obj)
            else:
                args = t.ig_create_image_args(account.target_id, text, file_obj)
            record.state = PubState.ENVIANDO
            record.tool = c.IG_PUBLISH
            record.text_probe = text[:_PROBE_LEN]
            self._rt.state.save(record)
            result = await self._exec(client, account, c.IG_CREATE, args, record)
            creation_id = t.find_str(result.data, ("id", "creation_id"))
            if creation_id is None:
                raise ComposioAmbiguousError(
                    "Composio no devolvió el identificador del contenedor."
                )
            record.creation_id = creation_id
            record.creation_at = self._rt.clock.now()
            record.state = PubState.CONTENEDOR_CREADO
            self._rt.state.save(record)
            return creation_id

    async def _check_quota(self, client: ComposioClient, account: SelectedAccount) -> None:
        """Cuota de publicación de Instagram (24 h) ANTES de crear nada."""
        try:
            result = await client.execute(
                c.IG_LIMIT,
                {"ig_user_id": account.target_id},
                connected_account_id=account.connected_account_id,
            )
        except (ComposioAmbiguousError, ComposioUnavailableError, ComposioRejectedError):
            logger.warning("Composio: no se pudo leer la cuota de Instagram; se continúa")
            return
        used = t.find_value(result.data, ("quota_usage",))
        total = t.find_value(result.data, ("quota_total",))
        if (
            isinstance(used, int)
            and isinstance(total, int)
            and not isinstance(used, bool)
            and used >= total
        ):
            raise ComposioRateLimitedError(3600.0)

    # =========================================================== puerto: publish
    def publish(self, request: PublishRequest) -> PublishResult:
        with self._lock:
            account = self._guard(request)
            record = self._rt.state.get(request.idempotency_key) or self._rt.state.new(
                request.idempotency_key, self._platform.value
            )
            done = self._prologue(record, account)
            if done is not None:
                return done
            media = self._media(request)
            text = t.compose_text(request.caption, request.hashtags)
            try:
                external_id = run_sync(self._publish_async(record, account, media, text))
            except ComposioError as exc:
                raise self._map(exc) from exc
            return PublishResult(external_id=external_id, simulated=False, label=LABEL)

    def _prologue(self, record: PubRecord, account: SelectedAccount) -> PublishResult | None:
        """Resuelve cualquier duda previa ANTES de enviar nada nuevo."""
        if record.state is PubState.PUBLICADO and record.external_id:
            return PublishResult(record.external_id, simulated=False, label=LABEL)
        if record.external_id or record.unresolved:
            status = self._status_of(record, account)
            if status.state is RemoteState.PUBLICADO and status.external_id:
                return PublishResult(status.external_id, simulated=False, label=LABEL)
            if status.state is RemoteState.DESCONOCIDO:
                raise AmbiguousPublishError(
                    "No se pudo confirmar si la publicación anterior salió; no se reenvía."
                )
        if record.write_attempts >= c.MAX_WRITE_ATTEMPTS:
            self._rt.alerts.owner_attention(
                self._platform,
                f"Revise {NAMES[self._platform]}: no se pudo confirmar una publicación",
                "Se envió dos veces y la red no la muestra. Para evitar duplicados no se "
                "reintentará sola: entre a la red, compruebe si salió y, si no, vuelva a "
                "intentar desde el panel.",
            )
            raise PermanentPublishError(
                "No se pudo confirmar la publicación tras un reintento; requiere revisión manual."
            )
        return None

    async def _publish_async(
        self, record: PubRecord, account: SelectedAccount, media: PublishMedia, text: str
    ) -> str:
        timeout = c.VIDEO_PUBLISH_TIMEOUT if media.kind == "video" else c.WRITE_TIMEOUT
        async with self._rt.open_client(timeout) as client:
            if self._platform is Platform.INSTAGRAM:
                slug, args = await self._prepare_instagram(client, record, account, media, text)
            else:
                slug, args = await self._prepare_facebook(client, account, media, text)
            record.tool = slug
            record.text_probe = text[:_PROBE_LEN]
            # --- ANTES de enviar: huella + marca de envío dudoso -------------------------
            record.state = PubState.PUBLICANDO
            record.write_started_at = self._rt.clock.now()
            record.write_attempts += 1
            record.unresolved = True
            record.confirmed_not_published = False
            self._rt.state.save(record)
            try:
                result = await self._exec(client, account, slug, args, record)
            except ComposioAmbiguousError:
                record.state = PubState.INCIERTO
                self._rt.state.save(record)
                raise
            except ComposioError:
                # La herramienta NO llegó a ejecutarse o falló de forma definitiva y explícita:
                # no hay publicación en duda.
                record.unresolved = False
                record.write_attempts -= 1
                record.state = (
                    PubState.CONTENEDOR_CREADO if record.creation_id else PubState.FALLIDO
                )
                self._rt.state.save(record)
                raise
            external_id = self._extract_published_id(result)
            if external_id is None:
                record.state = PubState.INCIERTO
                self._rt.state.save(record)
                raise ComposioAmbiguousError("Composio no devolvió el identificador publicado.")
            # successful=true: el envío se resolvió; falta VERIFICAR el ID en la red.
            record.external_id = external_id
            record.unresolved = False
            record.state = PubState.VERIFICANDO
            self._rt.state.save(record)
            try:
                permalink = await self._verify(client, account, external_id)
            except ComposioAccountError:
                raise
            except ComposioError as exc:  # ya se envió: un fallo de lectura es AMBIGUO
                raise ComposioAmbiguousError("No se pudo verificar la publicación.") from exc
            if permalink is None:
                raise ComposioAmbiguousError("No se pudo verificar la publicación en la red.")
            self._mark_published(record, external_id, permalink)
            return external_id

    def _extract_published_id(self, result: ToolResult) -> str | None:
        if self._platform is Platform.FACEBOOK:
            return t.find_str(result.data, ("post_id", "id"))
        return t.find_str(result.data, ("id", "media_id"))

    async def _prepare_facebook(
        self, client: ComposioClient, account: SelectedAccount, media: PublishMedia, text: str
    ) -> tuple[str, dict[str, Any]]:
        if media.kind == "image":
            file_obj = await self._upload(client, media, c.FB_PHOTO, "facebook")
            return c.FB_PHOTO, t.fb_photo_args(account.target_id, text, file_obj)
        slug = c.FB_REEL if media.reel else c.FB_VIDEO
        file_obj = await self._upload(client, media, slug, "facebook")
        if media.reel:
            return slug, t.fb_reel_args(account.target_id, text, file_obj)
        return slug, t.fb_video_args(account.target_id, text, file_obj)

    async def _prepare_instagram(
        self,
        client: ComposioClient,
        record: PubRecord,
        account: SelectedAccount,
        media: PublishMedia,
        text: str,
    ) -> tuple[str, dict[str, Any]]:
        creation_id = self._reusable_container(record)
        if creation_id is None:
            # Contenedor ausente o caducado y sin envío en duda: se crea uno NUEVO (jamás se
            # reutiliza uno vencido).
            await self._check_quota(client, account)
            file_obj = await self._upload(client, media, c.IG_CREATE, "instagram")
            args = (
                t.ig_create_reel_args(account.target_id, text, file_obj)
                if media.kind == "video"
                else t.ig_create_image_args(account.target_id, text, file_obj)
            )
            result = await self._exec(client, account, c.IG_CREATE, args, record)
            creation_id = t.find_str(result.data, ("id", "creation_id"))
            if creation_id is None:
                raise ComposioAmbiguousError(
                    "Composio no devolvió el identificador del contenedor."
                )
            record.creation_id = creation_id
            record.creation_at = self._rt.clock.now()
            record.state = PubState.CONTENEDOR_CREADO
            self._rt.state.save(record)
        return c.IG_PUBLISH, t.ig_publish_args(
            account.target_id, creation_id, video=media.kind == "video"
        )

    # =========================================================== puerto: get_status
    def get_status(self, idempotency_key: str, external_id: str | None = None) -> RemoteStatus:
        """Consulta (solo lectura) si existe la publicación. Nunca lanza; con duda, DESCONOCIDO."""
        with self._lock:
            try:
                record = self._rt.state.get(idempotency_key)
                account = self._rt.settings.get(self._platform)
                if record is None and external_id is None:
                    return RemoteStatus(RemoteState.NO_PUBLICADO)  # nunca se envió nada
                if account is None:
                    return RemoteStatus(RemoteState.DESCONOCIDO)
                if record is None:
                    record = self._rt.state.new(idempotency_key, self._platform.value)
                    record.external_id = external_id
                return self._status_of(record, account)
            except Exception:
                logger.warning("Composio: no se pudo consultar el estado remoto")
                return RemoteStatus(RemoteState.DESCONOCIDO)

    def _status_of(self, record: PubRecord, account: SelectedAccount) -> RemoteStatus:
        if record.state is PubState.PUBLICADO and record.external_id:
            return RemoteStatus(RemoteState.PUBLICADO, record.external_id)
        if not record.external_id and not record.unresolved:
            return RemoteStatus(RemoteState.NO_PUBLICADO)  # no hubo envío de publicación
        try:
            status = run_sync(self._resolve_async(record, account))
        except ComposioError:
            status = RemoteStatus(RemoteState.DESCONOCIDO)
        self._after_resolution(record, status)
        return status

    def _after_resolution(self, record: PubRecord, status: RemoteStatus) -> None:
        if status.state is RemoteState.PUBLICADO:
            return  # ya persistido por ``_resolve_async``
        if status.state is RemoteState.NO_PUBLICADO:
            record.unresolved = False
            record.confirmed_not_published = True
            record.unknown_checks = 0
            record.state = PubState.CONTENEDOR_CREADO if record.creation_id else PubState.ENVIANDO
        else:
            record.unknown_checks += 1
            record.state = PubState.INCIERTO
            if record.unknown_checks >= c.NOTIFY_AFTER_UNKNOWN_CHECKS and not record.owner_notified:
                record.owner_notified = True
                self._rt.alerts.owner_attention(
                    self._platform,
                    f"Revise {NAMES[self._platform]}: no se pudo confirmar una publicación",
                    "La red no confirma si la publicación salió. No se reenviará sola para "
                    "evitar duplicados. Entre a la red y compruebe si ya aparece.",
                )
        self._rt.state.save(record)

    async def _resolve_async(self, record: PubRecord, account: SelectedAccount) -> RemoteStatus:
        async with self._rt.open_client(c.READ_TIMEOUT) as client:
            # 1) Con un ID conocido, basta verificarlo en la red.
            if record.external_id:
                permalink = await self._verify(client, account, record.external_id)
                if permalink is None:
                    return RemoteStatus(RemoteState.DESCONOCIDO)
                self._mark_published(record, record.external_id, permalink)
                return RemoteStatus(RemoteState.PUBLICADO, record.external_id)
            started = record.write_started_at
            if started is None or record.tool is None:
                return RemoteStatus(RemoteState.DESCONOCIDO)
            now = self._rt.clock.now()
            # 2) Logs de Composio dentro de la ventana del envío.
            logs = await client.search_logs(
                tool_slug=record.tool,
                connected_account_id=account.connected_account_id,
                since=started - c.LOG_WINDOW_SKEW,
                until=now + c.LOG_WINDOW_SKEW,
            )
            record.log_ids = [*record.log_ids, *(entry.id for entry in logs)][-5:]
            successes = [e for e in logs if e.succeeded]
            failures = [e for e in logs if e.failed]
            found_id: str | None = None
            if successes:
                found_id = await self._id_from_log(client, successes[-1])
            if found_id is None:
                found_id = await self._find_in_network(client, account, record)
            if found_id is not None:
                permalink = await self._verify(client, account, found_id)
                if permalink is None:
                    return RemoteStatus(RemoteState.DESCONOCIDO)
                self._mark_published(record, found_id, permalink)
                return RemoteStatus(RemoteState.PUBLICADO, found_id)
            if successes:
                return RemoteStatus(
                    RemoteState.DESCONOCIDO
                )  # Composio dice que salió: no reintentar
            if failures:
                return RemoteStatus(
                    RemoteState.NO_PUBLICADO
                )  # ejecutó y falló, y no está en la red
            # Sin logs: una búsqueda vacía NO prueba nada hasta pasar el margen de los logs.
            if now - started < c.LOG_LAG_GRACE:
                return RemoteStatus(RemoteState.DESCONOCIDO)
            if await self._network_listing_ok(client, account):
                return RemoteStatus(RemoteState.NO_PUBLICADO)
            return RemoteStatus(RemoteState.DESCONOCIDO)

    async def _id_from_log(self, client: ComposioClient, entry: LogEntry) -> str | None:
        try:
            detail = await client.log_detail(entry.id)
        except ComposioError:
            return None
        response = t.find_value(detail, ("response", "response_data", "output", "result"))
        keys = ("post_id", "id") if self._platform is Platform.FACEBOOK else ("id", "media_id")
        return t.find_str(response, keys) if response is not None else None

    async def _list_recent(
        self, client: ComposioClient, account: SelectedAccount
    ) -> list[dict[str, Any]]:
        if self._platform is Platform.FACEBOOK:
            result = await client.execute(
                c.FB_PAGE_POSTS,
                {"page_id": account.target_id, "limit": 5, "fields": "id,message,created_time"},
                connected_account_id=account.connected_account_id,
            )
        else:
            result = await client.execute(
                c.IG_USER_MEDIA,  # NO CONFIRMADO: herramienta y campos
                {"ig_user_id": account.target_id, "limit": 5, "fields": "id,caption,timestamp"},
                connected_account_id=account.connected_account_id,
            )
        return t.dict_items(result.data)

    async def _network_listing_ok(self, client: ComposioClient, account: SelectedAccount) -> bool:
        try:
            await self._list_recent(client, account)
        except ComposioError:
            return False
        return True

    async def _find_in_network(
        self, client: ComposioClient, account: SelectedAccount, record: PubRecord
    ) -> str | None:
        """Busca en las últimas publicaciones de la red una con el texto y la hora del envío."""
        if not record.text_probe or record.write_started_at is None:
            return None
        try:
            items = await self._list_recent(client, account)
        except ComposioError:
            return None
        floor = record.write_started_at - c.LOG_WINDOW_SKEW
        for item in items:
            body = str(item.get("message") or item.get("caption") or "")
            moment = _parse_any_time(item.get("created_time") or item.get("timestamp"))
            ident = item.get("id")
            if (
                isinstance(ident, str)
                and body.startswith(record.text_probe)
                and moment is not None
                and moment >= floor
            ):
                return ident
        return None

    # =========================================================== verificación y utilidades
    async def _verify(
        self, client: ComposioClient, account: SelectedAccount, external_id: str
    ) -> str | None:
        """Enlace permanente del ID en la red, o ``None`` si todavía no se ve."""
        if self._platform is Platform.FACEBOOK:
            slug = c.FB_GET_POST
            args: dict[str, Any] = {"post_id": external_id, "fields": "id,permalink_url"}
        else:
            slug = c.IG_GET_MEDIA
            args = {"ig_media_id": external_id, "fields": "id,permalink"}
        for attempt in range(3):  # el ID puede tardar unos segundos en verse
            try:
                result = await client.execute(
                    slug, args, connected_account_id=account.connected_account_id
                )
            except ComposioRejectedError:
                await self._rt.sleep(2.0 * (attempt + 1))
                continue
            permalink = t.find_str(result.data, ("permalink_url", "permalink"))
            if permalink:
                return permalink
            await self._rt.sleep(2.0 * (attempt + 1))
        return None

    def _mark_published(self, record: PubRecord, external_id: str, permalink: str) -> None:
        record.external_id = external_id
        record.permalink = permalink
        record.state = PubState.PUBLICADO
        record.unresolved = False
        record.unknown_checks = 0
        self._rt.state.save(record)

    async def _upload(
        self, client: ComposioClient, media: PublishMedia, tool_slug: str, toolkit: str
    ) -> dict[str, str]:
        try:
            content = media.path.read_bytes()
        except OSError as exc:
            raise ComposioRejectedError("No se pudo leer el archivo adaptado.") from exc
        digest = hashlib.sha256(content).hexdigest()[:12]
        ext = _EXT.get(media.mime_type, "bin")
        return await client.upload_file(
            toolkit_slug=toolkit,
            tool_slug=tool_slug,
            filename=f"perchas-{digest}.{ext}",  # nombre neutro: nunca el nombre original
            mimetype=media.mime_type,
            content=content,
        )

    async def _exec(
        self,
        client: ComposioClient,
        account: SelectedAccount,
        slug: str,
        args: dict[str, Any],
        record: PubRecord,
    ) -> ToolResult:
        """Ejecuta y AUDITA la acción (solo herramienta, huella y resultado; nunca argumentos)."""
        payload: dict[str, Any] = {
            "herramienta": slug,
            "plataforma": self._platform.value,
            "huella": record.fingerprint[:12],
        }
        try:
            result = await client.execute(
                slug, args, connected_account_id=account.connected_account_id
            )
        except ComposioError as exc:
            payload.update(ok=False, error=type(exc).__name__)
            self._audit_execute(payload)
            raise
        payload.update(ok=True, log_id=result.log_id)
        if result.log_id:
            record.log_ids = [*record.log_ids, result.log_id][-5:]
        self._audit_execute(payload)
        return result

    def _audit_execute(self, payload: dict[str, Any]) -> None:
        try:
            self._rt.audit(
                actor="sistema",
                action="composio.execute",
                entity_type="composio",
                entity_id=self._platform.value,
                payload=payload,
            )
        except Exception:
            logger.exception("Composio: no se pudo auditar la ejecución")

    def _media(self, request: PublishRequest) -> PublishMedia:
        port = self._rt.media
        if port is None:
            raise PublisherUnavailableError(
                "No hay un origen de archivos adaptados conectado para publicar."
            )
        try:
            return port.resolve(request)
        except PublishError:
            raise
        except Exception as exc:
            raise PermanentPublishError("No hay un archivo adaptado listo para esta red.") from exc

    def _guard(self, request: PublishRequest) -> SelectedAccount:
        if not self._rt.real_mode(request.platform):
            raise RealPublishingDisabled(
                "El modo real está apagado: Composio no se invoca (modo simulador)."
            )
        if request.platform is not self._platform:
            raise PermanentPublishError("La publicación no corresponde a esta red.")
        if not self._rt.configured:
            raise PublisherUnavailableError("Falta la clave de Composio en la configuración.")
        account = self._rt.settings.get(self._platform)
        if account is None:
            raise PublisherUnavailableError(
                f"No hay una cuenta de Composio elegida para {NAMES[self._platform]}."
            )
        if not account.usable:
            raise PermanentPublishError(
                f"Vuelva a conectar {NAMES[self._platform]} en Composio y reanude la publicación."
            )
        return account

    # =========================================================== mapeo de errores
    def _map(self, exc: ComposioError) -> PublishError:
        name = NAMES[self._platform]
        if isinstance(exc, ComposioNotConfiguredError):
            return PublisherUnavailableError("Falta la clave de Composio en la configuración.")
        if isinstance(exc, ComposioNotSentError):
            return TransientPublishError("No se pudo conectar con Composio; no se publicó.")
        if isinstance(exc, ComposioAccountError):
            self._rt.alerts.account_disconnected(self._platform)
            return PermanentPublishError(f"Vuelva a conectar {name} en Composio.")
        if isinstance(exc, ComposioBalanceError):
            self._rt.alerts.balance_exhausted(self._platform)
            return PermanentPublishError("Se agotó el saldo o el plan de Composio.")
        if isinstance(exc, ComposioToolObsoleteError):
            self._rt.alerts.tool_obsolete(self._platform, "publicación")
            return PermanentPublishError("Una herramienta de Composio quedó obsoleta.")
        if isinstance(exc, ComposioRateLimitedError):
            return RateLimitedError(str(exc), retry_after_seconds=exc.retry_after_seconds)
        if isinstance(exc, ComposioAmbiguousError):
            return AmbiguousPublishError("No se sabe si la publicación llegó a hacerse.")
        if isinstance(exc, ComposioUnavailableError):
            # Fallo de LECTURA o de la subida previa: nada se publicó por esta vía.
            return TransientPublishError("Composio no respondió; no se publicó.")
        if isinstance(exc, UnsafeArgumentsError):
            return PermanentPublishError("Se bloqueó el envío de datos no permitidos a Composio.")
        logger.warning("Composio: publicación rechazada (%s)", exc.detail or "-")
        return PermanentPublishError("La red rechazó la publicación.")


def build_composio_publishers(runtime: ComposioRuntime) -> dict[Platform, ComposioPublisher]:
    """Un publicador por red, para ``PublisherRegistry(real_publishers=...)``."""
    return {
        Platform.FACEBOOK: ComposioPublisher(runtime, Platform.FACEBOOK),
        Platform.INSTAGRAM: ComposioPublisher(runtime, Platform.INSTAGRAM),
    }
