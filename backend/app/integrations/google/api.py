"""Cliente REST mínimo de Google (Drive v3 y Calendar v3) sobre ``core/http.py``.

- Autenticación con el access token de ``GoogleAuth`` (un 401 renueva el token una vez).
- Reintentos con backoff exponencial ante 429, 5xx y 403 ``rateLimitExceeded``:
  ``min(2^n + aleatorio, 32 s)``, respetando ``Retry-After``.
- Los errores se traducen a excepciones de dominio SIN reenviar el cuerpo de Google.
- Todas las consultas de listado llevan ``'<id>' in parents`` (T-21): el ``id`` se valida con una
  expresión estricta antes de interpolarlo en la consulta.
"""

from __future__ import annotations

import json
import logging
import random
import re
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx

from app.core.errors import ValidationAppError
from app.core.http import SafeHttpClient
from app.integrations.google.constants import (
    CALENDAR_BASE,
    DRIVE_BASE,
    FILE_FIELDS,
    FOLDER_MIME,
    LIST_PAGE_SIZE,
    MAX_ATTEMPTS,
    MAX_BACKOFF_SECONDS,
    RATE_LIMIT_REASONS,
    SHORTCUT_MIME,
)
from app.integrations.google.errors import (
    DriveNotFoundError,
    GoogleApiError,
    GooglePermissionError,
    GoogleRateLimitError,
    GoogleReauthRequiredError,
)
from app.integrations.google.oauth import GoogleAuth

logger = logging.getLogger(__name__)

_ID = re.compile(r"^[A-Za-z0-9_\-]{5,128}$")
_RNG = random.SystemRandom()
Sleep = Callable[[float], Awaitable[None]]


class ExportTooLargeError(GoogleApiError):
    code = "documento_demasiado_grande"
    message = "El documento exportado supera el límite de tamaño de Google."


def check_id(value: str, *, allow_root: bool = False) -> str:
    """Valida un ``fileId`` antes de usarlo en una URL o en una consulta ``q``."""
    if allow_root and value == "root":
        return value
    if not _ID.match(value):
        raise ValidationAppError("El identificador de Drive no es válido.")
    return value


def escape_q(value: str) -> str:
    """Escapa un literal para la sintaxis ``q`` de Drive."""
    return value.replace("\\", "\\\\").replace("'", "\\'")


# ===================================================================================== modelos
@dataclass(frozen=True)
class DriveItem:
    id: str
    name: str
    mime: str
    md5: str | None = None
    size: int | None = None
    modified: datetime | None = None
    parents: tuple[str, ...] = ()
    trashed: bool = False
    width: int | None = None
    height: int | None = None
    duration_s: float | None = None
    shortcut_target: str | None = None

    @property
    def is_folder(self) -> bool:
        return self.mime == FOLDER_MIME

    @property
    def is_shortcut(self) -> bool:
        return self.mime == SHORTCUT_MIME


@dataclass(frozen=True)
class Change:
    file_id: str
    removed: bool
    item: DriveItem | None


@dataclass(frozen=True)
class ChangesPage:
    changes: list[Change]
    next_page_token: str | None
    new_start_page_token: str | None


@dataclass(frozen=True)
class RangeChunk:
    data: bytes
    total: int | None
    end_of_file: bool


@dataclass(frozen=True)
class Permission:
    id: str
    type: str
    role: str
    email: str | None = None
    name: str | None = None


@dataclass
class Page:
    items: list[DriveItem] = field(default_factory=list)
    next_page_token: str | None = None


def _parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _int_or_none(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def parse_item(raw: Mapping[str, Any]) -> DriveItem:
    image = raw.get("imageMediaMetadata") or {}
    video = raw.get("videoMediaMetadata") or {}
    shortcut = raw.get("shortcutDetails") or {}
    parents = raw.get("parents") or []
    duration_ms = _int_or_none(video.get("durationMillis"))
    md5 = raw.get("md5Checksum")
    return DriveItem(
        id=str(raw.get("id", "")),
        name=str(raw.get("name", "")),
        mime=str(raw.get("mimeType", "")),
        md5=md5.lower() if isinstance(md5, str) and md5 else None,
        size=_int_or_none(raw.get("size")),
        modified=_parse_time(raw.get("modifiedTime")),
        parents=tuple(p for p in parents if isinstance(p, str)),
        trashed=bool(raw.get("trashed", False)),
        width=_int_or_none(image.get("width") or video.get("width")),
        height=_int_or_none(image.get("height") or video.get("height")),
        duration_s=duration_ms / 1000.0 if duration_ms is not None else None,
        shortcut_target=shortcut.get("targetId") if isinstance(shortcut, dict) else None,
    )


def _error_reason(response: httpx.Response) -> str:
    try:
        body = json.loads(response.content or b"{}")
    except ValueError:
        return ""
    err = body.get("error") if isinstance(body, dict) else None
    if isinstance(err, dict):
        errors = err.get("errors")
        if isinstance(errors, list) and errors and isinstance(errors[0], dict):
            return str(errors[0].get("reason", "")).lower()
        return str(err.get("status", "")).lower()
    return ""


# ====================================================================================== cliente
class GoogleApi:
    """Cliente autenticado con reintentos. Un objeto por operación (comparte el ``http``)."""

    def __init__(self, http: SafeHttpClient, auth: GoogleAuth, sleep: Sleep) -> None:
        self._http = http
        self._auth = auth
        self._sleep = sleep

    # -- núcleo ---------------------------------------------------------------------------
    async def request(
        self,
        method: str,
        url: str,
        *,
        params: Mapping[str, Any] | None = None,
        json_body: Any = None,
        headers: Mapping[str, str] | None = None,
        max_bytes: int | None = None,
        ok_statuses: frozenset[int] = frozenset(),
    ) -> httpx.Response:
        refreshed = False
        last_rate_limited = False
        for attempt in range(MAX_ATTEMPTS):
            token = await self._auth.access_token(self._http, force=refreshed)
            request_headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
            request_headers.update(headers or {})
            try:
                response = await self._http.request(
                    method,
                    url,
                    headers=request_headers,
                    params=params,
                    json=json_body,
                    max_bytes=max_bytes,
                )
            except httpx.TransportError:
                logger.warning("Google: error de red (intento %s)", attempt + 1)
                last_rate_limited = False
                await self._backoff(attempt, None)
                continue
            status = response.status_code
            if 200 <= status < 300 or status in ok_statuses:
                return response
            if status == 401 and not refreshed:
                refreshed = True
                self._auth.clear_cache()
                continue
            reason = _error_reason(response)
            if status == 429 or status >= 500 or (status == 403 and reason in RATE_LIMIT_REASONS):
                last_rate_limited = status in (403, 429)
                logger.warning("Google: HTTP %s (%s); se reintenta", status, reason or "-")
                await self._backoff(attempt, response.headers.get("retry-after"))
                continue
            self._raise_for(status, reason)
        if last_rate_limited:
            raise GoogleRateLimitError()
        raise GoogleApiError("Google no respondió después de varios intentos.")

    async def _backoff(self, attempt: int, retry_after: str | None) -> None:
        delay = min(2.0**attempt + _RNG.random(), MAX_BACKOFF_SECONDS)
        if retry_after and retry_after.strip().isdigit():
            delay = max(delay, min(float(retry_after), 60.0))
        await self._sleep(delay)

    @staticmethod
    def _raise_for(status: int, reason: str) -> None:
        if status == 401:
            raise GoogleReauthRequiredError()
        if status == 404:
            raise DriveNotFoundError()
        if reason == "exportsizelimitexceeded":
            raise ExportTooLargeError()
        if status == 403:
            # El motivo (p. ej. ``accessnotconfigured`` = API sin habilitar en Google Cloud,
            # ``insufficientpermissions`` = alcance no concedido) es un código corto de Google, sin
            # datos del usuario; registrarlo evita tener que adivinar la causa del 403.
            logger.warning("Google: HTTP 403 (%s)", reason[:64] or "-")
            raise GooglePermissionError()
        logger.warning("Google: HTTP %s (%s)", status, reason or "-")
        raise GoogleApiError()

    async def _json(self, method: str, url: str, **kwargs: Any) -> dict[str, Any]:
        response = await self.request(method, url, max_bytes=8_000_000, **kwargs)
        try:
            data = json.loads(response.content or b"{}")
        except ValueError as exc:
            raise GoogleApiError("Google devolvió una respuesta no válida.") from exc
        if not isinstance(data, dict):
            raise GoogleApiError("Google devolvió una respuesta no válida.")
        return data

    # -- Drive: archivos --------------------------------------------------------------------
    async def get_file(self, file_id: str, fields: str = FILE_FIELDS) -> DriveItem:
        check_id(file_id, allow_root=True)
        data = await self._json("GET", f"{DRIVE_BASE}/files/{file_id}", params={"fields": fields})
        return parse_item(data)

    async def get_file_raw(self, file_id: str, fields: str) -> dict[str, Any]:
        check_id(file_id, allow_root=True)
        return await self._json("GET", f"{DRIVE_BASE}/files/{file_id}", params={"fields": fields})

    async def list_children_page(
        self,
        parent_id: str,
        *,
        page_token: str | None = None,
        page_size: int = LIST_PAGE_SIZE,
        only_folders: bool = False,
        only_files: bool = False,
        mime: str | None = None,
    ) -> Page:
        """Hijos directos de ``parent_id`` (la consulta SIEMPRE lleva ``in parents``)."""
        check_id(parent_id, allow_root=True)
        q = f"'{parent_id}' in parents and trashed = false"
        if only_folders:
            q += f" and mimeType = '{FOLDER_MIME}'"
        if only_files:
            q += f" and mimeType != '{FOLDER_MIME}'"
        if mime:
            q += f" and mimeType = '{escape_q(mime)}'"
        params: dict[str, Any] = {
            "q": q,
            "pageSize": str(page_size),
            "fields": f"nextPageToken,files({FILE_FIELDS})",
            "orderBy": "folder,name",
            "spaces": "drive",
        }
        if page_token:
            params["pageToken"] = page_token
        data = await self._json("GET", f"{DRIVE_BASE}/files", params=params)
        files = data.get("files") or []
        token = data.get("nextPageToken")
        return Page(
            items=[parse_item(f) for f in files if isinstance(f, dict)],
            next_page_token=token if isinstance(token, str) and token else None,
        )

    async def iter_children(
        self, parent_id: str, **kwargs: Any
    ) -> AsyncIterator[tuple[list[DriveItem], str | None]]:
        """Recorre TODAS las páginas de hijos; produce ``(items, siguiente_token)``."""
        token: str | None = None
        while True:
            page = await self.list_children_page(parent_id, page_token=token, **kwargs)
            yield page.items, page.next_page_token
            token = page.next_page_token
            if token is None:
                return

    async def find_child_folder(self, parent_id: str, name: str) -> DriveItem | None:
        check_id(parent_id, allow_root=True)
        q = (
            f"'{parent_id}' in parents and trashed = false and mimeType = '{FOLDER_MIME}' "
            f"and name = '{escape_q(name)}'"
        )
        data = await self._json(
            "GET",
            f"{DRIVE_BASE}/files",
            params={"q": q, "pageSize": "10", "fields": f"files({FILE_FIELDS})", "spaces": "drive"},
        )
        files = [parse_item(f) for f in data.get("files") or [] if isinstance(f, dict)]
        return files[0] if files else None

    async def create_folder(self, name: str, parent_id: str) -> DriveItem:
        check_id(parent_id)
        data = await self._json(
            "POST",
            f"{DRIVE_BASE}/files",
            params={"fields": FILE_FIELDS},
            json_body={"name": name, "mimeType": FOLDER_MIME, "parents": [parent_id]},
        )
        return parse_item(data)

    async def export_text(self, file_id: str, *, max_bytes: int) -> bytes:
        """``files.export`` como ``text/plain`` (Google limita la exportación a 10 MB)."""
        check_id(file_id)
        response = await self.request(
            "GET",
            f"{DRIVE_BASE}/files/{file_id}/export",
            params={"mimeType": "text/plain"},
            headers={"Accept": "text/plain"},
            max_bytes=max_bytes,
        )
        return response.content

    async def download_range(self, file_id: str, start: int, end: int) -> RangeChunk:
        """Descarga el rango ``[start, end]`` (inclusive). 416 indica fin de archivo."""
        check_id(file_id)
        response = await self.request(
            "GET",
            f"{DRIVE_BASE}/files/{file_id}",
            params={"alt": "media"},
            headers={"Range": f"bytes={start}-{end}", "Accept": "*/*"},
            max_bytes=(end - start + 1) + 1024,
            ok_statuses=frozenset({416}),
        )
        if response.status_code == 416:
            return RangeChunk(b"", None, True)
        total: int | None = None
        content_range = response.headers.get("content-range", "")
        match = re.match(r"^bytes \d+-\d+/(\d+|\*)$", content_range)
        if match and match.group(1) != "*":
            total = int(match.group(1))
        data = response.content
        if response.status_code == 200:
            # El servidor ignoró Range y devolvió todo: es el archivo completo.
            return RangeChunk(data, len(data), True)
        done = len(data) < (end - start + 1) or (total is not None and start + len(data) >= total)
        return RangeChunk(data, total, done)

    async def list_permissions(self, file_id: str) -> list[Permission]:
        check_id(file_id)
        out: list[Permission] = []
        token: str | None = None
        for _ in range(20):
            params: dict[str, Any] = {
                "fields": "nextPageToken,permissions(id,type,role,emailAddress,displayName)",
                "pageSize": "100",
            }
            if token:
                params["pageToken"] = token
            data = await self._json(
                "GET", f"{DRIVE_BASE}/files/{file_id}/permissions", params=params
            )
            for raw in data.get("permissions") or []:
                if isinstance(raw, dict):
                    out.append(
                        Permission(
                            id=str(raw.get("id", "")),
                            type=str(raw.get("type", "")),
                            role=str(raw.get("role", "")),
                            email=raw.get("emailAddress"),
                            name=raw.get("displayName"),
                        )
                    )
            nxt = data.get("nextPageToken")
            token = nxt if isinstance(nxt, str) and nxt else None
            if token is None:
                break
        return out

    # -- Drive: cambios -----------------------------------------------------------------------
    async def start_page_token(self) -> str:
        data = await self._json("GET", f"{DRIVE_BASE}/changes/startPageToken")
        token = data.get("startPageToken")
        if not isinstance(token, str) or not token:
            raise GoogleApiError("Google no devolvió el punto de partida de cambios.")
        return token

    async def list_changes(self, page_token: str) -> ChangesPage:
        data = await self._json(
            "GET",
            f"{DRIVE_BASE}/changes",
            params={
                "pageToken": page_token,
                "pageSize": "100",
                "includeRemoved": "true",
                "spaces": "drive",
                "fields": (
                    f"nextPageToken,newStartPageToken,changes(fileId,removed,file({FILE_FIELDS}))"
                ),
            },
        )
        changes: list[Change] = []
        for raw in data.get("changes") or []:
            if not isinstance(raw, dict):
                continue
            file_raw = raw.get("file")
            changes.append(
                Change(
                    file_id=str(raw.get("fileId", "")),
                    removed=bool(raw.get("removed", False)),
                    item=parse_item(file_raw) if isinstance(file_raw, dict) else None,
                )
            )
        nxt = data.get("nextPageToken")
        new_start = data.get("newStartPageToken")
        return ChangesPage(
            changes=changes,
            next_page_token=nxt if isinstance(nxt, str) and nxt else None,
            new_start_page_token=new_start if isinstance(new_start, str) and new_start else None,
        )

    # -- Calendar -----------------------------------------------------------------------------
    async def calendar_insert(self, summary: str, time_zone: str) -> str:
        data = await self._json(
            "POST",
            f"{CALENDAR_BASE}/calendars",
            json_body={"summary": summary, "timeZone": time_zone},
        )
        cal_id = data.get("id")
        if not isinstance(cal_id, str) or not cal_id:
            raise GoogleApiError("Google no devolvió el identificador del calendario.")
        return cal_id

    async def calendar_event_exists(self, calendar_id: str) -> bool:
        try:
            await self._json("GET", f"{CALENDAR_BASE}/calendars/{_cal_path(calendar_id)}")
        except DriveNotFoundError:
            return False
        return True

    async def calendar_upsert_event(
        self, calendar_id: str, event_id: str, body: Mapping[str, Any]
    ) -> str:
        """Idempotente: inserta con id propio; si ya existe (409), actualiza. Devuelve la acción."""
        base = f"{CALENDAR_BASE}/calendars/{_cal_path(calendar_id)}/events"
        payload = {**body, "id": event_id}
        response = await self.request(
            "POST", base, json_body=payload, max_bytes=2_000_000, ok_statuses=frozenset({409})
        )
        if response.status_code != 409:
            return "creado"
        await self.request("PUT", f"{base}/{event_id}", json_body=payload, max_bytes=2_000_000)
        return "actualizado"

    async def calendar_delete_event(self, calendar_id: str, event_id: str) -> None:
        await self.request(
            "DELETE",
            f"{CALENDAR_BASE}/calendars/{_cal_path(calendar_id)}/events/{event_id}",
            max_bytes=100_000,
            ok_statuses=frozenset({404, 410}),
        )


def _cal_path(calendar_id: str) -> str:
    from urllib.parse import quote

    return quote(calendar_id, safe="")
