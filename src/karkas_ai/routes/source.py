"""Karkas Desk API: source data: passport, object class, intake, geometry, WireViz."""

from __future__ import annotations

import json
from typing import Annotated, Any

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from starlette.concurrency import run_in_threadpool

from karkas_ai.models import (
    BaseReturnView,
    EhSectionResponse,
    GeometryImportRequest,
    GeometryStatusResponse,
    IntakeFileItem,
    ObjectClassRequest,
    ObjectClassView,
    PassportData,
    PassportUpdateRequest,
    PassportValuesRequest,
    WireVizDiagramItem,
)
from karkas_ai.routes.deps import (
    Deps,
    _file_response,
    _principal,
)
from karkas_ai.services import (
    base_plan,
    base_return,
    object_class,
    object_stage,
    passport_service,
)
from karkas_ai.services.datasheet_rag_service import (
    invalidate_datasheet_cache,
)
from karkas_ai.services.eh_table_service import (
    compute_eh_status_summary,
    list_eh_openings,
)
from karkas_ai.services.intake_service import (
    IntakeCategory,
    list_intake_files,
    resolve_intake_file,
    sanitize_filename,
    save_intake_file,
)
from karkas_ai.services.passport_service import passport_pdf, read_passport, update_passport
from karkas_ai.services.site_freshness import stale_site_artifacts
from karkas_ai.services.wireviz_service import list_wireviz_diagrams
from scripts.import_base_geometry import BaseGeometryLockError, import_base_geometry
from scripts.run_dh_engine import resolve_freecad_python


def register(app: FastAPI, d: Deps) -> None:
    cfg = d.cfg
    _task_ctx = d.task_ctx

    @app.get("/api/passport", response_model=PassportData)
    def api_get_passport() -> PassportData:
        return read_passport(cfg.master_context_dir)

    def _first_stage() -> bool:
        ctx = _task_ctx()
        return object_stage.current(ctx) == ctx.template.stage_keys()[0]

    @app.get("/api/object/class", response_model=ObjectClassView)
    def api_object_class(request: Request) -> ObjectClassView:
        principal = _principal(request)
        return object_class.view(
            cfg.repo_root, can_change=principal.role == "gip" and _first_stage()
        )

    @app.put("/api/object/class", response_model=ObjectClassView)
    def api_confirm_object_class(payload: ObjectClassRequest) -> ObjectClassView:
        """The one who leads the object confirms the class the calculation proposed."""
        try:
            object_class.confirm(
                cfg.repo_root, payload.object_class.strip(), first_stage=_first_stage()
            )
        except object_class.ObjectClassError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return object_class.view(cfg.repo_root, can_change=_first_stage())

    @app.get("/api/passport/document")
    def api_passport_document() -> Response:
        """The passport as one readable sheet (a part of the stage package)."""
        data = passport_pdf(cfg.master_context_dir)
        return Response(
            content=data,
            media_type="application/pdf",
            headers={"Content-Disposition": "inline; filename*=UTF-8''passport.pdf"},
        )

    @app.put("/api/passport", response_model=PassportData)
    def api_update_passport(
        payload: PassportValuesRequest | PassportUpdateRequest, request: Request
    ) -> PassportData:
        """Save the passport by fields (`values`); the earlier form's body still saves."""
        if isinstance(payload, PassportUpdateRequest):
            return update_passport(cfg.master_context_dir, payload)
        values = {key: entry.model_dump() for key, entry in payload.values.items()}
        try:
            return passport_service.write(cfg.master_context_dir, values, _principal(request).name)
        except passport_service.PassportError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/api/intake/files", response_model=list[IntakeFileItem])
    def api_list_intake_files() -> list[IntakeFileItem]:
        return list_intake_files(cfg.master_context_dir)

    @app.post("/api/intake/upload", response_model=IntakeFileItem)
    async def api_upload_intake_file(
        category: Annotated[IntakeCategory, Form()],
        file: Annotated[UploadFile, File()],
    ) -> IntakeFileItem:
        if not file.filename:
            raise HTTPException(status_code=400, detail="Filename is required.")
        content = await file.read()
        try:
            item = save_intake_file(cfg.master_context_dir, category, file.filename, content)
            if category == "equipment_datasheets":
                invalidate_datasheet_cache(cfg)
            return item
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/intake/download/{category}/{filename}")
    def api_download_intake_file(category: IntakeCategory, filename: str) -> FileResponse:
        try:
            path = resolve_intake_file(cfg.master_context_dir, category, filename)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return _file_response(path)

    @app.get("/api/geometry", response_model=GeometryStatusResponse)
    def api_get_geometry(request: Request) -> GeometryStatusResponse:
        base_dir = cfg.base_geometry_dir
        fcstd = base_dir / "base_shell.FCStd"
        report_path = base_dir / "geometry_report.json"
        report = None
        if report_path.is_file():
            try:
                report = json.loads(report_path.read_text(encoding="utf-8"))
            except ValueError:
                report = None

        views_urls = {
            name.rsplit(".", 1)[0]: f"/api/geometry/files/views/{name}"
            for name in ("front.png", "top.png", "side.png", "iso.png", "cut_eh.jpg", "plan_e1.png")
            if (base_dir / "views" / name).is_file()
        }
        preview_glb = (
            "/api/geometry/files/preview.glb" if (base_dir / "preview.glb").is_file() else None
        )
        preview_eh_glb = (
            "/api/geometry/files/preview_eh.glb"
            if (base_dir / "preview_eh.glb").is_file()
            else None
        )
        if not _principal(request).has_role("foreman"):
            # the client is shown a release, not the work in progress: no links they cannot open
            views_urls, preview_glb, preview_eh_glb = {}, None, None
        return GeometryStatusResponse(
            imported=fcstd.is_file() or report is not None,
            locked=fcstd.is_file(),
            report=report,
            views_urls=views_urls,
            preview_glb_url=preview_glb,
            preview_eh_glb_url=preview_eh_glb,
            stale_artifacts=stale_site_artifacts(cfg.repo_root),
            house_file="".join(base_plan.file_names(cfg.repo_root)),
        )

    @app.post("/api/geometry/import", response_model=GeometryStatusResponse)
    def api_import_geometry(
        payload: GeometryImportRequest, request: Request
    ) -> GeometryStatusResponse:
        try:
            source_path = resolve_intake_file(
                cfg.master_context_dir,
                "inputs_measurements",
                payload.filename,
            )
        except (ValueError, FileNotFoundError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        try:
            import_base_geometry(
                input_path=source_path,
                base_dir=cfg.base_geometry_dir,
                archive_root=cfg.archive_dir,
                freecad_cmd=cfg.freecad_cmd,
                blender_cmd=cfg.blender_cmd,
                force=payload.force,
            )
        except BaseGeometryLockError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except (ValueError, FileNotFoundError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

        return api_get_geometry(request)

    def _base_return_view(record: dict[str, Any]) -> BaseReturnView:
        return BaseReturnView(
            **record,
            base_current=base_return.is_current(cfg.repo_root, record),
            file_url=f"/api/base/returns/{record['number']}/file",
        )

    @app.get("/api/base/returns", response_model=list[BaseReturnView])
    def api_base_returns() -> list[BaseReturnView]:
        """Base files people returned from their editors, the latest first."""
        return [_base_return_view(r) for r in base_return.listing(cfg.repo_root)]

    @app.post("/api/base/returns", response_model=BaseReturnView)
    async def api_accept_base_return(
        request: Request, file: Annotated[UploadFile, File()]
    ) -> BaseReturnView:
        """Keep a returned base file and say how it differs; the base is not changed."""
        if not file.filename:
            raise HTTPException(status_code=400, detail="Нужен файл IFC.")
        content = await file.read()
        try:
            record = await run_in_threadpool(
                base_return.accept,
                cfg.repo_root,
                resolve_freecad_python(cfg.freecad_cmd),
                file.filename,
                content,
                _principal(request).name,
            )
        except base_return.BaseReturnError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return _base_return_view(record)

    @app.get("/api/base/returns/{number}", response_model=BaseReturnView)
    def api_base_return(number: int) -> BaseReturnView:
        try:
            return _base_return_view(base_return.load(cfg.repo_root, number))
        except base_return.BaseReturnError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/base/returns/{number}/file")
    def api_base_return_file(number: int) -> FileResponse:
        try:
            return _file_response(base_return.file_of(cfg.repo_root, number))
        except base_return.BaseReturnError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/geometry/eh-section", response_model=EhSectionResponse)
    def api_get_eh_section() -> EhSectionResponse:
        section_path = cfg.wip_dir / "D02_Electrical_Automation" / "eh_section_1200.json"
        if section_path.is_file():
            data = json.loads(section_path.read_text(encoding="utf-8"))
        else:
            try:  # a house that came as its author's file: the plan of the house itself
                data = base_plan.as_section(base_plan.load(cfg.repo_root))
            except base_plan.BasePlanError:
                data = {
                    "bounds_mm": [0, 0, 13000, 10300],
                    "wall_polys": [],
                    "openings": [],
                    "rooms": [],
                }
        return EhSectionResponse(
            bounds_mm=data.get("bounds_mm", [0, 0, 13000, 10300]),
            wall_polys=data.get("wall_polys", []),
            openings=data.get("openings", []),
            passages=data.get("passages", []),
            captions=data.get("captions", []),
            rooms=data.get("rooms", []),
            opening_records=list_eh_openings(cfg.repo_root),
            status_summary=compute_eh_status_summary(cfg.repo_root),
        )

    @app.get("/api/wireviz", response_model=list[WireVizDiagramItem])
    def api_list_wireviz() -> list[WireVizDiagramItem]:
        return [WireVizDiagramItem.model_validate(x) for x in list_wireviz_diagrams(cfg.wip_dir)]

    @app.get("/api/wireviz/{stem}.svg")
    def api_get_wireviz_svg(stem: str) -> FileResponse:
        try:
            safe_stem = sanitize_filename(stem)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        d02_dir = (cfg.wip_dir / "D02_Electrical_Automation").resolve()
        candidate = (d02_dir / f"{safe_stem}.svg").resolve()
        if candidate.parent != d02_dir or not candidate.is_file():
            raise HTTPException(status_code=404, detail="WireViz SVG not found.")
        return _file_response(candidate, generated_svg=True)
