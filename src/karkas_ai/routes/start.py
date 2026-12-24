"""The first screen by what a person does, the list to buy and the albums handed over."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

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

    @app.get("/api/start")
    async def api_start(request: Request) -> dict[str, Any]:
        """What this person's work on the object is now: their part, decisions, the purchase."""
        return await run_in_threadpool(start.view, cfg.repo_root, _principal(request))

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
            return purchase.mark(cfg.repo_root, payload.album, payload.release, by)
        except ReleaseError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.delete("/api/handed/{album}/{number}")
    def api_unmark_handed(album: str, number: int) -> list[dict[str, Any]]:
        return purchase.unmark(cfg.repo_root, album, number)
