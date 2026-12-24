"""The first screen by what a person does, the list to buy and the albums handed over."""

from __future__ import annotations

import io
from typing import Any
from urllib.parse import quote

import qrcode
from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response

from karkas_ai.models import HandedRequest
from karkas_ai.routes.deps import Deps, _principal
from karkas_ai.services import purchase, start
from karkas_ai.services.release import ReleaseError

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def register(app: FastAPI, d: Deps) -> None:
    cfg = d.cfg

    def _addressed(albums: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """A link is given out with the address people open the portal at (one setting)."""
        for album in albums:
            if album.get("link"):
                album["link"]["url"] = cfg.portal_url.rstrip("/") + album["link"]["path"]
        return albums

    @app.get("/api/start")
    async def api_start(request: Request) -> dict[str, Any]:
        """What this person's work on the object is now: their part, decisions, the purchase."""
        view = await run_in_threadpool(start.view, cfg.repo_root, _principal(request))
        _addressed((view.get("purchase") or {}).get("handed") or [])
        return view

    @app.get("/api/purchase/xlsx")
    def api_purchase_xlsx() -> Response:
        try:
            data, number = purchase.xlsx(cfg.repo_root)
        except ReleaseError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        name = quote(f"Закупка_выпуск_{number}.xlsx")
        return Response(
            data,
            media_type=XLSX,
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{name}"},
        )

    @app.post("/api/handed")
    def api_mark_handed(payload: HandedRequest, request: Request) -> list[dict[str, Any]]:
        """This album of this release was handed over; the releases themselves are not touched."""
        by = _principal(request).name
        try:
            return _addressed(purchase.mark(cfg.repo_root, payload.album, payload.release, by))
        except ReleaseError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.delete("/api/handed/{album}/{number}")
    def api_unmark_handed(album: str, number: int) -> list[dict[str, Any]]:
        return _addressed(purchase.unmark(cfg.repo_root, album, number))

    @app.post("/api/handed/{album}/link")
    def api_renew_link(album: str) -> list[dict[str, Any]]:
        """Another link for the album; the earlier one opens nothing from now on."""
        try:
            return _addressed(purchase.renew_link(cfg.repo_root, album))
        except ReleaseError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.get("/api/handed/{album}/code")
    def api_link_code(album: str) -> Response:
        """The album's link as a code for a phone's camera."""
        albums = _addressed(purchase.handed(cfg.repo_root))
        link = next((a["link"] for a in albums if a["key"] == album and a["link"]), None)
        if link is None:
            raise HTTPException(status_code=404, detail="У этого альбома нет ссылки.")
        picture = io.BytesIO()
        qrcode.make(link["url"], box_size=8, border=2).save(picture)  # PNG by default
        return Response(picture.getvalue(), media_type="image/png")
