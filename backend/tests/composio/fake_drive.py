"""Drive falso con subida reanudable y ``appProperties`` (extiende ``tests/google/fake_google``)."""

from __future__ import annotations

import json
import re
from typing import Any

import httpx

from tests.google.fake_google import FakeGoogle


class FakeDrive(FakeGoogle):
    """``FakeGoogle`` + subida reanudable + consulta por appProperties."""

    def __init__(self) -> None:
        super().__init__()
        self.pending: dict[str, dict[str, Any]] = {}
        self.uploads_done: list[str] = []
        self.upload_seq = 0
        self.upload_status = 200

    def handle(self, request: httpx.Request) -> httpx.Response:
        host, path = request.url.host, request.url.path
        if host == "www.googleapis.com" and path == "/upload/drive/v3/files":
            self.requests.append(request)
            return self._upload(request)
        if (
            host == "www.googleapis.com"
            and path.startswith("/drive/v3/files/")
            and request.method == "PATCH"
        ):
            self.requests.append(request)
            fid = path.rsplit("/", 1)[-1]
            if fid not in self.files:
                return httpx.Response(404, json={"error": {"code": 404}})
            self.files[fid].update(json.loads(request.content))
            return httpx.Response(200, json={"id": fid})
        response = super().handle(request)
        if (
            host == "www.googleapis.com"
            and path == "/drive/v3/files"
            and request.method == "GET"
            and "appProperties has" in request.url.params.get("q", "")
        ):
            return self._filter_app_properties(request, response)
        return response

    def _filter_app_properties(
        self, request: httpx.Request, response: httpx.Response
    ) -> httpx.Response:
        q = request.url.params.get("q", "")
        wanted = dict(re.findall(r"key='([^']+)' and value='([^']+)'", q))
        files = [
            f
            for f in json.loads(response.content).get("files", [])
            if all((f.get("appProperties") or {}).get(k) == v for k, v in wanted.items())
        ]
        return httpx.Response(200, json={"files": files})

    def _upload(self, request: httpx.Request) -> httpx.Response:
        if not request.headers.get("authorization"):
            return httpx.Response(401, json={"error": {"code": 401, "errors": [{"reason": "x"}]}})
        if request.method == "POST":
            if self.upload_status != 200:
                return httpx.Response(self.upload_status, json={"error": {"code": 500}})
            self.upload_seq += 1
            upload_id = f"up{self.upload_seq}"
            self.pending[upload_id] = json.loads(request.content)
            location = f"https://www.googleapis.com/upload/drive/v3/files?upload_id={upload_id}"
            return httpx.Response(200, headers={"location": location}, json={})
        upload_id = request.url.params.get("upload_id", "")
        meta = self.pending.pop(upload_id, None)
        if meta is None:
            return httpx.Response(404, json={"error": {"code": 404}})
        fid = f"subida{self.next_id:04d}x"
        self.next_id += 1
        self.files[fid] = {
            "id": fid,
            "name": meta["name"],
            "mimeType": meta["mimeType"],
            "parents": meta["parents"],
            "appProperties": meta.get("appProperties", {}),
            "size": str(len(request.content)),
            "modifiedTime": "2026-11-26T15:00:00.000Z",
        }
        self.content[fid] = request.content
        self.uploads_done.append(fid)
        return httpx.Response(200, json={"id": fid})
