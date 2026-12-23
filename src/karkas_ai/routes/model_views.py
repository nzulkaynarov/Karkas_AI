"""Karkas Desk API: the earlier draft photos, the server's certificate, the editor's door."""

from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse

from karkas_ai.models import FurnishPhoto
from karkas_ai.routes.deps import Deps
from karkas_ai.services import photo_render


def register(app: FastAPI, d: Deps) -> None:
    cfg = d.cfg

    @app.get("/go/pascal/{path:path}", include_in_schema=False)
    def go_pascal(path: str, request: Request) -> RedirectResponse:
        """Back to the Pascal editor after signing in (its gateway is on another port)."""
        if not cfg.pascal_port:
            raise HTTPException(status_code=404, detail="Редактор 3D-модели не настроен.")
        query = f"?{request.url.query}" if request.url.query else ""
        target = f"https://{request.url.hostname}:{cfg.pascal_port}/{path}{query}"
        return RedirectResponse(target, status_code=302)

    @app.get("/karkas-ca.crt", include_in_schema=False)
    def karkas_ca_cert() -> FileResponse:
        """The server's own CA certificate (public): installed once, devices trust its https."""
        ca = cfg.tls_dir / "ca.crt"
        if not cfg.https_port or not ca.is_file():
            raise HTTPException(status_code=404, detail="HTTPS не настроен.")
        return FileResponse(
            ca, media_type="application/x-x509-ca-cert", filename="karkas-desk-ca.crt"
        )

    @app.get("/api/furnish-photos", response_model=list[FurnishPhoto])
    def api_furnish_photos() -> list[FurnishPhoto]:
        return [FurnishPhoto(**p) for p in photo_render.list_photos(cfg.wip_dir)]

    @app.get("/api/furnish-photos/{photo_id}", response_model=FurnishPhoto)
    def api_furnish_photo(photo_id: str) -> FurnishPhoto:
        try:
            return FurnishPhoto(**photo_render.get_photo(cfg.wip_dir, photo_id))
        except photo_render.PhotoError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except photo_render.PhotoNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/furnish-photos/{photo_id}/photo.png")
    def api_furnish_photo_image(photo_id: str) -> FileResponse:
        try:
            return FileResponse(
                photo_render.photo_image(cfg.wip_dir, photo_id), media_type="image/png"
            )
        except photo_render.PhotoError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except photo_render.PhotoNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
