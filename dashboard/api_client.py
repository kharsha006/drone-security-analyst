"""Thin HTTP client. The dashboard never touches the database directly."""
from __future__ import annotations

from typing import Any

import httpx


class ApiError(RuntimeError):
    pass


class ApiClient:
    def __init__(self, base_url: str, timeout: float = 60.0):
        self.http = httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout)

    def _check(self, r: httpx.Response) -> httpx.Response:
        if r.is_error:
            try:
                detail = r.json().get("detail", r.text)
            except ValueError:
                detail = r.text
            raise ApiError(f"{r.status_code}: {detail}")
        return r

    def _req(self, method: str, path: str, **kw) -> httpx.Response:
        try:
            return self._check(self.http.request(method, path, **kw))
        except httpx.HTTPError as exc:
            raise ApiError(f"Cannot reach API at {self.http.base_url}: {exc}") from exc

    def get(self, path: str, **params) -> Any:
        return self._req("GET", path, params={k: v for k, v in params.items() if v not in (None, "")}).json()

    def post(self, path: str, json: dict | None = None, files=None, data=None) -> Any:
        return self._req("POST", path, json=json, files=files, data=data).json()

    def delete(self, path: str) -> Any:
        return self._req("DELETE", path).json()

    def image(self, frame_id: str, annotated: bool = True, max_width: int | None = None) -> bytes:
        params: dict[str, Any] = {"annotated": annotated}
        if max_width is not None:
            params["max_width"] = max_width
        return self._req("GET", f"/api/frames/{frame_id}/image", params=params).content

    def video_thumbnail(self, video_id: str) -> bytes:
        return self._req("GET", f"/api/videos/{video_id}/thumbnail").content

    def video_bytes(self, video_id: str) -> bytes:
        return self._req("GET", f"/api/videos/{video_id}/file").content
