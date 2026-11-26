"""Servidor falso de Google (Drive v3, Calendar v3, OAuth) para pruebas SIN red real.

Se monta como ``httpx.MockTransport`` debajo de ``SafeHttpClient`` (el único cliente de la app):
así las pruebas ejercitan la lista blanca de hosts, la comprobación de IP y el tope de tamaño de
``core/http.py``. Las respuestas imitan la forma real de la API (paginación con ``nextPageToken``,
``changes.list`` con ``newStartPageToken``, ``files.export``, rangos 206/416 y errores con
``error.errors[0].reason``).
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs

import httpx

FOLDER = "application/vnd.google-apps.folder"
DOC = "application/vnd.google-apps.document"
PUBLIC_IP = "142.250.0.1"


def md5_of(data: bytes) -> str:
    return hashlib.md5(data, usedforsecurity=False).hexdigest()


def error_body(code: int, reason: str, status: str = "") -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": "mensaje interno de Google que NUNCA debe llegar al panel",
            "status": status,
            "errors": [{"reason": reason, "domain": "global"}],
        }
    }


@dataclass
class Rule:
    """Respuesta inyectada: se aplica ``times`` veces a las peticiones que cumplan ``match``."""

    match: Callable[[httpx.Request], bool]
    make: Callable[[httpx.Request], httpx.Response]
    times: int = 1


@dataclass
class FakeGoogle:
    files: dict[str, dict[str, Any]] = field(default_factory=dict)
    content: dict[str, bytes] = field(default_factory=dict)
    exports: dict[str, bytes] = field(default_factory=dict)
    permissions: dict[str, list[dict[str, Any]] | None] = field(default_factory=dict)
    thumbnails: dict[str, bytes] = field(default_factory=dict)
    requests: list[httpx.Request] = field(default_factory=list)
    rules: list[Rule] = field(default_factory=list)
    page_size_cap: int | None = None
    # OAuth
    scope_to_grant: str | None = None
    refresh_token_issued: str | None = "RT-secreto-0001"
    access_counter: int = 0
    invalid_grant: bool = False
    revoke_status: int = 200
    account_permission_id: str = "perm-cuenta-A"
    account_email: str = "dueno@example.com"
    token_posts: list[dict[str, str]] = field(default_factory=list)
    # changes
    start_token: str = "tok-1"
    change_pages: dict[str, dict[str, Any]] = field(default_factory=dict)
    # calendar
    calendars: dict[str, dict[str, Any]] = field(default_factory=dict)
    events: dict[str, dict[str, dict[str, Any]]] = field(default_factory=dict)
    next_id: int = 1

    # ------------------------------------------------------------------ construcción de datos
    def add_folder(self, fid: str, name: str, parent: str) -> None:
        self.files[fid] = {
            "id": fid,
            "name": name,
            "mimeType": FOLDER,
            "parents": [parent],
            "modifiedTime": "2026-01-01T00:00:00.000Z",
        }

    def add_file(
        self,
        fid: str,
        name: str,
        parent: str,
        data: bytes,
        mime: str = "image/jpeg",
        *,
        width: int = 1080,
        height: int = 1080,
        modified: str = "2026-03-01T10:00:00.000Z",
        declared_size: int | None = None,
        md5: str | None = None,
    ) -> None:
        raw: dict[str, Any] = {
            "id": fid,
            "name": name,
            "mimeType": mime,
            "parents": [parent],
            "size": str(len(data) if declared_size is None else declared_size),
            "md5Checksum": md5 or md5_of(data),
            "modifiedTime": modified,
        }
        if mime.startswith("image/"):
            raw["imageMediaMetadata"] = {"width": width, "height": height}
        else:
            raw["videoMediaMetadata"] = {"width": width, "height": height, "durationMillis": "9000"}
        self.files[fid] = raw
        self.content[fid] = data

    def add_doc(self, fid: str, name: str, parent: str, text: str) -> None:
        self.files[fid] = {
            "id": fid,
            "name": name,
            "mimeType": DOC,
            "parents": [parent],
            "modifiedTime": "2026-03-02T10:00:00.000Z",
            "lastModifyingUser": {"displayName": "Dueña", "emailAddress": "duena@example.com"},
        }
        self.exports[fid] = text.encode("utf-8")

    def inject(
        self,
        match: Callable[[httpx.Request], bool],
        response: Callable[[httpx.Request], httpx.Response],
        times: int = 1,
    ) -> None:
        self.rules.append(Rule(match, response, times))

    def calls(self, needle: str, method: str | None = None) -> list[httpx.Request]:
        return [
            r
            for r in self.requests
            if needle in str(r.url) and (method is None or r.method == method)
        ]

    # ------------------------------------------------------------------------------ transporte
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        for rule in list(self.rules):
            if rule.times > 0 and rule.match(request):
                rule.times -= 1
                return rule.make(request)
        host = request.url.host
        path = request.url.path
        if host == "oauth2.googleapis.com":
            return self._oauth(request, path)
        if host == "lh3.googleusercontent.com":
            return self._thumb(request)
        if host == "www.googleapis.com" and path.startswith("/drive/v3/"):
            return self._drive(request, path[len("/drive/v3") :])
        if host == "www.googleapis.com" and path.startswith("/calendar/v3/"):
            return self._calendar(request, path[len("/calendar/v3") :])
        return httpx.Response(404, json=error_body(404, "notFound"))

    # ----------------------------------------------------------------------------------- OAuth
    def _oauth(self, request: httpx.Request, path: str) -> httpx.Response:
        form = {k: v[0] for k, v in parse_qs(request.content.decode("ascii")).items()}
        if path == "/revoke":
            if self.revoke_status == 200:
                return httpx.Response(200, json={})
            return httpx.Response(self.revoke_status, json={"error": "server_error"})
        self.token_posts.append(form)
        if form.get("grant_type") == "refresh_token":
            if self.invalid_grant:
                return httpx.Response(
                    400,
                    json={"error": "invalid_grant", "error_description": "Token has been revoked"},
                )
            self.access_counter += 1
            return httpx.Response(
                200,
                json={
                    "access_token": f"AT-secreto-{self.access_counter:04d}",
                    "expires_in": 3599,
                    "token_type": "Bearer",
                },
            )
        if form.get("grant_type") == "authorization_code":
            if form.get("code") != "codigo-valido":
                return httpx.Response(400, json={"error": "invalid_grant"})
            self.access_counter += 1
            body: dict[str, Any] = {
                "access_token": f"AT-secreto-{self.access_counter:04d}",
                "expires_in": 3599,
                "token_type": "Bearer",
                "scope": self.scope_to_grant or "",
            }
            if self.refresh_token_issued:
                body["refresh_token"] = self.refresh_token_issued
            return httpx.Response(200, json=body)
        return httpx.Response(400, json={"error": "unsupported_grant_type"})

    # ------------------------------------------------------------------------------- miniaturas
    def _thumb(self, request: httpx.Request) -> httpx.Response:
        fid = request.url.path.split("/")[-1].split("=")[0]
        data = self.thumbnails.get(fid)
        if data is None:
            return httpx.Response(404)
        return httpx.Response(200, content=data, headers={"content-type": "text/html"})

    # ------------------------------------------------------------------------------------ Drive
    def _drive(self, request: httpx.Request, path: str) -> httpx.Response:
        if request.headers.get("authorization", "") == "":
            return httpx.Response(401, json=error_body(401, "authError", "UNAUTHENTICATED"))
        if request.method == "GET" and path == "/files":
            return self._list(request)
        if request.method == "POST" and path == "/files":
            return self._create_folder(request)
        if path == "/about":
            return httpx.Response(
                200,
                json={
                    "user": {
                        "permissionId": self.account_permission_id,
                        "emailAddress": self.account_email,
                    }
                },
            )
        if path == "/changes/startPageToken":
            return httpx.Response(200, json={"startPageToken": self.start_token})
        if path == "/changes":
            token = request.url.params.get("pageToken", "")
            page = self.change_pages.get(token)
            if page is None:
                return httpx.Response(400, json=error_body(400, "badRequest"))
            return httpx.Response(200, json=page)
        match = re.fullmatch(r"/files/([^/]+)(/export|/permissions)?", path)
        if not match:
            return httpx.Response(404, json=error_body(404, "notFound"))
        fid, sub = match.group(1), match.group(2)
        if fid != "root" and fid not in self.files:
            return httpx.Response(404, json=error_body(404, "notFound", "NOT_FOUND"))
        if sub == "/export":
            return httpx.Response(
                200, content=self.exports[fid], headers={"content-type": "text/plain"}
            )
        if sub == "/permissions":
            perms = self.permissions.get(fid)
            if perms is None:
                return httpx.Response(403, json=error_body(403, "insufficientFilePermissions"))
            return httpx.Response(200, json={"permissions": perms})
        if request.url.params.get("alt") == "media":
            return self._media(request, fid)
        raw = dict(self.files.get(fid, {"id": "root", "name": "Mi unidad", "mimeType": FOLDER}))
        if fid in self.thumbnails:
            raw["thumbnailLink"] = f"https://lh3.googleusercontent.com/{fid}=s220"
        return httpx.Response(200, json=raw)

    def _media(self, request: httpx.Request, fid: str) -> httpx.Response:
        data = self.content[fid]
        header = request.headers.get("range")
        if not header:
            return httpx.Response(200, content=data)
        match = re.fullmatch(r"bytes=(\d+)-(\d+)", header)
        assert match is not None
        start, end = int(match.group(1)), int(match.group(2))
        if start >= len(data):
            return httpx.Response(416, json=error_body(416, "requestedRangeNotSatisfiable"))
        chunk = data[start : end + 1]
        return httpx.Response(
            206,
            content=chunk,
            headers={"content-range": f"bytes {start}-{start + len(chunk) - 1}/{len(data)}"},
        )

    def _list(self, request: httpx.Request) -> httpx.Response:
        q = request.url.params.get("q", "")
        parent = re.search(r"'([^']+)' in parents", q)
        assert parent is not None, "toda consulta debe llevar 'in parents' (T-21)"
        rows = [
            f
            for f in self.files.values()
            if parent.group(1) in f.get("parents", []) and not f.get("trashed")
        ]
        mime_eq = re.search(r"mimeType = '([^']+)'", q)
        if mime_eq:
            rows = [f for f in rows if f["mimeType"] == mime_eq.group(1)]
        if f"mimeType != '{FOLDER}'" in q:
            rows = [f for f in rows if f["mimeType"] != FOLDER]
        name_eq = re.search(r"name = '((?:[^'\\]|\\.)*)'", q)
        if name_eq:
            wanted = name_eq.group(1).replace("\\'", "'").replace("\\\\", "\\")
            rows = [f for f in rows if f["name"] == wanted]
        rows.sort(key=lambda f: (f["mimeType"] != FOLDER, f["name"]))
        size = int(request.url.params.get("pageSize", "100"))
        if self.page_size_cap:
            size = min(size, self.page_size_cap)
        offset = int(request.url.params.get("pageToken") or 0)
        window = rows[offset : offset + size]
        body: dict[str, Any] = {"files": window}
        if offset + size < len(rows):
            body["nextPageToken"] = str(offset + size)
        return httpx.Response(200, json=body)

    def _create_folder(self, request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        fid = f"carpeta{self.next_id:04d}xx"
        self.next_id += 1
        self.add_folder(fid, payload["name"], payload["parents"][0])
        return httpx.Response(200, json=self.files[fid])

    # ---------------------------------------------------------------------------------- Calendar
    def _calendar(self, request: httpx.Request, path: str) -> httpx.Response:
        if request.method == "POST" and path == "/calendars":
            payload = json.loads(request.content)
            cid = f"cal{self.next_id}@group.calendar.google.com"
            self.next_id += 1
            self.calendars[cid] = payload
            self.events[cid] = {}
            return httpx.Response(200, json={"id": cid, **payload})
        match = re.fullmatch(r"/calendars/([^/]+)(?:/events(?:/([^/]+))?)?", path)
        if not match:
            return httpx.Response(404, json=error_body(404, "notFound"))
        from urllib.parse import unquote

        cid = unquote(match.group(1))
        if cid not in self.calendars:
            return httpx.Response(404, json=error_body(404, "notFound"))
        event_id = match.group(2)
        if "/events" not in path:
            return httpx.Response(200, json={"id": cid})
        store = self.events[cid]
        if request.method == "POST":
            payload = json.loads(request.content)
            if payload["id"] in store:
                return httpx.Response(409, json=error_body(409, "duplicate"))
            store[payload["id"]] = payload
            return httpx.Response(200, json=payload)
        if request.method == "PUT" and event_id:
            store[event_id] = json.loads(request.content)
            return httpx.Response(200, json=store[event_id])
        if request.method == "DELETE" and event_id:
            if event_id not in store:
                return httpx.Response(410, json=error_body(410, "deleted"))
            del store[event_id]
            return httpx.Response(204)
        return httpx.Response(405)
