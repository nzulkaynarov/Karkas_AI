"""Releases: the set of versions the ГИП approved, its files and two releases compared."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from karkas_ai.models import ReleaseRequest
from karkas_ai.routes.deps import Deps, _file_response, _principal
from karkas_ai.services import release
from karkas_ai.services.release import ReleaseError


def register(app: FastAPI, d: Deps) -> None:
    cfg = d.cfg

    def _short(record: dict[str, Any]) -> dict[str, Any]:
        return {**{k: v for k, v in record.items() if k != "files"}, "files": len(record["files"])}

    @app.get("/api/releases")
    def api_releases() -> list[dict[str, Any]]:
        return [_short(r) for r in release.listing(cfg.repo_root)]

    @app.post("/api/releases")
    async def api_make_release(payload: ReleaseRequest, request: Request) -> dict[str, Any]:
        """Freeze the object as it is now; only the one who leads the object does it."""
        by = _principal(request).name
        try:
            return await run_in_threadpool(release.make, cfg.repo_root, by, payload.note)
        except ReleaseError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.get("/api/releases/{number}")
    def api_release(number: int) -> dict[str, Any]:
        try:
            record = release.load(cfg.repo_root, number)
            return {**record, "broken": release.verify(cfg.repo_root, number)}
        except ReleaseError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/releases/{number}/file/{path:path}")
    def api_release_file(number: int, path: str) -> FileResponse:
        try:
            return _file_response(release.file_of(cfg.repo_root, number, path))
        except ReleaseError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/releases/{a}/compare/{b}")
    def api_compare_releases(a: int, b: int) -> dict[str, Any]:
        try:
            return release.compare(cfg.repo_root, a, b)
        except ReleaseError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
