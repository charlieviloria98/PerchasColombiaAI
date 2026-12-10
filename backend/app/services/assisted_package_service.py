"""``AssistedPackageService``: paquetes asistidos de WhatsApp (ADR-009) y TikTok (ADR-023).

Para un trabajo APROBADO (ADR-021) deja en Drive, dentro de la carpeta raíz del dueño:

* ``Para WhatsApp`` / ``Para TikTok`` (creada con ``drive.file``, idempotente);
* el archivo ADAPTADO y un ``.txt`` con el texto final, con nombre
  ``AAAA-MM-DD franja - categoria`` (más la extensión).

El dueño abre Drive en el celular, descarga el archivo y pega el texto. La app no publica nada,
no abre servidores ni automatiza WhatsApp Web ni la app (T-09, T-65, C-07).

Idempotencia: cada archivo lleva ``appProperties`` (huella del trabajo + tipo); antes de subir se
busca por esa huella, así que repetir la llamada no duplica nada (aunque el estado local se pierda).
"""

from __future__ import annotations

import contextlib
import json
import logging
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from app.core.clock import to_local
from app.core.errors import ForbiddenError, ValidationAppError
from app.core.http import SafeHttpClient
from app.integrations.composio.runtime import run_sync
from app.integrations.composio.state import fingerprint
from app.integrations.google.api import GoogleApi, check_id, parse_item
from app.integrations.google.constants import (
    DRIVE_BASE,
    FILE_FIELDS,
    SCOPE_DRIVE_FILE,
    SCOPE_DRIVE_READONLY,
)
from app.integrations.google.errors import (
    DriveNotFoundError,
    GoogleApiError,
    GoogleNotConnectedError,
    GoogleReauthRequiredError,
    GoogleScopeMissingError,
)
from app.integrations.google.runtime import GoogleRuntime
from app.models.enums import NotificationLevel, Platform, PublishStatus
from app.models.publishing import Job
from app.repositories.google_state_repository import GoogleStateRepository
from app.repositories.settings_repository import SettingsRepository
from app.services.assisted_ports import (
    AssistedPackageRequest,
    AssistedPackageResult,
    AssistedStatus,
)
from app.services.drive_tree import DriveTree
from app.services.notification_service import create_notification

logger = logging.getLogger(__name__)

FOLDER_NAMES: dict[Platform, str] = {
    Platform.WHATSAPP: "Para WhatsApp",
    Platform.TIKTOK: "Para TikTok",
}
#: Para que la sincronización de Drive NO tome estas carpetas como categorías de contenido.
ASSISTED_FOLDER_NAMES: frozenset[str] = frozenset(FOLDER_NAMES.values())

KEY_FOLDERS = "assisted.folders"
KEY_PKG_PREFIX = "assisted.pkg."
UPLOAD_URL = "https://www.googleapis.com/upload/drive/v3/files"
_FORBIDDEN_NAME_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
_MAX_PART = 80
_PROCESS_LOCK = threading.Lock()

_KEEP_STATES = frozenset(
    {
        PublishStatus.PROGRAMADO,
        PublishStatus.REPROGRAMADO,
        PublishStatus.PROCESANDO,
        PublishStatus.PUBLICADO,
        PublishStatus.FALLIDO,
    }
)

ApprovalGate = Callable[[str], bool]
ReadyHook = Callable[[AssistedPackageRequest, AssistedPackageResult], None]


def clean_part(text: str) -> str:
    """Fragmento seguro para un nombre de archivo (sin caracteres prohibidos ni controles)."""
    cleaned = _FORBIDDEN_NAME_CHARS.sub("-", text).strip(" .-")
    return cleaned[:_MAX_PART] or "sin-dato"


def base_name(request: AssistedPackageRequest) -> str:
    """``AAAA-MM-DD franja - categoria`` (fecha en hora de Colombia)."""
    day = to_local(request.scheduled_for).strftime("%Y-%m-%d")
    return f"{day} {clean_part(request.slot_label)} - {clean_part(request.category)}"


@dataclass(frozen=True)
class _Upload:
    file_id: str
    created: bool


class AssistedPackageService:
    """Implementa ``AssistedPackagePort``."""

    def __init__(
        self,
        runtime: GoogleRuntime,
        *,
        is_approved: ApprovalGate,
        on_ready: ReadyHook | None = None,
    ) -> None:
        self._rt = runtime
        self._is_approved = is_approved
        self._on_ready = on_ready

    # ------------------------------------------------------------------ puerto
    def prepare(self, request: AssistedPackageRequest) -> AssistedPackageResult:
        with _PROCESS_LOCK:
            return run_sync(self.prepare_async(request))

    def status(self, idempotency_key: str) -> dict[str, Any] | None:
        """Paquete ya preparado para ese trabajo (o ``None``); lo usa el panel."""
        with self._rt.session_factory() as session:
            row = SettingsRepository(session).get(f"{KEY_PKG_PREFIX}{fingerprint(idempotency_key)}")
            return dict(row.value) if row is not None and isinstance(row.value, dict) else None

    def retire_if_stale(self, job_id: str) -> bool:
        """Retira el paquete de ``job_id`` si ya no corresponde a su aprobación vigente (F-01)."""
        with _PROCESS_LOCK:
            return run_sync(self._retire_stale_async([job_id])) > 0

    def retire_all_stale(self) -> int:
        """Revisa todos los paquetes listos y retira los obsoletos. Devuelve cuántos retiró."""
        with self._rt.session_factory() as session:
            rows = SettingsRepository(session).all()
        jobs = [
            str(v["job_id"])
            for k, v in rows.items()
            if k.startswith(KEY_PKG_PREFIX) and isinstance(v, dict) and v.get("job_id")
        ]
        if not jobs:
            return 0
        with _PROCESS_LOCK:
            return run_sync(self._retire_stale_async(jobs))

    def retire_all_stale_if_connected(self) -> int:
        """Como ``retire_all_stale``, pero sin Google utilizable se omite con un aviso de una línea.

        Lo usa el mantenimiento periódico: un token caducado o una conexión ausente no es un fallo
        del mantenimiento (no se registra con traza); el aviso al dueño va por notificación.
        """
        try:
            return self.retire_all_stale()
        except (
            GoogleReauthRequiredError,
            GoogleNotConnectedError,
            GoogleScopeMissingError,
        ) as exc:
            logger.warning(
                "Mantenimiento: se omiten los paquetes asistidos obsoletos (%s)", exc.code
            )
            return 0

    def delivered_for(self, job_id: str, huella: str) -> bool:
        """``True`` si el paquete listo en Drive es el de ESA huella aprobada (F-01 / F-12)."""
        record = self.status(job_id)
        return (
            record is not None
            and record.get("status") == AssistedStatus.LISTO_PARA_PUBLICAR_A_MANO.value
            and record.get("huella") == huella
        )

    async def _retire_stale_async(self, job_ids: list[str]) -> int:
        self._rt.auth.require_scope(SCOPE_DRIVE_FILE)
        retired = 0
        async with self._rt.open_http() as http:
            api = GoogleApi(http, self._rt.auth, self._rt.sleep)
            for job_id in job_ids:
                record = self.status(job_id)
                if record is None or record.get("status") != "LISTO_PARA_PUBLICAR_A_MANO":
                    continue
                if not self._is_stale(job_id, str(record.get("huella", ""))):
                    continue
                await self._retire_record(api, job_id, record)
                retired += 1
        return retired

    def _is_stale(self, job_id: str, record_huella: str) -> bool:
        with self._rt.session_factory() as session:
            job = session.get(Job, job_id)
            if job is None or job.status not in _KEEP_STATES:
                return True
            if job.status is PublishStatus.PUBLICADO:
                return False  # ya se entregó/publicó: el paquete se conserva
            approval = (job.payload or {}).get("aprobacion")
            current = approval.get("huella") if isinstance(approval, dict) else None
            return bool(record_huella) and current != record_huella

    async def _trash(self, api: GoogleApi, file_id: str) -> None:
        with contextlib.suppress(DriveNotFoundError):  # si ya no estaba, no hay nada que hacer
            await api.request(
                "PATCH",
                f"{DRIVE_BASE}/files/{check_id(file_id)}",
                params={"fields": "id"},
                json_body={"trashed": True},
            )

    async def _retire_record(self, api: GoogleApi, job_id: str, record: dict[str, Any]) -> None:
        """Manda a la papelera de Drive el .txt y el archivo del paquete y lo marca RETIRADO."""
        for key in ("media_file_id", "text_file_id"):
            file_id = record.get(key)
            if isinstance(file_id, str) and file_id:
                await self._trash(api, file_id)
        fp = fingerprint(job_id)
        with self._rt.session_factory() as session:
            repo = GoogleStateRepository(session)
            repo.put(
                f"{KEY_PKG_PREFIX}{fp}",
                {
                    **record,
                    "status": AssistedStatus.RETIRADO.value,
                    "retired_at": self._rt.clock.now().isoformat(),
                },
                "Paquete asistido retirado de Drive (ya no está aprobado)",
            )
            self._rt.audit(
                session,
                actor="sistema",
                action="assisted.package_retired",
                entity_type="drive",
                entity_id=str(record.get("media_file_id", "")),
                payload={"plataforma": record.get("platform"), "huella": fp[:12]},
            )
            session.commit()

    async def prepare_async(self, request: AssistedPackageRequest) -> AssistedPackageResult:
        self._validate(request)
        self._rt.auth.require_scope(SCOPE_DRIVE_FILE)
        self._rt.auth.require_scope(SCOPE_DRIVE_READONLY)
        job_fp = fingerprint(request.idempotency_key)
        # F-01: el paquete se identifica por la HUELLA aprobada, no solo por el trabajo.
        fp = (
            fingerprint(f"{request.idempotency_key}:{request.huella}") if request.huella else job_fp
        )
        folder_name = FOLDER_NAMES[request.platform]
        assert request.media.output_path is not None  # noqa: S101 - validado en _validate
        media_path: Path = request.media.output_path
        media_bytes = media_path.read_bytes()
        text_bytes = (request.caption.strip() + "\n").encode("utf-8")
        mime = request.media.mime_type or "application/octet-stream"
        async with self._rt.open_http() as http:
            api = GoogleApi(http, self._rt.auth, self._rt.sleep)
            folder_id = await self._ensure_folder(api, request.platform)
            previous = self.status(request.idempotency_key)
            if (
                previous is not None
                and previous.get("status") == AssistedStatus.LISTO_PARA_PUBLICAR_A_MANO.value
                and previous.get("huella", "") != request.huella
            ):
                await self._retire_record(api, request.idempotency_key, previous)
            name = await self._free_base_name(api, folder_id, base_name(request), media_path, fp)
            media = await self._ensure_file(
                http,
                api,
                folder_id,
                f"{name}{media_path.suffix.lower()}",
                mime,
                media_bytes,
                fp,
                "media",
            )
            text = await self._ensure_file(
                http, api, folder_id, f"{name}.txt", "text/plain", text_bytes, fp, "texto"
            )
        created = media.created or text.created
        result = AssistedPackageResult(
            platform=request.platform,
            status=AssistedStatus.LISTO_PARA_PUBLICAR_A_MANO,
            folder_id=folder_id,
            folder_name=folder_name,
            base_name=name,
            media_file_id=media.file_id,
            text_file_id=text.file_id,
            created=created,
        )
        self._persist(request, result, job_fp)
        if self._on_ready is not None:
            self._on_ready(request, result)
        return result

    # ------------------------------------------------------------------ validación
    def _validate(self, request: AssistedPackageRequest) -> None:
        if request.platform not in FOLDER_NAMES:
            raise ValidationAppError("Los paquetes asistidos son solo para WhatsApp y TikTok.")
        if not self._is_approved(request.idempotency_key):
            raise ForbiddenError(  # ADR-021: nada sale del panel sin aprobación del dueño
                "El trabajo no está aprobado: no se prepara ningún paquete."
            )
        media = request.media
        if not media.ok or media.output_path is None or not media.output_path.is_file():
            raise ValidationAppError("No hay un archivo adaptado listo para este paquete.")
        if not request.caption.strip():
            raise ValidationAppError("El paquete necesita el texto aprobado.")

    # ------------------------------------------------------------------ carpetas
    async def _ensure_folder(self, api: GoogleApi, platform: Platform) -> str:
        name = FOLDER_NAMES[platform]
        with self._rt.session_factory() as session:
            root_id = DriveTree.load(GoogleStateRepository(session)).require_root()
            cache = GoogleStateRepository(session).get(KEY_FOLDERS)
        cached = cache.get(platform.value)
        if isinstance(cached, str):
            try:
                item = await api.get_file(cached)
                if not item.trashed and root_id in item.parents:
                    return cached
            except DriveNotFoundError:  # ya no estaba
                pass
        found = await api.find_child_folder(root_id, name)
        created = found is None
        folder = found if found is not None else await api.create_folder(name, root_id)
        cache[platform.value] = folder.id
        with self._rt.session_factory() as session:
            GoogleStateRepository(session).put(
                KEY_FOLDERS, cache, "Carpetas de paquetes asistidos (ids de Drive)"
            )
            if created:
                self._rt.audit(
                    session,
                    actor="sistema",
                    action="assisted.folder_created",
                    entity_type="drive",
                    entity_id=folder.id,
                    payload={"carpeta": name},
                )
            session.commit()
        return folder.id

    # ------------------------------------------------------------------ archivos
    async def _query(self, api: GoogleApi, folder_id: str, extra: str) -> list[Any]:
        response = await api.request(
            "GET",
            f"{DRIVE_BASE}/files",
            params={
                "q": f"'{folder_id}' in parents and trashed = false and {extra}",
                "pageSize": "10",
                "fields": f"files({FILE_FIELDS})",
                "spaces": "drive",
            },
            max_bytes=2_000_000,
        )
        files = response.json().get("files") or []
        return [parse_item(f) for f in files if isinstance(f, dict)]

    async def _free_base_name(
        self, api: GoogleApi, folder_id: str, base: str, media_path: Path, fp: str
    ) -> str:
        """Nombre libre; si ya hay archivos NUESTROS de este trabajo, se reutiliza su nombre."""
        mine = await self._query(
            api,
            folder_id,
            f"appProperties has {{ key='perchas_key' and value='{fp}' }} "
            "and appProperties has { key='perchas_kind' and value='texto' }",
        )
        if mine:
            return re.sub(r"\.txt$", "", mine[0].name)
        for n in range(1, 50):
            candidate = base if n == 1 else f"{base} ({n})"
            taken = await self._query(
                api, folder_id, f"name = '{_esc(candidate + media_path.suffix.lower())}'"
            )
            taken_txt = await self._query(api, folder_id, f"name = '{_esc(candidate + '.txt')}'")
            if not taken and not taken_txt:
                return candidate
        raise ValidationAppError("Hay demasiados paquetes con el mismo nombre en la carpeta.")

    async def _ensure_file(
        self,
        http: SafeHttpClient,
        api: GoogleApi,
        folder_id: str,
        name: str,
        mime: str,
        content: bytes,
        fp: str,
        kind: str,
    ) -> _Upload:
        existing = await self._query(
            api,
            folder_id,
            f"appProperties has {{ key='perchas_key' and value='{fp}' }} "
            f"and appProperties has {{ key='perchas_kind' and value='{kind}' }}",
        )
        if existing:
            return _Upload(existing[0].id, created=False)
        metadata = {
            "name": name,
            "parents": [folder_id],
            "mimeType": mime,
            "appProperties": {"perchas_key": fp, "perchas_kind": kind},
        }
        start = await self._authed(
            http,
            "POST",
            UPLOAD_URL,
            params={"uploadType": "resumable", "fields": "id"},
            headers={"X-Upload-Content-Type": mime},
            json_body=metadata,
        )
        location = start.headers.get("location")
        if start.status_code != 200 or not location:
            raise GoogleApiError("Google no aceptó iniciar la subida del paquete.")
        done = await self._authed(
            http, "PUT", location, headers={"Content-Type": mime}, content=content
        )
        data = _json(done)
        file_id = data.get("id")
        if done.status_code not in (200, 201) or not isinstance(file_id, str):
            raise GoogleApiError("Google no aceptó la subida del paquete.")
        return _Upload(file_id, created=True)

    async def _authed(
        self,
        http: SafeHttpClient,
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        params: dict[str, str] | None = None,
        json_body: Any = None,
        content: bytes | None = None,
    ) -> httpx.Response:
        force = False
        while True:
            token = await self._rt.auth.access_token(http, force=force)
            response = await http.request(
                method,
                url,
                headers={"Authorization": f"Bearer {token}", **headers},
                params=params,
                json=json_body,
                content=content,
                max_bytes=2_000_000,
            )
            if response.status_code == 401 and not force:
                force = True
                self._rt.auth.clear_cache()
                continue
            return response

    # ------------------------------------------------------------------ estado y aviso
    def _persist(
        self, request: AssistedPackageRequest, result: AssistedPackageResult, fp: str
    ) -> None:
        with self._rt.session_factory() as session:
            repo = GoogleStateRepository(session)
            first = repo.get(f"{KEY_PKG_PREFIX}{fp}") == {}
            repo.put(
                f"{KEY_PKG_PREFIX}{fp}",
                {
                    "status": result.status.value,
                    "job_id": request.idempotency_key,
                    "huella": request.huella,
                    "platform": request.platform.value,
                    "folder_id": result.folder_id,
                    "base_name": result.base_name,
                    "media_file_id": result.media_file_id,
                    "text_file_id": result.text_file_id,
                    "prepared_at": self._rt.clock.now().isoformat(),
                },
                "Paquete asistido listo para publicar a mano (sin datos de clientes)",
            )
            if result.created or first:
                self._rt.audit(
                    session,
                    actor="sistema",
                    action="assisted.package_ready",
                    entity_type="drive",
                    entity_id=result.media_file_id,
                    payload={
                        "plataforma": request.platform.value,
                        "carpeta": result.folder_name,
                        "huella": fp[:12],
                    },
                )
                create_notification(
                    session,
                    self._rt.clock,
                    level=NotificationLevel.INFO,
                    title=f"Listo para publicar a mano en {result.folder_name[5:]}",
                    message=(
                        f"El archivo y el texto de «{result.base_name}» están en la carpeta "
                        f"«{result.folder_name}» de Drive. Ábralos desde el celular y publique."
                    ),
                    entity_type="assisted_package",
                    entity_id=fp[:32],
                )
            session.commit()


def _esc(value: str) -> str:
    return value.replace("\\", "\\\\").replace("'", "\\'")


def _json(response: httpx.Response) -> dict[str, Any]:
    try:
        data = json.loads(response.content or b"{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}
