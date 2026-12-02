"""``ComposioClient``: REST v3.1 de Composio sobre ``core/http.py`` (el único cliente HTTP).

Reglas:

* La clave (``x-api-key``) sale del ``SecretStore`` en cada petición y solo viaja a
  ``backend.composio.dev``. Nunca se guarda en el objeto, ni aparece en logs, respuestas o
  excepciones (los mensajes de error son fijos; el texto de Composio se redacta y se recorta).
* Se interpreta ``successful``/``error`` aun con HTTP 200.
* Mapeo de errores: 401/403/422 -> cuenta (reconectar); 402 -> saldo; 410 -> herramienta
  obsoleta; 429 -> espera (``Retry-After``); 408/5xx/tiempo agotado/respuesta ilegible en una
  ESCRITURA -> AMBIGUO (jamás se reintenta).
* Reintentos (backoff exponencial con jitter) SOLO para lecturas.
* La subida de archivos usa un segundo cliente, aparte, para la URL prefirmada: hosts validados
  por sufijo de proveedor de almacenamiento, sin redirecciones y SIN la clave.
"""

from __future__ import annotations

import hashlib
import json
import logging
import random
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx

from app.core.http import BlockedRequestError, SafeHttpClient
from app.core.logging import redact_text
from app.integrations.composio import constants as c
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
)
from app.integrations.composio.tools import WRITE_TOOLS, check_arguments, file_object

logger = logging.getLogger(__name__)

_RNG = random.SystemRandom()
Sleep = Callable[[float], Awaitable[None]]
KeyProvider = Callable[[], str | None]

_AUTH_HINTS = (
    "oauth",
    "access token",
    "token has expired",
    "session has expired",
    "(#190)",
    "code 190",
    "not authorized",
    "permission",
    "disconnected",
    "reconnect",
    "revoked",
)
_RATE_HINTS = ("rate limit", "too many", "limit reached", "quota", "(#4)", "(#17)", "(#32)")
_TRANSIENT_HINTS = (
    "timeout",
    "timed out",
    "temporar",
    "try again",
    "unavailable",
    "internal server error",
    "unexpected error",
    "9007",
    "not ready",
    "not available",
)


@dataclass(frozen=True)
class ToolResult:
    """Respuesta de una ejecución con ``successful=true``."""

    data: dict[str, Any]
    log_id: str | None = None


@dataclass(frozen=True)
class ConnectedAccount:
    id: str
    toolkit: str
    status: str
    label: str = ""
    #: Identificador del usuario dueño de la conexión; Composio lo exige al ejecutar (error 1811).
    user_id: str = ""

    @property
    def active(self) -> bool:
        return self.status.upper() == "ACTIVE"


@dataclass(frozen=True)
class LogEntry:
    id: str
    timestamp: datetime | None
    status: str
    tool_slug: str | None = None

    @property
    def succeeded(self) -> bool:
        return self.status.lower() in {"success", "successful", "succeeded", "ok"}

    @property
    def failed(self) -> bool:
        return self.status.lower() in {"failed", "failure", "error"}


def classify_tool_error(text: str) -> ComposioError:
    """Clasifica el ``error`` de un ``successful=false`` recibido con HTTP 200."""
    safe = redact_text(text)[:200]
    lowered = text.lower()
    if any(hint in lowered for hint in _AUTH_HINTS):
        return ComposioAccountError("La red rechazó el acceso de la cuenta.", detail=safe)
    if any(hint in lowered for hint in _RATE_HINTS):
        return ComposioRateLimitedError(3600.0)
    if any(hint in lowered for hint in _TRANSIENT_HINTS):
        return ComposioAmbiguousError("La red no confirmó el resultado.", detail=safe)
    return ComposioRejectedError("La red rechazó la publicación.", detail=safe)


def parse_retry_after(value: str | None) -> float:
    """``Retry-After`` en segundos (acotado); sin valor válido, 60 s."""
    if value and value.strip().replace(".", "", 1).isdigit():
        return min(max(float(value.strip()), 1.0), c.MAX_RETRY_AFTER_SECONDS)
    return 60.0


def _epoch_ms(moment: datetime) -> int:
    return int(moment.astimezone(UTC).timestamp() * 1000)


def _parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _retry_after_of(exc: ComposioError) -> float | None:
    return exc.retry_after_seconds if isinstance(exc, ComposioRateLimitedError) else None


class ComposioClient:
    """Cliente de una operación (se crea y se cierra por operación, como el de Google)."""

    def __init__(
        self,
        http: SafeHttpClient,
        key_provider: KeyProvider,
        *,
        toolkit_version: str,
        sleep: Sleep,
        upload_http_factory: Callable[[], SafeHttpClient] | None = None,
        max_response_bytes: int = c.MAX_RESPONSE_BYTES,
        read_attempts: int = c.READ_ATTEMPTS,
    ) -> None:
        self._http = http
        self._max_response_bytes = max_response_bytes
        self._read_attempts = max(1, read_attempts)
        self._key_provider = key_provider
        self._version = toolkit_version
        self._sleep = sleep
        self._upload_http_factory = upload_http_factory
        #: connected_account_id -> user_id (caché de esta operación).
        self._user_ids: dict[str, str] = {}

    async def aclose(self) -> None:
        await self._http.aclose()

    # ------------------------------------------------------------------ núcleo
    def _headers(self) -> dict[str, str]:
        key = self._key_provider()
        if not key:
            raise ComposioNotConfiguredError()
        return {"x-api-key": key, "Accept": "application/json"}

    async def _send(
        self,
        method: str,
        path: str,
        *,
        json_body: Any = None,
        params: Mapping[str, Any] | None = None,
    ) -> httpx.Response:
        """Una petición. Los fallos de transporte se traducen a NO_ENVIADO o AMBIGUO."""
        headers = self._headers()
        try:
            return await self._http.request(
                method,
                f"{c.BASE_URL}{path}",
                headers=headers,
                params=params,
                json=json_body,
                max_bytes=self._max_response_bytes,
            )
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as exc:
            raise ComposioNotSentError("No se pudo conectar con Composio.") from exc
        except BlockedRequestError as exc:
            if "tamaño" in str(exc):  # la respuesta ya llegó: el efecto pudo ocurrir
                raise ComposioAmbiguousError("La respuesta de Composio era inválida.") from exc
            raise ComposioNotSentError("La conexión con Composio fue bloqueada.") from exc
        except httpx.HTTPError as exc:
            logger.warning("Composio: fallo de red (%s)", type(exc).__name__)
            raise ComposioAmbiguousError("Composio no respondió a tiempo.") from exc

    @staticmethod
    def _error_for_status(response: httpx.Response) -> ComposioError:
        status = response.status_code
        if status in (401, 403, 422):
            return ComposioAccountError("Composio rechazó la cuenta o la clave.")
        if status == 402:
            return ComposioBalanceError("El saldo o el plan de Composio se agotó.")
        if status == 410:
            return ComposioToolObsoleteError("La herramienta de Composio quedó obsoleta.")
        if status == 429:
            return ComposioRateLimitedError(parse_retry_after(response.headers.get("retry-after")))
        if status == 408 or status >= 500:
            return ComposioAmbiguousError(f"Composio respondió con un error temporal ({status}).")
        return ComposioRejectedError(f"Composio rechazó la petición ({status}).")

    async def _backoff(self, attempt: int, retry_after: float | None = None) -> None:
        delay = min(2.0**attempt + _RNG.random(), c.MAX_BACKOFF_SECONDS)
        if retry_after is not None:
            delay = max(delay, min(retry_after, 60.0))
        await self._sleep(delay)

    @staticmethod
    def _json(response: httpx.Response) -> dict[str, Any] | None:
        try:
            data = json.loads(response.content or b"")
        except ValueError:
            return None
        return data if isinstance(data, dict) else None

    # ------------------------------------------------------------------ ejecución
    async def execute(
        self, slug: str, arguments: Mapping[str, Any], *, connected_account_id: str
    ) -> ToolResult:
        """Ejecuta una herramienta. ESCRITURA: un solo intento. LECTURA: con reintentos."""
        check_arguments(slug, arguments)
        is_write = slug in WRITE_TOOLS
        body: dict[str, Any] = {
            "connected_account_id": connected_account_id,
            "arguments": dict(arguments),
            "version": c.pinned_version_for(slug, self._version),
        }
        user_id = await self._user_id_for(connected_account_id)
        if user_id:
            body["user_id"] = user_id
        attempts = 1 if is_write else self._read_attempts
        last: ComposioError | None = None
        for attempt in range(attempts):
            try:
                response = await self._send("POST", f"/tools/execute/{slug}", json_body=body)
                return self._interpret(response)
            except (ComposioAmbiguousError, ComposioRateLimitedError, ComposioNotSentError) as exc:
                last = exc
                if is_write:
                    raise
                if attempt == attempts - 1:
                    break
                await self._backoff(attempt, _retry_after_of(exc))
        raise ComposioUnavailableError("Composio no respondió a la lectura.") from last

    def _interpret(self, response: httpx.Response) -> ToolResult:
        if not 200 <= response.status_code < 300:
            raise self._error_for_status(response)
        payload = self._json(response)
        if payload is None or not isinstance(payload.get("successful"), bool):
            raise ComposioAmbiguousError("Composio devolvió una respuesta ilegible.")
        if payload["successful"] is not True:
            raise classify_tool_error(str(payload.get("error") or ""))
        data = payload.get("data")
        log_id = payload.get("log_id")
        return ToolResult(
            data=data if isinstance(data, dict) else {},
            log_id=log_id if isinstance(log_id, str) else None,
        )

    async def _user_id_for(self, connected_account_id: str) -> str:
        """``user_id`` de la conexión (Composio lo exige junto a ``connected_account_id``).

        Se lee una vez por operación de la lista de cuentas del proyecto. Si no se puede leer,
        se envía sin él y Composio responde con su error habitual (no se inventa un valor).
        """
        if connected_account_id not in self._user_ids:
            try:
                accounts = await self.list_connected_accounts()
            except ComposioError:
                accounts = []
            for account in accounts:
                self._user_ids[account.id] = account.user_id
            # Ausente o lectura fallida: se recuerda en esta operación para no repetir la consulta.
            self._user_ids.setdefault(connected_account_id, "")
        return self._user_ids[connected_account_id]

    # ------------------------------------------------------------------ lecturas auxiliares
    async def _read_json(
        self,
        method: str,
        path: str,
        *,
        json_body: Any = None,
        params: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Lectura con reintentos (429, 408, 5xx y fallos de red)."""
        last: ComposioError | None = None
        for attempt in range(c.READ_ATTEMPTS):
            try:
                response = await self._send(method, path, json_body=json_body, params=params)
                if not 200 <= response.status_code < 300:
                    raise self._error_for_status(response)
                payload = self._json(response)
                if payload is None:
                    raise ComposioAmbiguousError("Composio devolvió una respuesta ilegible.")
                return payload
            except (ComposioAmbiguousError, ComposioRateLimitedError, ComposioNotSentError) as exc:
                last = exc
                if attempt == c.READ_ATTEMPTS - 1:
                    break
                await self._backoff(attempt, _retry_after_of(exc))
        raise ComposioUnavailableError("Composio no respondió a la lectura.") from last

    async def list_connected_accounts(self) -> list[ConnectedAccount]:
        """Cuentas conectadas del proyecto (NO CONFIRMADO: forma exacta de la respuesta)."""
        accounts: list[ConnectedAccount] = []
        cursor: str | None = None
        for _ in range(5):
            params: dict[str, Any] = {"limit": "100"}
            if cursor:
                params["cursor"] = cursor
            payload = await self._read_json("GET", "/connected_accounts", params=params)
            items = payload.get("items", payload.get("data", []))
            for raw in items if isinstance(items, list) else []:
                account = _parse_account(raw)
                if account is not None:
                    accounts.append(account)
            next_cursor = payload.get("next_cursor")
            if not isinstance(next_cursor, str) or not next_cursor:
                break
            cursor = next_cursor
        return accounts

    async def search_logs(
        self,
        *,
        tool_slug: str,
        connected_account_id: str,
        since: datetime,
        until: datetime,
    ) -> list[LogEntry]:
        """Registros de ejecución de Composio (``POST /logs/tool_execution``)."""
        body: dict[str, Any] = {
            "limit": 100,
            "cursor": None,
            "time_range": {"from": _epoch_ms(since), "to": _epoch_ms(until)},
            "filters": [
                {"field": "tool_slug", "operator": "==", "value": tool_slug},
                {"field": "connected_account_id", "operator": "==", "value": connected_account_id},
            ],
        }
        entries: list[LogEntry] = []
        for _ in range(3):
            payload = await self._read_json("POST", "/logs/tool_execution", json_body=body)
            logs = payload.get("logs", [])
            for raw in logs if isinstance(logs, list) else []:
                if isinstance(raw, dict) and isinstance(raw.get("id"), str):
                    entries.append(
                        LogEntry(
                            id=raw["id"],
                            timestamp=_parse_time(raw.get("timestamp")),
                            status=str(raw.get("status", "")),
                            tool_slug=tool_slug,
                        )
                    )
            cursor = payload.get("next_cursor")
            if not isinstance(cursor, str) or not cursor:
                break
            body["cursor"] = cursor
        return entries

    async def log_detail(self, log_id: str) -> dict[str, Any]:
        """Detalle de un registro (incluye la respuesta de la herramienta si Composio la guarda)."""
        if not log_id.replace("_", "").replace("-", "").isalnum():
            raise ComposioRejectedError("Identificador de registro no válido.")
        return await self._read_json("GET", f"/logs/tool_execution/{log_id}")

    # ------------------------------------------------------------------ archivos
    async def upload_file(
        self,
        *,
        toolkit_slug: str,
        tool_slug: str,
        filename: str,
        mimetype: str,
        content: bytes,
    ) -> dict[str, str]:
        """Sube un archivo (``/files/upload/request`` + PUT prefirmado) y devuelve su objeto.

        NO CONFIRMADO: el uso de ``key`` como ``s3key`` del objeto de archivo en los argumentos
        (la documentación de la subida no lo describe). Se ajusta en ``tools.file_object``.
        """
        if len(content) > c.MAX_UPLOAD_BYTES or not content:
            raise ComposioRejectedError("El archivo está vacío o supera el tamaño permitido.")
        if self._upload_http_factory is None:
            raise ComposioRejectedError("La subida de archivos no está disponible.")
        md5 = hashlib.md5(content, usedforsecurity=False).hexdigest()
        payload = await self._read_json(
            "POST",
            "/files/upload/request",
            json_body={
                "toolkit_slug": toolkit_slug,
                "tool_slug": tool_slug,
                "filename": filename,
                "mimetype": mimetype,
                "md5": md5,
            },
        )
        key = payload.get("key")
        url = payload.get("new_presigned_url") or payload.get("newPresignedUrl")
        if not isinstance(key, str) or not key or not isinstance(url, str) or not url:
            raise ComposioUnavailableError("Composio no entregó un destino de subida válido.")
        try:
            upload_host = httpx.URL(url).host
        except httpx.InvalidURL:
            upload_host = ""
        if not c.is_allowed_storage_host(upload_host):  # F-09: forma exacta del host
            raise ComposioUnavailableError("Composio entregó un destino de subida no permitido.")
        metadata = payload.get("metadata")
        backend = metadata.get("storage_backend") if isinstance(metadata, dict) else None
        put_headers = {"Content-Type": mimetype}
        if backend == "azure_blob_storage":
            put_headers["x-ms-blob-type"] = "BlockBlob"
        uploader = self._upload_http_factory()
        try:
            # Sin x-api-key: este cliente solo conoce sufijos de almacenamiento y no sigue
            # redirecciones (``max_redirects=0``).
            try:
                response = await uploader.request(
                    "PUT", url, headers=put_headers, content=content, max_bytes=65_536
                )
            except (httpx.HTTPError, BlockedRequestError) as exc:
                raise ComposioUnavailableError("No se pudo subir el archivo.") from exc
        finally:
            await uploader.aclose()
        if response.status_code not in (200, 201, 204):
            raise ComposioUnavailableError("El almacenamiento rechazó la subida del archivo.")
        return file_object(filename, mimetype, key)


def _parse_account(raw: Any) -> ConnectedAccount | None:
    if not isinstance(raw, dict) or not isinstance(raw.get("id"), str):
        return None
    toolkit = raw.get("toolkit")
    slug = toolkit.get("slug") if isinstance(toolkit, dict) else raw.get("toolkit_slug")
    label = raw.get("alias") or raw.get("word_id") or raw.get("user_id") or ""
    user_id = raw.get("user_id")
    return ConnectedAccount(
        id=raw["id"],
        toolkit=str(slug or "").lower(),
        status=str(raw.get("status", "")).upper(),
        label=str(label)[:100],
        user_id=user_id[:200] if isinstance(user_id, str) else "",
    )
