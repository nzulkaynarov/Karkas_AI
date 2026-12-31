"""Releases: the set of versions the ГИП approved, its files and two releases compared."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pypdf import PdfReader

from karkas_ai.models import ReleaseRequest
from karkas_ai.routes.deps import Deps, _file_response, _principal
from karkas_ai.services import (
    ai_desk,
    album,
    clashes,
    object_plan,
    object_stage,
    purchase,
    release,
)
from karkas_ai.services.base_plan import BasePlanError
from karkas_ai.services.release import ReleaseError

logger = logging.getLogger(__name__)


def register(app: FastAPI, d: Deps) -> None:
    cfg = d.cfg

    def _short(record: dict[str, Any]) -> dict[str, Any]:
        return {
            **{k: v for k, v in record.items() if k != "files"},
            "files": len(record["files"]),
            "broken": release.verify(cfg.repo_root, int(record["number"])),
            "albums": [
                {"key": pkg, "title": release.PACKAGE_TITLES.get(pkg, pkg)}
                for pkg in record["packages"]
            ],
        }

    def _accuracy() -> str:
        try:
            return object_stage.estimate(d.task_ctx()).label
        except Exception:  # the record store or the template is unreadable: it goes without
            logger.exception("Estimate accuracy failed")
            return ""

    def _client_album(number: int) -> Path:
        """The client's album of a release, with the text a person admitted for this release."""
        try:
            words = ai_desk.admitted_answer("album_text", "release", f"выпуск {number}")
        except Exception:  # the record store is unreadable: the album goes without the text
            logger.exception("The admitted text of the album failed")
            words = None
        return album.kept_pdf(
            cfg.repo_root,
            number,
            album.client_name(words),
            lambda: album.client_pdf(cfg.repo_root, number, _accuracy(), words),
        )

    def _album(number: int, name: str) -> tuple[Path, str]:
        """One PDF of the release and the name it is sent under: `client`, or a package's key."""
        if name == "client":
            return _client_album(number), f"Альбом_выпуск_{number}.pdf"
        if name not in release.load(cfg.repo_root, number)["packages"]:
            raise ReleaseError(f"В выпуске {number} нет пакета «{name}».")
        path = album.kept_pdf(
            cfg.repo_root,
            number,
            name,
            lambda: album.contractor_pdf(cfg.repo_root, number, name),
        )
        return path, f"{name}_выпуск_{number}.pdf"

    def _by_link(code: str) -> dict[str, Any]:
        shown = purchase.by_link(cfg.repo_root, code)
        if shown is None:
            raise HTTPException(
                status_code=404,
                detail="По этой ссылке листов нет. Попросите новую у того, кто её дал.",
            )
        return shown

    @app.get("/api/releases/next")
    def api_next_release() -> dict[str, Any]:
        """What a release made now would hold: the versions and the standing clashes."""
        try:
            meets = [c.text for c in clashes.everywhere(cfg.repo_root)]
        except (
            ValueError,
            KeyError,
            StopIteration,
            object_plan.ObjectPlanError,
            BasePlanError,
        ) as exc:
            raise HTTPException(status_code=409, detail=f"Таблицы не считаются: {exc}") from exc
        return {
            "number": len(release.listing(cfg.repo_root)) + 1,
            "packages": release.versions(cfg.repo_root),
            "titles": release.PACKAGE_TITLES,
            "clashes": meets,
        }

    # --- what the client is shown: the latest release, and nothing of the work in progress

    @app.get("/api/shown")
    def api_shown() -> dict[str, Any]:
        found = release.shown(cfg.repo_root)
        if found is None:
            return {"number": None}
        return {**found, "accuracy": _accuracy()}

    @app.get("/api/shown/album")
    def api_shown_album() -> FileResponse:
        found = release.shown(cfg.repo_root)
        if found is None:
            raise HTTPException(status_code=404, detail="Выпуска ещё нет.")
        return _file_response(*_album(int(found["number"]), "client"))

    @app.get("/api/shown/file/{name}")
    def api_shown_file(name: str) -> FileResponse:
        try:
            return _file_response(release.shown_file(cfg.repo_root, name))
        except ReleaseError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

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

    @app.get("/api/releases/{number}/album/{name}")
    def api_release_album(number: int, name: str) -> FileResponse:
        """One PDF of the release: `client` for the client, a package's key for its contractor."""
        try:
            return _file_response(*_album(number, name))
        except ReleaseError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/site/{code}")
    def api_site(code: str) -> dict[str, Any]:
        """What the link of an album handed over opens: no sign-in, this album alone."""
        shown = _by_link(code)
        try:
            path, _ = _album(shown["release"], shown["album"])
        except ReleaseError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {
            **{k: shown[k] for k in ("title", "release", "made_at", "replaced_at")},
            "pages": len(PdfReader(path).pages),
            "sheets": shown["album"] != purchase.CLIENT,
            "url": f"/api/site/{code}/album",
        }

    @app.get("/api/site/{code}/album")
    def api_site_album(code: str) -> FileResponse:
        shown = _by_link(code)
        try:
            path, name = _album(shown["release"], shown["album"])
        except ReleaseError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        purchase.opened(cfg.repo_root, code)
        return _file_response(path, name)

    @app.get("/api/releases/{a}/compare/{b}")
    def api_compare_releases(a: int, b: int) -> dict[str, Any]:
        try:
            return release.compare(cfg.repo_root, a, b)
        except ReleaseError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
