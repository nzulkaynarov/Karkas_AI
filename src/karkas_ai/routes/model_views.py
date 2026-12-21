"""Karkas Desk API: takeoff, photos and own models of the Pascal project."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, RedirectResponse, Response

from karkas_ai.models import (
    FurnishPhoto,
    JobRecord,
    PascalModel,
    PascalPhotoRequest,
    PascalPhotoView,
    PascalPlace,
)
from karkas_ai.routes.deps import (
    Deps,
    _principal,
)
from karkas_ai.services import (
    furnish_takeoff,
    pascal_models,
    pascal_scene,
    photo_render,
)
from karkas_ai.services.pascal_mcp import PascalMcp, PascalMcpError


def register(app: FastAPI, d: Deps) -> None:
    cfg = d.cfg
    job_queue = d.job_queue
    _master_scene = d.master_scene
    _photo_view = d.photo_view
    _queue_photo = d.queue_photo

    @app.get("/api/pascal/takeoff")
    def api_pascal_takeoff() -> dict[str, Any]:
        """Takeoff of the master Pascal project by trade (computed on the server)."""
        return {
            "project": cfg.pascal_project,
            **furnish_takeoff.compute_takeoff(cfg.repo_root, _master_scene()),
        }

    @app.get("/api/pascal/takeoff.xlsx")
    def api_pascal_takeoff_xlsx() -> Response:
        takeoff = furnish_takeoff.compute_takeoff(cfg.repo_root, _master_scene())
        body = furnish_takeoff.takeoff_workbook(
            takeoff, variant=cfg.pascal_project, saved_at=datetime.now(UTC).isoformat()
        )
        return Response(
            content=body,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": f'attachment; filename="takeoff_{cfg.pascal_project}.xlsx"'
            },
        )

    @app.get("/api/pascal/views", response_model=list[PascalPhotoView])
    def api_pascal_views() -> list[PascalPhotoView]:
        """Views of the master project to photograph: the plot, the house, each room."""
        return [
            PascalPhotoView(id=v["id"], label=v["label"])
            for v in pascal_scene.photo_views(_master_scene())
        ]

    @app.post("/api/pascal/photos", response_model=JobRecord, status_code=202)
    async def api_pascal_photo(payload: PascalPhotoRequest, request: Request) -> JobRecord:
        """Queue a photo of the master project from one of its views."""
        who = _principal(request).name
        view = await asyncio.to_thread(_photo_view, payload.view)
        return _queue_photo(view, payload.quality, who)

    @app.get("/api/pascal/places", response_model=list[PascalPlace])
    def api_pascal_places() -> list[PascalPlace]:
        """Where an own model may go: each room of the model, or the plot beside the house."""
        zones = [
            n
            for n in _master_scene()["nodes"].values()
            if n.get("type") == "zone" and len(n.get("polygon") or []) >= 3
        ]
        rooms = sorted(zones, key=lambda n: str(n.get("name") or ""))
        return [
            *(PascalPlace(id=n["id"], label=str(n.get("name") or "Помещение")) for n in rooms),
            PascalPlace(id=pascal_models.OUTSIDE, label="Участок, у южной стены дома"),
        ]

    @app.get("/api/pascal/models", response_model=list[PascalModel])
    async def api_pascal_models() -> list[PascalModel]:
        """Own models of the master project, newest first, with whether each is still there."""
        try:
            present: set[str] | None = pascal_models.in_scene(
                await asyncio.to_thread(_master_scene)
            )
        except HTTPException:
            present = None
        return [
            PascalModel(
                **r,
                in_scene=None if present is None or r["status"] != "placed" else r["id"] in present,
            )
            for r in pascal_models.list_models(cfg.wip_dir)
        ]

    @app.post("/api/pascal/models", response_model=PascalModel, status_code=202)
    async def api_pascal_model_upload(
        request: Request,
        file: Annotated[UploadFile, File()],
        place: Annotated[str, Form()],
        units: Annotated[str, Form()] = "m",
        name: Annotated[str, Form()] = "",
    ) -> PascalModel:
        """Upload an own 3D model (ГИП): Blender prepares it, then it goes into the room."""
        scene = await asyncio.to_thread(_master_scene)
        try:
            pascal_models.placement(scene, place)
            record = pascal_models.create_model(
                cfg.wip_dir,
                data=await file.read(),
                filename=file.filename or "model",
                name=name,
                units=units,
                place=place,
                uploaded_by=_principal(request).name,
                max_bytes=cfg.pascal_model_max_mb * 1024 * 1024,
            )
        except pascal_models.ModelError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        model_id = record["id"]

        def run(progress: Callable[[int, str], None]) -> dict[str, Any]:
            try:
                progress(10, "Подготовка модели на сервере")
                pascal_models.prepare_model(
                    cfg.wip_dir,
                    model_id,
                    blender_cmd=cfg.blender_cmd,
                    script=cfg.repo_root / "scripts" / "prepare_pascal_model.py",
                    max_triangles=cfg.pascal_model_max_triangles,
                    timeout_s=cfg.pascal_model_timeout_s,
                )
                progress(70, "Модель добавляется в проект")
                graph = pascal_scene.fetch_scene(cfg.pascal_upstream, cfg.pascal_project)
                with PascalMcp() as pascal:
                    return pascal_models.place_model(
                        cfg.wip_dir,
                        model_id,
                        project=cfg.pascal_project,
                        graph=graph,
                        pascal=pascal,
                    )
            except (pascal_models.ModelError, pascal_scene.PascalSceneError, PascalMcpError) as exc:
                pascal_models.fail(cfg.wip_dir, model_id, str(exc))
                raise

        job = job_queue.enqueue(kind="pascal_model", title=f"Своя модель: {record['name']}", fn=run)
        return PascalModel(**record, job_id=job.id)

    @app.get("/api/pascal/models/{model_id}/model.glb")
    def api_pascal_model_file(model_id: str) -> FileResponse:
        """The prepared model (GLB, metres, Y up), as it went into the project."""
        try:
            path = pascal_models.model_glb(cfg.wip_dir, model_id)
            record = pascal_models.get_model(cfg.wip_dir, model_id)
        except pascal_models.ModelError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except pascal_models.ModelNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        stem = re.sub(r"[^\w.-]+", "_", Path(record["filename"]).stem, flags=re.ASCII) or "model"
        return FileResponse(path, media_type="model/gltf-binary", filename=f"{stem}.glb")

    @app.delete("/api/pascal/models/{model_id}", status_code=204)
    async def api_pascal_model_delete(model_id: str) -> Response:
        """Take an own model out of the project and delete its files (ГИП)."""
        graph = await asyncio.to_thread(_master_scene)

        def remove() -> None:
            with PascalMcp() as pascal:
                pascal_models.remove_model(
                    cfg.wip_dir, model_id, project=cfg.pascal_project, graph=graph, pascal=pascal
                )

        try:
            await asyncio.to_thread(remove)
        except pascal_models.ModelError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except pascal_models.ModelNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except PascalMcpError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return Response(status_code=204)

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
