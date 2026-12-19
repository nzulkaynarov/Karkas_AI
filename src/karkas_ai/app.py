"""FastAPI application for Karkas Desk (MVP v0.1)."""

from __future__ import annotations

import html
import json
import shutil
from pathlib import Path
from typing import Annotated

import httpx
from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from karkas_ai.config import Settings, get_settings
from karkas_ai.models import (
    AiApplyResponse,
    AiChatRequest,
    AiChatResponse,
    AiStatusResponse,
    ApprovePackageRequest,
    BomPreviewResponse,
    BomVerifyResponse,
    BuildPackageRequest,
    DatasheetSearchResponse,
    DatasheetSearchResult,
    DomainCode,
    EhSectionResponse,
    FieldVoiceRfcRequest,
    GeometryImportRequest,
    GeometryStatusResponse,
    HealthResponse,
    IntakeFileItem,
    JobRecord,
    MasterBudgetResponse,
    PackageSummary,
    PassportData,
    PassportUpdateRequest,
    QrStatusResponse,
    RebuildJobRequest,
    RevisionDiffResponse,
    RfcItem,
    RoomPlanApplyRequest,
    RoomPlanPuzzleReport,
    UpdateRfcStatusRequest,
    WireVizDiagramItem,
)
from karkas_ai.services.ai_assistant import AiAssistantService
from karkas_ai.services.deliverables_service import (
    PACKAGE_TITLE_MAP,
    approve_package,
    build_package_pdfs,
    get_package_summary,
    get_qr_status,
    list_packages,
    verify_package_bom,
)
from karkas_ai.services.eh_table_service import (
    compute_eh_status_summary,
    list_eh_openings,
    refresh_eh_derived_artifacts,
)
from karkas_ai.services.intake_service import (
    IntakeCategory,
    list_intake_files,
    resolve_intake_file,
    sanitize_filename,
    save_intake_file,
)
from karkas_ai.services.job_queue import JobQueueManager
from karkas_ai.services.passport_service import read_passport, update_passport
from karkas_ai.services.revision_diff_service import (
    get_package_bom_preview,
    get_package_revision_diff,
)
from karkas_ai.services.rfc_service import create_rfc, list_rfcs, update_rfc_status
from karkas_ai.services.roomplan_service import (
    apply_roomplan_scan,
    load_demo_roomplan,
    parse_roomplan_upload,
)
from karkas_ai.services.wireviz_service import is_wireviz_available, list_wireviz_diagrams
from scripts.build_master_budget import build_master_budget
from scripts.import_base_geometry import BaseGeometryLockError, import_base_geometry


def _render_qr_fallback_html(status: QrStatusResponse) -> str:
    """Render a high-contrast mobile HTML fallback page for QR scans."""
    palette = {
        "green": ("#15803d", "#dcfce7", "#14532d"),
        "amber": ("#b45309", "#fef3c7", "#78350f"),
        "red": ("#b91c1c", "#fee2e2", "#7f1d1d"),
    }
    accent, bg, fg = palette[status.traffic_light]
    signoff_block = ""
    if status.signoff:
        signoff_block = (
            f"<p><strong>Утвердил:</strong> {html.escape(status.signoff.approver_name)} "
            f"({html.escape(status.signoff.approver_role)})<br>"
            f"<strong>Дата:</strong> {html.escape(status.signoff.approved_at)}</p>"
        )
    link_block = ""
    if status.latest_pdf_url:
        link_block = (
            f'<a href="{html.escape(status.latest_pdf_url)}" '
            'style="display:inline-block;margin-top:16px;padding:14px 20px;background:#111827;'
            'color:#ffffff;text-decoration:none;border-radius:8px;font-weight:700;">'
            "Открыть актуальный чертёж (PDF)</a>"
        )
    return f"""<!DOCTYPE html>
<html lang="ru">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{html.escape(status.pkg)} {html.escape(status.version)}</title>
</head>
<body style="margin:0;padding:24px;font-family:system-ui,sans-serif;background:{bg};color:{fg};">
  <div style="max-width:520px;margin:0 auto;background:#fff;border:3px solid {accent};
              border-radius:16px;padding:24px;box-shadow:0 10px 25px rgba(0,0,0,.08);">
    <div style="font-size:13px;font-weight:700;letter-spacing:.06em;
                color:{accent};text-transform:uppercase;">
      Karkas AI — Контроль версии чертежа
    </div>
    <h1 style="margin:12px 0 8px;font-size:24px;line-height:1.2;color:{accent};">
      {html.escape(status.headline)}
    </h1>
    <p style="margin:0 0 16px;font-size:16px;color:#1f2937;">{html.escape(status.message)}</p>
    <div style="font-size:14px;color:#374151;background:#f9fafb;padding:12px;border-radius:8px;">
      <div><strong>Пакет:</strong> {html.escape(status.pkg)}</div>
      <div><strong>Версия на листе:</strong> {html.escape(status.version)}</div>
      {signoff_block}
    </div>
    {link_block}
  </div>
</body>
</html>
"""


def create_app(settings: Settings | None = None) -> FastAPI:
    """Construct and configure the Karkas Desk FastAPI application."""
    cfg = settings or get_settings()
    job_queue = JobQueueManager(concurrency=cfg.job_concurrency)
    ai_service = AiAssistantService(cfg=cfg, job_queue=job_queue)

    app = FastAPI(
        title="Karkas Desk API",
        version="0.2.0",
        description="Cycle 2 v0.2 engineering workspace over ISO 19650 repository.",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        return HealthResponse(
            status="ok",
            repo_root=str(cfg.repo_root),
            status_base_url=cfg.status_base_url,
            freecad_available=cfg.freecad_cmd.is_file(),
            blender_available=cfg.blender_cmd.is_file(),
            freecad_cmd=str(cfg.freecad_cmd),
            blender_cmd=str(cfg.blender_cmd),
            wireviz_available=is_wireviz_available(),
            pascal_cli_available=shutil.which("npx") is not None,
            ai_provider=ai_service.get_status().provider,
            active_jobs=job_queue.active_count(),
        )

    @app.get("/api/passport", response_model=PassportData)
    def api_get_passport() -> PassportData:
        return read_passport(cfg.master_context_dir)

    @app.put("/api/passport", response_model=PassportData)
    def api_update_passport(payload: PassportUpdateRequest) -> PassportData:
        return update_passport(cfg.master_context_dir, payload)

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
            return save_intake_file(cfg.master_context_dir, category, file.filename, content)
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
        return FileResponse(path, filename=path.name)

    @app.get("/api/geometry", response_model=GeometryStatusResponse)
    def api_get_geometry() -> GeometryStatusResponse:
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
        return GeometryStatusResponse(
            imported=fcstd.is_file() or report is not None,
            locked=fcstd.is_file(),
            report=report,
            views_urls=views_urls,
            preview_glb_url=preview_glb,
            preview_eh_glb_url=preview_eh_glb,
        )

    @app.post("/api/geometry/import", response_model=GeometryStatusResponse)
    def api_import_geometry(payload: GeometryImportRequest) -> GeometryStatusResponse:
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

        return api_get_geometry()

    @app.get("/api/geometry/eh-section", response_model=EhSectionResponse)
    def api_get_eh_section() -> EhSectionResponse:
        section_path = cfg.wip_dir / "D02_Electrical_Automation" / "eh_section_1200.json"
        if section_path.is_file():
            data = json.loads(section_path.read_text(encoding="utf-8"))
        else:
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
        return FileResponse(candidate, media_type="image/svg+xml", filename=candidate.name)

    @app.get("/api/jobs", response_model=list[JobRecord])
    def api_list_jobs() -> list[JobRecord]:
        return job_queue.list_jobs()

    @app.get("/api/jobs/{job_id}", response_model=JobRecord)
    def api_get_job(job_id: str) -> JobRecord:
        job = job_queue.get_job(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Job not found.")
        return job

    @app.post("/api/jobs/rebuild", response_model=JobRecord)
    async def api_enqueue_rebuild(payload: RebuildJobRequest) -> JobRecord:
        packages_only = payload.target == "packages_only"
        title = (
            "Пересчёт PKG_01_Electrical"
            if packages_only
            else "Полная пересборка EH (IFC + 3D + PKG_04 + PKG_01)"
        )
        return job_queue.enqueue(
            kind="rebuild_pkg01" if packages_only else "rebuild_eh",
            title=title,
            fn=lambda cb: refresh_eh_derived_artifacts(
                repo_root=cfg.repo_root,
                freecad_cmd=cfg.freecad_cmd,
                blender_cmd=cfg.blender_cmd,
                status_base_url=cfg.status_base_url,
                packages_only=packages_only,
                progress_cb=cb,
            ),
        )

    @app.get("/api/ai/status", response_model=AiStatusResponse)
    def api_ai_status() -> AiStatusResponse:
        return ai_service.get_status()

    @app.post("/api/ai/chat", response_model=AiChatResponse)
    async def api_ai_chat(payload: AiChatRequest) -> AiChatResponse:
        return await ai_service.chat(payload)

    @app.post("/api/ai/proposals/{proposal_id}/apply", response_model=AiApplyResponse)
    async def api_ai_apply_proposal(proposal_id: str) -> AiApplyResponse:
        try:
            return ai_service.apply_proposal(proposal_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/lidar/upload", response_model=RoomPlanPuzzleReport)
    async def api_lidar_upload(
        file: Annotated[UploadFile, File()],
        room_num: Annotated[int | None, Form()] = None,
    ) -> RoomPlanPuzzleReport:
        if not file.filename:
            raise HTTPException(status_code=400, detail="Filename is required.")
        content = await file.read()
        try:
            return parse_roomplan_upload(
                filename=file.filename,
                content=content,
                room_num=room_num,
                repo_root=cfg.repo_root,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/lidar/demo", response_model=RoomPlanPuzzleReport)
    def api_lidar_demo() -> RoomPlanPuzzleReport:
        try:
            return load_demo_roomplan(cfg.repo_root)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/lidar/scans/{scan_id}/apply", response_model=JobRecord)
    async def api_lidar_apply(
        scan_id: str,
        payload: RoomPlanApplyRequest | None = None,
    ) -> JobRecord:
        selected = payload.selected_elements if payload else None
        try:
            diffs = apply_roomplan_scan(scan_id, selected, cfg.repo_root)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return job_queue.enqueue(
            kind="rebuild_eh_lidar",
            title=f"Пересборка EH по LiDAR ({scan_id}, правок: {len(diffs)})",
            fn=lambda cb: refresh_eh_derived_artifacts(
                repo_root=cfg.repo_root,
                freecad_cmd=cfg.freecad_cmd,
                blender_cmd=cfg.blender_cmd,
                status_base_url=cfg.status_base_url,
                packages_only=False,
                progress_cb=cb,
            ),
        )

    @app.get("/api/packages/{pkg}/bom-preview", response_model=BomPreviewResponse)
    def api_bom_preview(pkg: str) -> BomPreviewResponse:
        try:
            return get_package_bom_preview(cfg.deliverables_dir, pkg)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/packages/{pkg}/revisions-diff", response_model=RevisionDiffResponse)
    def api_revisions_diff(pkg: str) -> RevisionDiffResponse:
        try:
            return get_package_revision_diff(cfg.deliverables_dir, cfg.archive_dir, pkg)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/webhooks/field-voice-rfc", response_model=RfcItem)
    def api_field_voice_rfc(payload: FieldVoiceRfcRequest) -> RfcItem:
        affected = payload.affected_domains or [payload.origin_domain]
        short = payload.transcript.strip()
        title = f"[Голос с объекта] {short[:64]}{'…' if len(short) > 64 else ''}"
        return create_rfc(
            wip_dir=cfg.wip_dir,
            title=title,
            description=short,
            origin_domain=payload.origin_domain,
            affected_domains=affected,
            red_zone=payload.red_zone,
            author=payload.author,
        )

    @app.get("/api/datasheets/search", response_model=DatasheetSearchResponse)
    async def api_search_datasheets(
        q: Annotated[str, Query(min_length=0)] = "",
    ) -> DatasheetSearchResponse:
        query = q.strip()
        if cfg.paperless_url and cfg.paperless_token and query:
            try:
                async with httpx.AsyncClient(timeout=8.0) as client:
                    resp = await client.get(
                        f"{cfg.paperless_url.rstrip('/')}/api/documents/",
                        params={"query": query},
                        headers={"Authorization": f"Token {cfg.paperless_token}"},
                    )
                    resp.raise_for_status()
                    data = resp.json()
                    results = [
                        DatasheetSearchResult(
                            source="paperless",
                            title=str(doc.get("title") or doc.get("original_file_name") or "PDF"),
                            path_or_url=f"{cfg.paperless_url.rstrip('/')}/documents/{doc['id']}/details",
                            snippet=str(doc.get("content") or "")[:240],
                            score=1.0,
                        )
                        for doc in data.get("results", [])[:15]
                    ]
                    return DatasheetSearchResponse(
                        query=query, backend="paperless", results=results
                    )
            except Exception:
                pass

        # Local fallback over equipment_datasheets/ and verified facts/
        search_roots = [
            cfg.master_context_dir / "equipment_datasheets",
            cfg.master_context_dir / "inputs_measurements" / "facts",
        ]
        terms = [t for t in query.lower().split() if len(t) >= 2]
        found: list[DatasheetSearchResult] = []
        for root in search_roots:
            if not root.is_dir():
                continue
            for item in sorted(root.iterdir()):
                if not item.is_file() or item.name == ".gitkeep":
                    continue
                if item.suffix.lower() in {".md", ".txt", ".json", ".csv"}:
                    text = item.read_text(encoding="utf-8", errors="ignore")
                else:
                    text = item.name
                hay = f"{item.name}\n{text}".lower()
                if not terms:
                    score = 0.5
                    snippet = text.strip().replace("\n", " ")[:180]
                else:
                    hits = sum(hay.count(t) for t in terms)
                    if hits == 0:
                        continue
                    score = float(hits)
                    pos = next((hay.find(t) for t in terms if hay.find(t) >= 0), 0)
                    snippet = text[max(0, pos - 60) : pos + 160].replace("\n", " ").strip()
                rel = str(item.relative_to(cfg.repo_root))
                found.append(
                    DatasheetSearchResult(
                        source="local",
                        title=item.name,
                        path_or_url=rel,
                        snippet=snippet or item.name,
                        score=score,
                    )
                )
        found.sort(key=lambda r: r.score, reverse=True)
        return DatasheetSearchResponse(query=query, backend="local", results=found[:20])

    @app.get("/api/geometry/files/{subpath:path}")
    def api_get_geometry_file(subpath: str) -> FileResponse:
        base_dir = cfg.base_geometry_dir.resolve()
        candidate = (base_dir / subpath).resolve()
        try:
            candidate.relative_to(base_dir)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid geometry file path.") from exc
        if not candidate.is_file():
            raise HTTPException(status_code=404, detail="Geometry file not found.")
        return FileResponse(candidate, filename=candidate.name)

    @app.get("/api/packages", response_model=list[PackageSummary])
    def api_list_packages() -> list[PackageSummary]:
        return list_packages(
            deliverables_dir=cfg.deliverables_dir,
            archive_dir=cfg.archive_dir,
            master_context_dir=cfg.master_context_dir,
            status_base_url=cfg.status_base_url,
        )

    @app.get("/api/packages/{pkg}", response_model=PackageSummary)
    def api_get_package(pkg: str) -> PackageSummary:
        try:
            return get_package_summary(
                deliverables_dir=cfg.deliverables_dir,
                archive_dir=cfg.archive_dir,
                master_context_dir=cfg.master_context_dir,
                status_base_url=cfg.status_base_url,
                pkg=pkg,
            )
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/packages/{pkg}/upload", response_model=PackageSummary)
    async def api_upload_package_file(
        pkg: str,
        file: Annotated[UploadFile, File()],
    ) -> PackageSummary:
        if pkg not in PACKAGE_TITLE_MAP:
            raise HTTPException(status_code=404, detail=f"Unknown package: {pkg}")
        if not file.filename:
            raise HTTPException(status_code=400, detail="Filename is required.")
        try:
            safe_name = sanitize_filename(file.filename)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        ext = Path(safe_name).suffix.lower()
        if ext not in {".pdf", ".xlsx", ".dxf", ".drawio", ".svg"}:
            raise HTTPException(status_code=400, detail=f"Unsupported deliverable extension: {ext}")

        pkg_dir = cfg.deliverables_dir / pkg
        pkg_dir.mkdir(parents=True, exist_ok=True)
        (pkg_dir / safe_name).write_bytes(await file.read())
        return get_package_summary(
            deliverables_dir=cfg.deliverables_dir,
            archive_dir=cfg.archive_dir,
            master_context_dir=cfg.master_context_dir,
            status_base_url=cfg.status_base_url,
            pkg=pkg,
        )

    @app.post("/api/packages/{pkg}/verify-bom", response_model=BomVerifyResponse)
    def api_verify_bom(pkg: str) -> BomVerifyResponse:
        try:
            return verify_package_bom(cfg.deliverables_dir, pkg)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/packages/{pkg}/build", response_model=PackageSummary)
    def api_build_package(pkg: str, payload: BuildPackageRequest) -> PackageSummary:
        try:
            return build_package_pdfs(
                deliverables_dir=cfg.deliverables_dir,
                archive_dir=cfg.archive_dir,
                master_context_dir=cfg.master_context_dir,
                status_base_url=cfg.status_base_url,
                pkg=pkg,
                version=payload.version,
                approved=payload.approved,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/packages/{pkg}/approve", response_model=PackageSummary)
    def api_approve_package(pkg: str, payload: ApprovePackageRequest) -> PackageSummary:
        try:
            return approve_package(
                deliverables_dir=cfg.deliverables_dir,
                archive_dir=cfg.archive_dir,
                master_context_dir=cfg.master_context_dir,
                status_base_url=cfg.status_base_url,
                pkg=pkg,
                payload=payload,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/budget", response_model=MasterBudgetResponse)
    def api_get_budget() -> MasterBudgetResponse:
        summary_path = cfg.repo_root / "04_BUDGET_AND_PROCUREMENT" / "budget_summary.json"
        if summary_path.is_file():
            try:
                raw = json.loads(summary_path.read_text(encoding="utf-8"))
                return MasterBudgetResponse.model_validate(raw)
            except (OSError, ValueError):
                pass
        return MasterBudgetResponse.model_validate(build_master_budget(cfg.repo_root))

    @app.get("/api/budget/xlsx")
    def api_download_budget_xlsx() -> FileResponse:
        xlsx_path = cfg.repo_root / "04_BUDGET_AND_PROCUREMENT" / "Master_Budget_KRK001.xlsx"
        if not xlsx_path.is_file():
            build_master_budget(cfg.repo_root)
        if not xlsx_path.is_file():
            raise HTTPException(status_code=404, detail="Master budget workbook not found.")
        return FileResponse(xlsx_path, filename=xlsx_path.name)

    @app.get("/api/packages/{pkg}/files/{filename}")
    def api_download_package_file(pkg: str, filename: str) -> FileResponse:
        if pkg not in PACKAGE_TITLE_MAP:
            raise HTTPException(status_code=404, detail=f"Unknown package: {pkg}")
        try:
            safe_name = sanitize_filename(filename)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        pkg_dir = (cfg.deliverables_dir / pkg).resolve()
        candidate = (pkg_dir / safe_name).resolve()
        if candidate.parent != pkg_dir or not candidate.is_file():
            raise HTTPException(status_code=404, detail="Package file not found.")
        return FileResponse(candidate, filename=candidate.name)

    @app.get("/api/rfcs", response_model=list[RfcItem])
    def api_list_rfcs() -> list[RfcItem]:
        return list_rfcs(cfg.wip_dir)

    @app.post("/api/rfcs", response_model=RfcItem)
    async def api_create_rfc(
        title: Annotated[str, Form()],
        description: Annotated[str, Form()],
        origin_domain: Annotated[DomainCode, Form()],
        affected_domains: Annotated[str, Form()],
        author: Annotated[str, Form()],
        red_zone: Annotated[bool, Form()] = False,
        photo: Annotated[UploadFile | None, File()] = None,
    ) -> RfcItem:
        try:
            parsed_domains: list[DomainCode] = json.loads(affected_domains)
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail="affected_domains must be a JSON array of domain IDs.",
            ) from exc

        photo_bytes = await photo.read() if photo and photo.filename else None
        photo_name = photo.filename if photo and photo.filename else None
        try:
            return create_rfc(
                wip_dir=cfg.wip_dir,
                title=title,
                description=description,
                origin_domain=origin_domain,
                affected_domains=parsed_domains,
                red_zone=red_zone,
                author=author,
                photo_filename=photo_name,
                photo_bytes=photo_bytes,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.patch("/api/rfcs/{rfc_id}", response_model=RfcItem)
    def api_update_rfc(rfc_id: str, payload: UpdateRfcStatusRequest) -> RfcItem:
        try:
            return update_rfc_status(cfg.wip_dir, rfc_id, payload.status)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/rfcs/attachments/{filename}")
    def api_get_rfc_attachment(filename: str) -> FileResponse:
        try:
            safe_name = sanitize_filename(filename)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        att_dir = (cfg.wip_dir / "rfc_attachments").resolve()
        candidate = (att_dir / safe_name).resolve()
        if candidate.parent != att_dir or not candidate.is_file():
            raise HTTPException(status_code=404, detail="Attachment not found.")
        return FileResponse(candidate, filename=candidate.name)

    @app.get("/api/status/{pkg}/{version}", response_model=QrStatusResponse)
    def api_qr_status(pkg: str, version: str) -> QrStatusResponse:
        return get_qr_status(
            deliverables_dir=cfg.deliverables_dir,
            master_context_dir=cfg.master_context_dir,
            pkg=pkg,
            version=version,
        )

    @app.get("/status/{pkg}/{version}", response_model=None)
    def qr_status_page(pkg: str, version: str) -> FileResponse | HTMLResponse:
        dist_index = cfg.web_dist_dir / "index.html"
        if dist_index.is_file():
            return FileResponse(dist_index)
        status = get_qr_status(
            deliverables_dir=cfg.deliverables_dir,
            master_context_dir=cfg.master_context_dir,
            pkg=pkg,
            version=version,
        )
        return HTMLResponse(content=_render_qr_fallback_html(status))

    web_dist = cfg.web_dist_dir
    assets_dir = web_dist / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}", response_model=None)
    def spa_fallback(full_path: str) -> FileResponse | HTMLResponse:
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API endpoint not found.")
        dist_dir = cfg.web_dist_dir.resolve()
        if full_path:
            candidate = (dist_dir / full_path).resolve()
            try:
                candidate.relative_to(dist_dir)
                if candidate.is_file():
                    return FileResponse(candidate)
            except ValueError:
                pass
        dist_index = dist_dir / "index.html"
        if dist_index.is_file():
            return FileResponse(dist_index)
        return HTMLResponse(
            content=(
                "<html><body style='font-family:sans-serif;padding:32px;'>"
                "<h1>Karkas Desk API</h1>"
                "<p>Frontend bundle not built yet. Run <code>pnpm --dir web build</code>.</p>"
                "</body></html>"
            )
        )

    return app


app = create_app()
