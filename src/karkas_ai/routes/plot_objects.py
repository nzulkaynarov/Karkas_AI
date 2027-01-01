"""«Объекты участка»: each object of the plot comes by a file its author detailed.

A returned file is measured and laid over the plot as a queued job; it waits like any return
of the base, and only the one who leads the object writes it into the model of the plot.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from karkas_ai.models import (
    JobRecord,
    ObjectApplyRequest,
    OwnPortal,
    PlotObject,
    PlotObjectsView,
    PlotScene,
    PlotTarget,
    ReturnChoices,
    ReturnDecision,
    ReturnPart,
    WorkFile,
    WorkReturn,
)
from karkas_ai.routes.deps import BASE_GEOMETRY_CONFIRM_DETAIL, Deps, _file_response, _principal
from karkas_ai.services import own_objects, plot_objects
from karkas_ai.services.plot_objects import PlotObjectError
from scripts.run_dh_engine import resolve_freecad_python


def register(app: FastAPI, d: Deps) -> None:
    cfg = d.cfg
    job_queue = d.job_queue

    def _cad() -> Any:
        return resolve_freecad_python(cfg.freecad_cmd)

    def _decision(value: dict[str, Any] | None) -> ReturnDecision | None:
        return ReturnDecision(by=value["by"], at=value["at"]) if value else None

    def _view(record: dict[str, Any]) -> WorkReturn:
        number, own = record["number"], record["object"]
        choices = plot_objects.choices(record)
        blocked = ""
        if any(not c["ok"] for c in record["checks"]):
            blocked = "Файл не прошёл приём: исправьте выгрузку и верните её снова."
        elif not record.get("applied") and not plot_objects.writes_anything(record):
            blocked = "Файл ничего не меняет: вносить нечего."
        return WorkReturn(
            section="object",
            number=number,
            by=record["by"],
            at=record["at"],
            files=[
                WorkFile(
                    name=name,
                    url=f"/api/objects/returns/{number}/file/{name}",
                    view=name.endswith(".pdf"),
                )
                for name in (own["file"], *own["made"])
            ],
            parts=[ReturnPart(**part) for part in plot_objects.sections(record)],
            choices=ReturnChoices(new=choices["new"], missing=choices["missing"]),
            blocked=blocked,
            applied=_decision(record.get("applied")),
            dismissed=_decision(record.get("dismissed")),
        )

    def _own(name: str) -> OwnPortal | None:
        found = own_objects.of_house(cfg.objects_home, name, but=cfg.repo_root)
        return (
            OwnPortal(**{k: found[k] for k in ("name", "code", "http", "https")}) if found else None
        )

    @app.get("/api/objects", response_model=PlotObjectsView)
    def api_plot_objects() -> PlotObjectsView:
        try:
            found = plot_objects.listing(cfg.repo_root, _cad())
        except PlotObjectError as exc:
            return PlotObjectsView(objects=[], note=str(exc))
        return PlotObjectsView(
            objects=[
                PlotObject(
                    name=o["name"],
                    kind=o["kind"],
                    note=o["note"],
                    since=o["since"],
                    file_at=o["file_at"],
                    files=[
                        WorkFile(
                            name=name,
                            url=f"/api/objects/file/{o['name']}/{name}",
                            view=name.endswith(".pdf"),
                        )
                        for name in o["files"]
                    ],
                    waiting=_view(o["waiting"]) if o["waiting"] else None,
                    own=_own(o["name"]),
                )
                for o in found
            ]
        )

    @app.get("/api/objects/scene", response_model=PlotScene)
    def api_plot_scene() -> PlotScene:
        """The model of the plot as it stands and what to look at in it."""
        base = cfg.base_geometry_dir
        if not (base / "preview.glb").is_file():
            return PlotScene()
        try:
            built = json.loads((base / "scene_inventory.json").read_text(encoding="utf-8"))
            at = str(built.get("built_at", ""))
        except (OSError, ValueError):
            at = ""
        try:
            targets, around = plot_objects.scene(cfg.repo_root, _cad())
        except PlotObjectError:
            targets, around = [], []  # the model turns as a whole: nothing to pick yet
        return PlotScene(
            # the time in the address: a browser keeps the file until it is built anew
            model_url=f"/api/geometry/files/preview.glb?v={quote(at)}",
            built_at=at,
            targets=[PlotTarget(**t) for t in targets],
            around=around,
        )

    @app.get("/api/objects/file/{name}/{file}")
    def api_plot_object_file(name: str, file: str) -> FileResponse:
        try:
            return _file_response(plot_objects.file_of(cfg.repo_root, name, file))
        except PlotObjectError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/objects/returns/{number}/file/{file}")
    def api_plot_object_return_file(number: int, file: str) -> FileResponse:
        try:
            return _file_response(plot_objects.returned_file(cfg.repo_root, number, file))
        except PlotObjectError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/objects/returns", response_model=JobRecord)
    async def api_receive_plot_object(
        request: Request,
        file: Annotated[UploadFile, File()],
        name: Annotated[str, Form()],
    ) -> JobRecord:
        """Measure the object's file and lay it over the plot, as one job; nothing changes."""
        by = _principal(request).name
        content = await file.read()
        try:
            filename = plot_objects.admit(file.filename or "", content)
        except PlotObjectError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        def run(cb: Callable[[int, str], None]) -> dict[str, Any]:
            record = plot_objects.receive(
                cfg.repo_root, _cad(), name, filename, content, by, progress_cb=cb
            )
            return {"number": record["number"]}

        return job_queue.enqueue(
            kind="receive_plot_object",
            title=f"{name}: измерить файл объекта и сравнить с участком",
            resource="cpu",
            fn=run,
        )

    @app.post("/api/objects/returns/{number}/dismiss", response_model=WorkReturn)
    def api_dismiss_plot_object(number: int, request: Request) -> WorkReturn:
        try:
            record = plot_objects.dismiss(cfg.repo_root, number, _principal(request).name)
        except PlotObjectError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return _view(record)

    @app.post("/api/objects/returns/{number}/apply", response_model=JobRecord)
    async def api_apply_plot_object(
        number: int, payload: ObjectApplyRequest, request: Request
    ) -> JobRecord:
        """Write the object's return into the model of the plot and rebuild its views."""
        if not payload.confirm_base_geometry:
            raise HTTPException(status_code=428, detail=BASE_GEOMETRY_CONFIRM_DETAIL)
        by = _principal(request).name

        def run(cb: Callable[[int, str], None]) -> dict[str, Any]:
            result = plot_objects.apply(
                cfg.repo_root,
                cfg.freecad_cmd,
                cfg.blender_cmd,
                number,
                by,
                take=payload.new,
                remove_missing=payload.remove_missing,
                progress_cb=cb,
            )
            return {
                "packages_rebuilt": result["packages_rebuilt"],
                "points_off": result.get("points_off", []),
            }

        return job_queue.enqueue(
            kind="apply_plot_object",
            title="Объект участка: внести в модель участка и пересобрать виды",
            resource="gpu",  # the plot's views are rendered again
            fn=run,
        )
