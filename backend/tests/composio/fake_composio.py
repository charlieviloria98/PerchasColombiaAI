"""Servidor falso de Composio (v3.1) y de almacenamiento prefirmado, SIN red real.

Se monta como ``httpx.MockTransport`` debajo de ``SafeHttpClient`` (como
``tests/google/fake_google``): las pruebas ejercitan la lista blanca de hosts, la comprobación
de IP y los topes de ``core/http.py``.
Imita la forma documentada de la API (``successful``/``error``/``log_id``, logs con ``logs`` y
``next_cursor``, ``/files/upload/request``). Todo lo marcado "no confirmado" en la documentación
se concentra aquí, para ajustarlo fácil cuando se pruebe con la cuenta real.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

import httpx

PUBLIC_IP = "104.18.0.1"
PAGE_ID = "100000000000001"
IG_USER = "17841400000000001"
FB_ACCOUNT = "ca_fb_0001"
IG_ACCOUNT = "ca_ig_0001"
API_KEY = "FAKE-composio-clave-de-prueba-0123456789"

FaultKind = Literal[
    "timeout_after",  # la herramienta SE EJECUTA y la respuesta se pierde
    "timeout_before",  # no se ejecuta y la respuesta se pierde
    "status_after",  # se ejecuta y Composio responde con un estado de error (p. ej. 502)
    "status_before",  # no se ejecuta; responde con un estado de error
    "fail200",  # HTTP 200 con successful=false (no se ejecuta)
    "connect_error",  # ni siquiera conecta
    "garbled_after",  # se ejecuta y la respuesta no es JSON
]


@dataclass
class Fault:
    slug: str
    kind: FaultKind
    status: int = 500
    headers: dict[str, str] = field(default_factory=dict)
    error: str = ""
    times: int = 1


@dataclass
class FakeComposio:
    now: Callable[[], datetime] = lambda: datetime.now(UTC)
    requests: list[httpx.Request] = field(default_factory=list)
    executions: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    faults: list[Fault] = field(default_factory=list)
    accounts: list[dict[str, Any]] = field(default_factory=list)
    posts: dict[str, dict[str, Any]] = field(default_factory=dict)
    containers: dict[str, dict[str, Any]] = field(default_factory=dict)
    logs: list[dict[str, Any]] = field(default_factory=list)
    uploads: list[httpx.Request] = field(default_factory=list)
    quota_usage: int = 0
    quota_total: int = 25
    logs_visible: bool = True
    verify_visible: bool = True  # False: GET_POST/GET_MEDIA no devuelven permalink
    accounts_status: int = 200
    presigned_host: str = "perchas-bucket.s3.amazonaws.com"
    presigned_redirect_to: str | None = None
    ig_list_supported: bool = True
    seq: int = 0
    metrics_shape: str = "values"

    def __post_init__(self) -> None:
        if not self.accounts:
            self.accounts = [
                _account(FB_ACCOUNT, "facebook", "ACTIVE"),
                _account(IG_ACCOUNT, "instagram", "ACTIVE"),
                _account("ca_tt_0001", "tiktok", "ACTIVE"),
            ]

    # ------------------------------------------------------------------ utilidades de prueba
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def fault(self, slug: str, kind: FaultKind, **kwargs: Any) -> None:
        self.faults.append(Fault(slug, kind, **kwargs))

    def calls(self, slug: str) -> list[dict[str, Any]]:
        return [args for s, args in self.executions if s == slug]

    def count(self, slug: str) -> int:
        return len(self.calls(slug))

    def composio_requests(self) -> list[httpx.Request]:
        return [r for r in self.requests if r.url.host == "backend.composio.dev"]

    def _next(self, prefix: str) -> str:
        self.seq += 1
        return f"{prefix}{self.seq:04d}"

    # ------------------------------------------------------------------ transporte
    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        host, path = request.url.host, request.url.path
        if host == "backend.composio.dev":
            if request.headers.get("x-api-key") != API_KEY:
                return httpx.Response(401, json={"message": "invalid api key"})
            return self._composio(request, path.removeprefix("/api/v3.1"))
        if host == self.presigned_host or host.endswith(".amazonaws.com"):
            self.uploads.append(request)
            if self.presigned_redirect_to:
                return httpx.Response(307, headers={"location": self.presigned_redirect_to})
            return httpx.Response(200)
        return httpx.Response(404, json={"message": "host inesperado en la prueba"})

    def _composio(self, request: httpx.Request, path: str) -> httpx.Response:
        if request.method == "GET" and path == "/connected_accounts":
            if self.accounts_status != 200:
                return httpx.Response(self.accounts_status, json={"message": "x"})
            return httpx.Response(200, json={"items": self.accounts, "next_cursor": None})
        if request.method == "POST" and path == "/files/upload/request":
            body = json.loads(request.content)
            key = f"uploads/{body['md5'][:8]}"
            url = f"https://{self.presigned_host}/{key}?X-Amz-Signature=firma"
            return httpx.Response(
                200,
                json={
                    "id": "file_1",
                    "key": key,
                    "new_presigned_url": url,
                    "metadata": {"storage_backend": "s3"},
                },
            )
        if request.method == "POST" and path == "/logs/tool_execution":
            return self._search_logs(json.loads(request.content))
        if request.method == "GET" and path.startswith("/logs/tool_execution/"):
            return self._log_detail(path.rsplit("/", 1)[1])
        if request.method == "POST" and path.startswith("/tools/execute/"):
            return self._execute(request, path.rsplit("/", 1)[1])
        return httpx.Response(404, json={"message": "ruta no soportada por el falso"})

    # ------------------------------------------------------------------ ejecución
    def _pop_fault(self, slug: str) -> Fault | None:
        for fault in self.faults:
            if fault.slug == slug and fault.times > 0:
                fault.times -= 1
                return fault
        return None

    def _execute(self, request: httpx.Request, slug: str) -> httpx.Response:
        body = json.loads(request.content)
        args: dict[str, Any] = body["arguments"]
        fault = self._pop_fault(slug)
        if fault is not None and fault.kind == "connect_error":
            raise httpx.ConnectError("sin conexión")
        if fault is not None and fault.kind == "timeout_before":
            raise httpx.ReadTimeout("tiempo agotado")
        if fault is not None and fault.kind == "status_before":
            return httpx.Response(
                fault.status, headers=fault.headers, json={"message": "error", "code": 1}
            )
        if fault is not None and fault.kind == "fail200":
            return httpx.Response(
                200, json={"successful": False, "error": fault.error, "data": {}, "log_id": None}
            )
        self.executions.append((slug, args))
        data = self._run(slug, args, body["connected_account_id"])
        ok = "__error__" not in data
        log_id = self._log(slug, body["connected_account_id"], args, data, ok)
        if fault is not None and fault.kind == "timeout_after":
            raise httpx.ReadTimeout("tiempo agotado")
        if fault is not None and fault.kind == "status_after":
            return httpx.Response(fault.status, headers=fault.headers, json={"message": "error"})
        if fault is not None and fault.kind == "garbled_after":
            return httpx.Response(200, content=b"<html>no es json</html>")
        if not ok:
            return httpx.Response(
                200,
                json={
                    "successful": False,
                    "error": data["__error__"],
                    "data": {},
                    "log_id": log_id,
                },
            )
        return httpx.Response(200, json={"successful": True, "data": data, "log_id": log_id})

    def _log(
        self, slug: str, account: str, args: dict[str, Any], data: dict[str, Any], ok: bool
    ) -> str:
        log_id = self._next("log_")
        self.logs.append(
            {
                "id": log_id,
                "timestamp": self.now().isoformat().replace("+00:00", "Z"),
                "status": "success" if ok else "failed",
                "tool_slug": slug,
                "connected_account_id": account,
                "request": args,
                "response": {"data": data},
            }
        )
        return log_id

    def _search_logs(self, body: dict[str, Any]) -> httpx.Response:
        if not self.logs_visible:
            return httpx.Response(200, json={"logs": [], "next_cursor": None})
        wanted = {f["field"]: f["value"] for f in body.get("filters", [])}
        lo, hi = body["time_range"]["from"], body["time_range"]["to"]
        rows = []
        for entry in self.logs:
            if wanted.get("tool_slug") not in (None, entry["tool_slug"]):
                continue
            if wanted.get("connected_account_id") not in (None, entry["connected_account_id"]):
                continue
            ts = int(
                datetime.fromisoformat(entry["timestamp"].replace("Z", "+00:00")).timestamp() * 1000
            )
            if lo <= ts <= hi:
                rows.append({k: entry[k] for k in ("id", "timestamp", "status")})
        return httpx.Response(200, json={"logs": rows, "next_cursor": None})

    def _log_detail(self, log_id: str) -> httpx.Response:
        for entry in self.logs:
            if entry["id"] == log_id:
                return httpx.Response(
                    200,
                    json={
                        "id": log_id,
                        "status": entry["status"],
                        "data": {"request": entry["request"], "response": entry["response"]},
                    },
                )
        return httpx.Response(404, json={"message": "no existe"})

    # ------------------------------------------------------------------ herramientas
    def _run(self, slug: str, args: dict[str, Any], account: str) -> dict[str, Any]:
        stamp = self.now().isoformat()
        if slug in (
            "FACEBOOK_CREATE_PHOTO_POST",
            "FACEBOOK_CREATE_VIDEO_POST",
            "FACEBOOK_PUBLISH_PAGE_REEL",
        ):
            post_id = f"{args['page_id']}_{self._next('p')}"
            text = args.get("message") or args.get("description") or ""
            self.posts[post_id] = {
                "id": post_id,
                "message": text,
                "created_time": stamp,
                "permalink_url": f"https://www.facebook.com/{post_id}",
            }
            return {"id": post_id.split("_")[1], "post_id": post_id}
        if slug == "FACEBOOK_GET_POST":
            post = self.posts.get(args["post_id"])
            if post is None:
                return {"__error__": "Object does not exist"}
            if not self.verify_visible:
                return {"id": post["id"]}
            return {"id": post["id"], "permalink_url": post["permalink_url"]}
        if slug == "FACEBOOK_GET_PAGE_POSTS":
            return {"data": [dict(p) for p in self.posts.values()]}
        if slug == "FACEBOOK_LIST_MANAGED_PAGES":
            return {"data": [{"id": PAGE_ID, "name": "Perchas Colombia"}]}
        if slug == "FACEBOOK_GET_POST_INSIGHTS":
            return self._insights({"post_media_view": 120, "post_total_media_view_unique": 80})
        if slug == "INSTAGRAM_GET_IG_USER_CONTENT_PUBLISHING_LIMIT":
            return {
                "data": [
                    {"quota_usage": self.quota_usage, "config": {"quota_total": self.quota_total}}
                ]
            }
        if slug == "INSTAGRAM_POST_IG_USER_MEDIA":
            container = self._next("CNT")
            self.containers[container] = {"args": args, "created": stamp, "published": False}
            return {"id": container}
        if slug == "INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH":
            container = self.containers.get(args["creation_id"])
            if container is None:
                return {"__error__": "Media ID is not available (9007)"}
            media_id = self._next("17900")
            container["published"] = True
            self.posts[media_id] = {
                "id": media_id,
                "caption": container["args"].get("caption", ""),
                "timestamp": stamp,
                "permalink": f"https://www.instagram.com/p/{media_id}/",
            }
            return {"id": media_id}
        if slug == "INSTAGRAM_GET_IG_MEDIA":
            post = self.posts.get(args["ig_media_id"])
            if post is None:
                return {"__error__": "Object does not exist"}
            if not self.verify_visible:
                return {"id": post["id"]}
            return {"id": post["id"], "permalink": post["permalink"]}
        if slug == "INSTAGRAM_GET_IG_USER_MEDIA":
            if not self.ig_list_supported:
                return {"__error__": "tool not supported"}
            return {"data": [dict(p) for p in self.posts.values()]}
        if slug == "INSTAGRAM_GET_USER_INFO":
            return {"id": IG_USER, "username": "perchas_colombia"}
        if slug == "INSTAGRAM_GET_IG_MEDIA_INSIGHTS":
            return self._insights(
                {
                    "views": 500,
                    "reach": 300,
                    "saved": 12,
                    "likes": 40,
                    "comments": 5,
                    "shares": 7,
                    "total_interactions": 64,
                }
            )
        return {"__error__": f"herramienta desconocida {slug}"}

    def _insights(self, values: dict[str, int]) -> dict[str, Any]:
        if self.metrics_shape == "total_value":
            return {"data": [{"name": k, "total_value": {"value": v}} for k, v in values.items()]}
        return {
            "data": [
                {"name": k, "period": "lifetime", "values": [{"value": v}]}
                for k, v in values.items()
            ]
        }


def _account(account_id: str, toolkit: str, status: str) -> dict[str, Any]:
    return {
        "id": account_id,
        "status": status,
        "toolkit": {"slug": toolkit},
        "user_id": "perchas-user",
    }
