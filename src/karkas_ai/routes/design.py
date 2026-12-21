"""Karkas Desk API: room views and materials (plan package 2.9)."""

from __future__ import annotations

import asyncio
from collections.abc import Callable

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from starlette.datastructures import UploadFile as StarletteUpload

from karkas_ai.models import (
    DesignMaterials,
    DesignViews,
    TaskDetail,
    TaskViewSlot,
)
from karkas_ai.routes.deps import (
    Deps,
    R,
    _file_response,
    _principal,
)
from karkas_ai.services import (
    room_views,
    task_store,
)


def register(app: FastAPI, d: Deps) -> None:
    cfg = d.cfg
    _task_ctx = d.task_ctx
    _task_call = d.task_call
    _master_scene = d.master_scene

    # --- Design and visualisation (plan package 2.9) ---------------------------------

    def _views_call(fn: Callable[[], R]) -> R:
        try:
            return _task_call(fn)
        except room_views.ViewsError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/tasks/{task_id}/views", response_model=list[TaskViewSlot])
    def api_task_views(task_id: int) -> list[TaskViewSlot]:
        """The views the design assignment needs: what is handed in, and model photos."""
        return room_views.task_slots(_task_ctx(), task_id, _master_scene())

    @app.post("/api/tasks/{task_id}/views", response_model=TaskDetail)
    async def api_submit_task_views(task_id: int, request: Request) -> TaskDetail:
        """Hand in the room views: per view, a new picture (`file:<key>`) or a model photo
        (`photo:<key>`); a view not sent keeps the previous version's picture."""
        form = await request.form()
        uploads: dict[str, tuple[str, bytes]] = {}
        photos: dict[str, str] = {}
        note = ""
        for name, value in form.multi_items():
            # request.form() gives Starlette's UploadFile, not FastAPI's subclass
            if name.startswith("file:") and isinstance(value, StarletteUpload) and value.filename:
                uploads[name[5:]] = (value.filename, await value.read())
            elif name.startswith("photo:") and isinstance(value, str) and value:
                photos[name[6:]] = value
            elif name == "note" and isinstance(value, str):
                note = value
        ctx, principal = _task_ctx(), _principal(request)

        def run() -> TaskDetail:
            return room_views.submit(
                ctx,
                task_id,
                principal,
                _master_scene(),
                repo_root=cfg.repo_root,
                uploads=uploads,
                photos=photos,
                note=note,
            )

        detail: TaskDetail = await asyncio.to_thread(_views_call, run)
        return detail

    @app.get("/api/design/views", response_model=DesignViews)
    def api_design_views(request: Request) -> DesignViews:
        """Views of every room: the team sees all; the client only shown, approved ones."""
        return room_views.board(_task_ctx(), _master_scene(), request.state.principal)

    @app.get("/api/design/views/{key}/image")
    def api_design_view_image(key: str, request: Request, v: int | None = None) -> FileResponse:
        path = _views_call(
            lambda: room_views.image(_task_ctx(), _master_scene(), request.state.principal, key, v)
        )
        return _file_response(path)

    @app.post("/api/design/show", response_model=DesignViews)
    def api_design_show(request: Request) -> DesignViews:
        """Open the approved views to the client, once every room has one."""
        return _views_call(
            lambda: room_views.show(_task_ctx(), _master_scene(), _principal(request))
        )

    @app.post("/api/design/show/close", response_model=DesignViews)
    def api_design_show_close(request: Request) -> DesignViews:
        principal = _principal(request)
        _views_call(lambda: room_views.close_showing(principal))
        return room_views.board(_task_ctx(), _master_scene(), principal)

    @app.get("/api/design/materials", response_model=DesignMaterials)
    def api_design_materials() -> DesignMaterials:
        """Finishes of every room of the model, with areas counted from it."""
        return room_views.materials(_master_scene())

    @app.get("/api/tasks/{task_id}/results/{version}/files/{name}")
    def api_task_result_file(task_id: int, version: int, name: str) -> FileResponse:
        path = _task_call(lambda: task_store.result_file(_task_ctx(), task_id, version, name))
        return _file_response(path)
