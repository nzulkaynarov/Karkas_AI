"""FastAPI application for Karkas Desk (Cycle 2 v0.2)."""

from __future__ import annotations

import html
import json
import logging
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from karkas_ai.config import Settings, get_settings
from karkas_ai.models import (
    ActivityItem,
    AiApplyRequest,
    AiApplyResponse,
    AiChatRequest,
    AiChatResponse,
    AiStatusResponse,
    ApprovePackageRequest,
    AssistantProposalDraft,
    AuthMeResponse,
    BomPreviewResponse,
    BomVerifyResponse,
    BuildPackageRequest,
    CreateProposalRequest,
    DatasheetSearchResponse,
    DomainCode,
    EhSectionResponse,
    FieldVoiceRfcRequest,
    FurnishingIndex,
    FurnishingSaveRequest,
    FurnishingVariant,
    FurnishingVariantSummary,
    FurnishPhoto,
    FurnishView,
    FurnishViewSettings,
    GeometryImportRequest,
    GeometryStatusResponse,
    HealthResponse,
    IntakeFileItem,
    IssueDetail,
    IssueLocation,
    IssueParty,
    IssueSummary,
    JobRecord,
    LoginRequest,
    MasterBudgetResponse,
    PackageSummary,
    PascalAccess,
    PassportData,
    PassportUpdateRequest,
    ProposalDecisionRequest,
    QrStatusResponse,
    RebuildJobRequest,
    RevisionDiffResponse,
    RfcItem,
    RoomPlanApplyRequest,
    RoomPlanPuzzleReport,
    UpdateIssueRequest,
    UpdateRfcStatusRequest,
    VisualRenderItem,
    WireVizDiagramItem,
)
from karkas_ai.services import (
    furnish_base,
    furnish_takeoff,
    furnish_views,
    furnishing_service,
    issue_store,
    photo_render,
)
from karkas_ai.services.activity_service import list_activity
from karkas_ai.services.ai_assistant import AiAssistantService, BaseGeometryConfirmationRequired
from karkas_ai.services.assistant_drafts import draft_from_issue_text
from karkas_ai.services.auth import (
    ROLE_LABELS,
    SESSION_COOKIE,
    AuthConfigError,
    Principal,
    lookup_token,
    parse_tokens,
    required_role,
)
from karkas_ai.services.datasheet_rag_service import (
    invalidate_datasheet_cache,
    search_datasheets_hybrid,
)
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
from karkas_ai.services.proposal_service import (
    ProposalDraftError,
    apply_opening_proposal,
    draft_opening_proposal,
)
from karkas_ai.services.revision_diff_service import (
    get_package_bom_preview,
    get_package_revision_diff,
)
from karkas_ai.services.rfc_service import create_rfc, list_rfcs, update_rfc_status
from karkas_ai.services.roomplan_service import (
    apply_roomplan_scan,
    dismiss_scan,
    list_scans,
    load_demo_roomplan,
    mark_scan_applied,
    parse_roomplan_upload,
)
from karkas_ai.services.site_freshness import stale_site_artifacts
from karkas_ai.services.wireviz_service import is_wireviz_available, list_wireviz_diagrams
from scripts.build_master_budget import build_master_budget
from scripts.import_base_geometry import BaseGeometryLockError, import_base_geometry

logger = logging.getLogger(__name__)

BASE_GEOMETRY_CONFIRM_DETAIL = (
    "Base Geometry Lock: действие перезаписывает 01_BASE_GEOMETRY/dream_home.ifc. "
    "Нужно явное подтверждение ГИПа (confirm_base_geometry=true)."
)
SESSION_MAX_AGE_S = 30 * 24 * 3600


def _principal(request: Request) -> Principal:
    """Return the authenticated principal attached by the auth middleware."""
    principal = getattr(request.state, "principal", None)
    if principal is None:
        raise HTTPException(status_code=401, detail="Требуется вход в Karkas Desk.")
    return principal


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


# Files a browser shows itself open in place (the drawing preview embeds the PDF: served as an
# attachment, Safari downloads it on every visit); spreadsheets, archives, CAD files download.
# SVG may carry scripts, so only our own generated SVG (WireViz) opens in place.
_INLINE_SUFFIXES = {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".txt"}


def _file_response(path: Path, *, generated_svg: bool = False) -> FileResponse:
    suffix = path.suffix.lower()
    inline = suffix in _INLINE_SUFFIXES or (generated_svg and suffix == ".svg")
    return FileResponse(
        path,
        filename=path.name,
        content_disposition_type="inline" if inline else "attachment",
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    """Construct and configure the Karkas Desk FastAPI application."""
    cfg = settings or get_settings()
    job_queue = JobQueueManager(concurrency=cfg.job_concurrency)
    try:
        interrupted = issue_store.fail_interrupted_proposals(cfg.wip_dir)
        if interrupted:
            logger.warning("Marked %d interrupted proposal rebuild(s) as failed", interrupted)
    except Exception:  # noqa: BLE001 - startup must not fail on the issue store
        logger.exception("Could not check interrupted proposal rebuilds")
    ai_service = AiAssistantService(cfg=cfg, job_queue=job_queue)

    app = FastAPI(
        title="Karkas Desk API",
        version="0.2.0",
        description="Cycle 2 v0.2 engineering workspace over ISO 19650 repository.",
    )
    auth_enabled = not cfg.auth_disabled
    try:
        tokens = parse_tokens(cfg.auth_tokens)
    except AuthConfigError:
        logger.exception("Invalid KARKAS_AUTH_TOKENS; all protected routes will return 401")
        tokens = {}
    if auth_enabled and not tokens:
        logger.error("Auth is enabled but KARKAS_AUTH_TOKENS is empty: protected API is locked")
    if not auth_enabled:
        logger.warning("KARKAS_AUTH_DISABLED=true: every request is treated as ГИП (dev only)")
    local_principal = Principal(name="Локальный режим (без авторизации)", role="gip")

    def _resolve_principal(request: Request) -> Principal | None:
        if not auth_enabled:
            return local_principal
        header = request.headers.get("authorization", "")
        bearer = header[7:].strip() if header.lower().startswith("bearer ") else None
        return lookup_token(tokens, bearer) or lookup_token(
            tokens, request.cookies.get(SESSION_COOKIE)
        )

    @app.middleware("http")
    async def auth_middleware(request: Request, call_next):  # type: ignore[no-untyped-def]
        principal = _resolve_principal(request)
        request.state.principal = principal
        needed = required_role(request.method, request.url.path)
        if needed is not None:
            if principal is None:
                return JSONResponse(
                    status_code=401, content={"detail": "Требуется вход в Karkas Desk."}
                )
            if not principal.has_role(needed):
                return JSONResponse(
                    status_code=403,
                    content={"detail": f"Недостаточно прав: нужна роль «{ROLE_LABELS[needed]}»."},
                )
        return await call_next(request)

    @app.post("/api/auth/login", response_model=AuthMeResponse)
    def api_login(payload: LoginRequest, response: Response) -> AuthMeResponse:
        if not auth_enabled:
            return AuthMeResponse(
                name=local_principal.name,
                role=local_principal.role,
                role_label=ROLE_LABELS[local_principal.role],
                auth_enabled=False,
            )
        principal = lookup_token(tokens, payload.token.strip())
        if principal is None:
            raise HTTPException(status_code=401, detail="Неверный токен доступа.")
        response.set_cookie(
            SESSION_COOKIE,
            payload.token.strip(),
            max_age=SESSION_MAX_AGE_S,
            httponly=True,
            samesite="strict",
            path="/",
        )
        return AuthMeResponse(
            name=principal.name, role=principal.role, role_label=ROLE_LABELS[principal.role]
        )

    @app.post("/api/auth/logout")
    def api_logout(response: Response) -> dict[str, bool]:
        response.delete_cookie(SESSION_COOKIE, path="/")
        return {"ok": True}

    @app.get("/api/auth/me", response_model=AuthMeResponse)
    def api_me(request: Request) -> AuthMeResponse:
        principal = _principal(request)
        return AuthMeResponse(
            name=principal.name,
            role=principal.role,
            role_label=ROLE_LABELS[principal.role],
            auth_enabled=auth_enabled,
        )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health", response_model=HealthResponse)
    def health(request: Request) -> HealthResponse:
        anonymous = getattr(request.state, "principal", None) is None
        return HealthResponse(
            status="ok",
            repo_root="" if anonymous else str(cfg.repo_root),
            status_base_url=cfg.status_base_url,
            freecad_available=cfg.freecad_cmd.is_file(),
            blender_available=cfg.blender_cmd.is_file(),
            freecad_cmd="" if anonymous else str(cfg.freecad_cmd),
            blender_cmd="" if anonymous else str(cfg.blender_cmd),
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
            stale_artifacts=stale_site_artifacts(cfg.repo_root),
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
            passages=data.get("passages", []),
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
        if not packages_only and not payload.confirm_base_geometry:
            raise HTTPException(status_code=428, detail=BASE_GEOMETRY_CONFIRM_DETAIL)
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
    async def api_ai_chat(payload: AiChatRequest, request: Request) -> AiChatResponse:
        return await ai_service.chat(payload, user=_principal(request).name)

    @app.post("/api/ai/proposals/{proposal_id}/apply", response_model=AiApplyResponse)
    async def api_ai_apply_proposal(
        proposal_id: str, payload: AiApplyRequest | None = None
    ) -> AiApplyResponse:
        confirm = payload.confirm_base_geometry if payload else False
        try:
            return ai_service.apply_proposal(proposal_id, confirm_base_geometry=confirm)
        except BaseGeometryConfirmationRequired as exc:
            raise HTTPException(status_code=428, detail=str(exc)) from exc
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
        if not (payload and payload.confirm_base_geometry):
            raise HTTPException(status_code=428, detail=BASE_GEOMETRY_CONFIRM_DETAIL)
        try:
            diffs = apply_roomplan_scan(scan_id, selected, cfg.repo_root)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return job_queue.enqueue(
            kind="rebuild_eh_lidar",
            title=f"Пересборка EH по LiDAR ({scan_id}, правок: {len(diffs)})",
            fn=lambda cb: _rebuild_then_mark_applied(scan_id, cb),
        )

    def _rebuild_then_mark_applied(scan_id: str, cb: Callable[[int, str], None]) -> dict[str, Any]:
        result = refresh_eh_derived_artifacts(
            repo_root=cfg.repo_root,
            freecad_cmd=cfg.freecad_cmd,
            blender_cmd=cfg.blender_cmd,
            status_base_url=cfg.status_base_url,
            packages_only=False,
            progress_cb=cb,
            bump_versions=True,
        )
        mark_scan_applied(scan_id, cfg.repo_root)
        return result

    @app.post("/api/lidar/scans/{scan_id}/dismiss", response_model=RoomPlanPuzzleReport)
    def api_lidar_dismiss(scan_id: str) -> RoomPlanPuzzleReport:
        try:
            return dismiss_scan(scan_id, cfg.repo_root)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/lidar/scans", response_model=list[RoomPlanPuzzleReport])
    def api_lidar_scans() -> list[RoomPlanPuzzleReport]:
        return list_scans(cfg.repo_root)

    @app.get("/api/activity", response_model=list[ActivityItem])
    def api_activity() -> list[ActivityItem]:
        return list_activity(
            repo_root=cfg.repo_root,
            base_dir=cfg.base_geometry_dir,
            wip_dir=cfg.wip_dir,
            deliverables_dir=cfg.deliverables_dir,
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

    @app.get("/api/visuals", response_model=list[VisualRenderItem])
    def api_list_visuals() -> list[VisualRenderItem]:
        d05_dir = cfg.wip_dir / "D05_Visuals_Landscape"
        renders_dir = d05_dir / "renders"
        manifest_path = d05_dir / "visuals_manifest.json"
        if not manifest_path.is_file():
            return []
        try:
            raw = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        items: list[VisualRenderItem] = []
        for entry in raw:
            fname = str(entry.get("filename") or "")
            fpath = renders_dir / fname
            if not fname or not fpath.is_file():
                continue
            items.append(
                VisualRenderItem(
                    id=str(entry.get("id") or fname),
                    filename=fname,
                    title=str(entry.get("title") or fname),
                    subtitle=str(entry.get("subtitle") or ""),
                    resolution=str(entry.get("resolution") or "1920x1080"),
                    size_bytes=fpath.stat().st_size,
                    image_url=f"/api/visuals/files/{fname}",
                )
            )
        return items

    @app.get("/api/visuals/files/{filename}")
    def api_get_visual_file(filename: str) -> FileResponse:
        try:
            safe_name = sanitize_filename(filename)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        renders_dir = (cfg.wip_dir / "D05_Visuals_Landscape" / "renders").resolve()
        candidate = (renders_dir / safe_name).resolve()
        if candidate.parent != renders_dir or not candidate.is_file():
            raise HTTPException(status_code=404, detail="Visual render not found.")
        return _file_response(candidate)

    @app.get("/api/datasheets/search", response_model=DatasheetSearchResponse)
    async def api_search_datasheets(
        q: Annotated[str, Query(min_length=0)] = "",
    ) -> DatasheetSearchResponse:
        return await search_datasheets_hybrid(cfg, q)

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
        return _file_response(candidate)

    @app.get("/api/pascal", response_model=PascalAccess)
    def api_pascal(request: Request) -> PascalAccess:
        """Where the stock Pascal editor (ГИП) or the project's viewer (others) answers."""
        principal: Principal | None = request.state.principal
        project = cfg.pascal_project
        return PascalAccess(
            available=bool(cfg.pascal_port and cfg.https_port),
            port=cfg.pascal_port,
            project=project,
            can_edit=principal is not None and principal.role == "gip",
            editor_path=f"/project/{project}",
            viewer_path=f"/embed/{project}",
            portal_https_port=cfg.https_port,
        )

    @app.get("/go/pascal/{path:path}", include_in_schema=False)
    def go_pascal(path: str, request: Request) -> RedirectResponse:
        """Back to the Pascal editor after signing in (its gateway is on another port)."""
        if not cfg.pascal_port:
            raise HTTPException(status_code=404, detail="Редактор Pascal не настроен.")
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

    @app.get("/api/furnish-base")
    def api_furnish_base() -> Response:
        """The furnish scene for the current models (built on the server, gzipped JSON)."""
        try:
            packed = furnish_base.ensure_furnish_base(cfg.repo_root, cfg.node_cmd)
        except (furnish_base.FurnishBaseError, subprocess.TimeoutExpired) as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return Response(
            content=packed.read_bytes(),
            media_type="application/json",
            headers={"Content-Encoding": "gzip", "Cache-Control": "no-store"},
        )

    @app.get("/api/furnish-probe")
    def api_furnish_probe() -> FileResponse:
        """Trial scene: EH built by Pascal's own commands from the measurement table.

        A draft for comparing with the current scene (`/furnish?probe=1`, view only): Pascal's
        `author_scene` run on the payload of `scripts/eh_table_to_pascal.py`; kept outside Git.
        """
        probe = cfg.wip_dir / "D01_Architecture_Layout" / "furnishing" / "probe" / "scene.json"
        if not probe.is_file():
            raise HTTPException(status_code=404, detail="Пробная сцена ещё не собрана.")
        return FileResponse(
            probe, media_type="application/json", headers={"Cache-Control": "no-store"}
        )

    def _variant_or_404(slug: str) -> dict[str, Any]:
        try:
            return furnishing_service.get_variant(cfg.wip_dir, cfg.base_geometry_dir, slug)
        except furnishing_service.FurnishingError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except furnishing_service.FurnishingNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/furnishing/{slug}/takeoff")
    def api_furnishing_takeoff(slug: str) -> dict[str, Any]:
        """Engineering takeoff of a saved variant, by trade (computed on the server)."""
        data = _variant_or_404(slug)
        takeoff = furnish_takeoff.compute_takeoff(cfg.repo_root, data["scene"])
        return {"variant": data["name"], "saved_at": data["saved_at"], **takeoff}

    @app.get("/api/furnishing/{slug}/takeoff.xlsx")
    def api_furnishing_takeoff_xlsx(slug: str) -> Response:
        data = _variant_or_404(slug)
        takeoff = furnish_takeoff.compute_takeoff(cfg.repo_root, data["scene"])
        body = furnish_takeoff.takeoff_workbook(
            takeoff, variant=data["name"], saved_at=data["saved_at"]
        )
        return Response(
            content=body,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="takeoff_{slug}.xlsx"'},
        )

    @app.get("/api/furnishing", response_model=FurnishingIndex)
    def api_furnishing_index() -> FurnishingIndex:
        return FurnishingIndex(
            base_ifc_sha256=furnishing_service.base_model_hash(cfg.base_geometry_dir),
            assets_mirror=(cfg.pascal_assets_dir / "manifest.json").is_file(),
            secure_url=cfg.secure_url,
            https_port=cfg.https_port,
            variants=[
                FurnishingVariantSummary(**v)
                for v in furnishing_service.list_variants(cfg.wip_dir, cfg.base_geometry_dir)
            ],
        )

    @app.get("/api/furnishing/{slug}", response_model=FurnishingVariant)
    def api_furnishing_get(slug: str) -> FurnishingVariant:
        try:
            data = furnishing_service.get_variant(cfg.wip_dir, cfg.base_geometry_dir, slug)
        except furnishing_service.FurnishingError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except furnishing_service.FurnishingNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return FurnishingVariant(**data)

    @app.put("/api/furnishing/{slug}", response_model=FurnishingVariantSummary)
    def api_furnishing_save(
        slug: str, payload: FurnishingSaveRequest, request: Request
    ) -> FurnishingVariantSummary:
        """Save a furnishing variant (a draft in 02_WORK_IN_PROGRESS; never the base model)."""
        try:
            summary = furnishing_service.save_variant(
                cfg.wip_dir,
                cfg.base_geometry_dir,
                slug,
                name=payload.name,
                scene=payload.scene,
                saved_by=_principal(request).name,
            )
        except furnishing_service.FurnishingError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return FurnishingVariantSummary(**summary)

    @app.get("/api/furnish-photos", response_model=list[FurnishPhoto])
    def api_furnish_photos() -> list[FurnishPhoto]:
        return [FurnishPhoto(**p) for p in photo_render.list_photos(cfg.wip_dir)]

    @app.post("/api/furnish-photos", response_model=FurnishPhoto, status_code=202)
    async def api_furnish_photo_request(
        request: Request,
        scene: Annotated[UploadFile, File()],
        camera: Annotated[str, Form()],
        quality: Annotated[str, Form()] = "fast",
        variant: Annotated[str, Form()] = "main",
    ) -> FurnishPhoto:
        """Queue a Blender photo of the scene as the furnish page shows it (a D05 draft)."""
        try:
            camera_data = json.loads(camera)
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=400, detail="Камера: неверный JSON.") from exc
        if not isinstance(camera_data, dict):
            raise HTTPException(status_code=400, detail="Камера: нужен объект.")
        try:
            record = photo_render.create_photo(
                cfg.wip_dir,
                scene_glb=await scene.read(),
                camera=camera_data,
                quality=quality,
                variant=variant,
                requested_by=_principal(request).name,
                max_scene_bytes=cfg.photo_max_scene_mb * 1024 * 1024,
            )
        except photo_render.PhotoError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        photo_id = record["id"]
        job = job_queue.enqueue(
            kind="furnish_photo",
            title=f"Фото сцены «Обставить» ({photo_id})",
            fn=lambda cb: photo_render.render_photo(
                cfg.wip_dir,
                photo_id,
                blender_cmd=cfg.blender_cmd,
                script=cfg.repo_root / "scripts" / "render_furnish_photo.py",
                timeout_s=cfg.photo_render_timeout_s,
                progress=cb,
            ),
        )
        return FurnishPhoto(**record, job_id=job.id)

    @app.get("/api/furnish-views", response_model=list[FurnishView])
    def api_furnish_views() -> list[FurnishView]:
        return furnish_views.list_views(cfg.wip_dir)

    @app.post("/api/furnish-views", response_model=FurnishView, status_code=201)
    async def api_furnish_view_create(
        request: Request,
        name: Annotated[str, Form()],
        settings: Annotated[str, Form()],
        thumbnail: Annotated[UploadFile | None, File()] = None,
    ) -> FurnishView:
        """Save the current view of the furnish page under a name (ГИП, прораб)."""
        principal = _principal(request)
        try:
            parsed = FurnishViewSettings.model_validate_json(settings)
            return furnish_views.create_view(
                cfg.wip_dir,
                name=name,
                settings=parsed,
                thumbnail=await thumbnail.read() if thumbnail is not None else None,
                created_by=principal.name,
                created_role=principal.role,
            )
        except (ValueError, furnish_views.ViewError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/furnish-views/{view_id}/thumbnail.png")
    def api_furnish_view_thumbnail(view_id: str) -> FileResponse:
        try:
            return FileResponse(furnish_views.view_thumbnail(cfg.wip_dir, view_id))
        except furnish_views.ViewError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except furnish_views.ViewNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Миниатюры нет.") from exc

    @app.delete("/api/furnish-views/{view_id}", status_code=204)
    def api_furnish_view_delete(request: Request, view_id: str) -> Response:
        principal = _principal(request)
        try:
            furnish_views.delete_view(
                cfg.wip_dir, view_id, by_name=principal.name, by_role=principal.role
            )
        except furnish_views.ViewError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except furnish_views.ViewNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Вид не найден.") from exc
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        return Response(status_code=204)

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
    def api_approve_package(
        pkg: str, payload: ApprovePackageRequest, request: Request
    ) -> PackageSummary:
        principal = _principal(request)
        if auth_enabled:
            payload = payload.model_copy(
                update={
                    "approver_name": principal.name,
                    "approver_role": ROLE_LABELS[principal.role],
                }
            )
        elif len(payload.approver_name.strip()) < 2 or len(payload.approver_role.strip()) < 2:
            raise HTTPException(status_code=400, detail="Укажите ФИО и роль утверждающего.")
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
        return _file_response(xlsx_path)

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
        return _file_response(candidate)

    @app.get("/api/rfcs", response_model=list[RfcItem])
    def api_list_rfcs() -> list[RfcItem]:
        return list_rfcs(cfg.wip_dir)

    @app.post("/api/rfcs", response_model=RfcItem)
    async def api_create_rfc(
        request: Request,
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
                principal=_principal(request),
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.patch("/api/rfcs/{rfc_id}", response_model=RfcItem)
    def api_update_rfc(rfc_id: str, payload: UpdateRfcStatusRequest, request: Request) -> RfcItem:
        try:
            return update_rfc_status(cfg.wip_dir, rfc_id, payload.status, _principal(request))
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except issue_store.IssueValidationError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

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
        return _file_response(candidate)

    # --- Location-bound issues -----------------------------------------------------

    async def _read_uploads(files: list[UploadFile] | None) -> list[tuple[str, str, bytes]]:
        out: list[tuple[str, str, bytes]] = []
        for upload in files or []:
            if upload and upload.filename:
                out.append((upload.filename, upload.content_type or "", await upload.read()))
        return out

    @app.get("/api/issues/parties", response_model=list[IssueParty])
    def api_issue_parties() -> list[IssueParty]:
        return issue_store.list_parties()

    @app.get("/api/issues", response_model=list[IssueSummary])
    def api_list_issues(
        request: Request,
        status: Annotated[str | None, Query()] = None,
        room: Annotated[int | None, Query()] = None,
        element: Annotated[str | None, Query()] = None,
        mine: Annotated[bool, Query()] = False,
    ) -> list[IssueSummary]:
        return issue_store.list_issues(
            cfg.wip_dir, _principal(request), status, room, element, mine
        )

    @app.post("/api/issues", response_model=IssueDetail)
    async def api_create_issue(
        request: Request,
        title: Annotated[str, Form()],
        description: Annotated[str, Form()] = "",
        ball: Annotated[str | None, Form()] = None,
        origin_domain: Annotated[DomainCode, Form()] = "D01_Architecture_Layout",
        affected_domains: Annotated[str, Form()] = "[]",
        red_zone: Annotated[bool, Form()] = False,
        location: Annotated[str, Form()] = "{}",
        client_id: Annotated[str | None, Form()] = None,
        files: Annotated[list[UploadFile] | None, File()] = None,
    ) -> IssueDetail:
        try:
            loc = IssueLocation.model_validate_json(location or "{}")
            domains = json.loads(affected_domains or "[]")
            return issue_store.create_issue(
                cfg.wip_dir,
                _principal(request),
                title=title,
                description=description,
                location=loc,
                ball=ball or None,
                origin_domain=origin_domain,
                affected_domains=domains,
                red_zone=red_zone,
                attachments=await _read_uploads(files),
                client_id=client_id,
            )
        except (ValueError, issue_store.IssueValidationError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/issues/attachments/{stored_name}")
    def api_issue_attachment(stored_name: str) -> FileResponse:
        try:
            path = issue_store.attachment_path(cfg.wip_dir, stored_name)
        except (ValueError, issue_store.IssueNotFoundError) as exc:
            raise HTTPException(status_code=404, detail="Attachment not found.") from exc
        return _file_response(path)

    @app.get("/api/issues/{issue_id}", response_model=IssueDetail)
    def api_get_issue(issue_id: int, request: Request) -> IssueDetail:
        try:
            return issue_store.get_issue(cfg.wip_dir, issue_id, _principal(request))
        except issue_store.IssueNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/issues/{issue_id}/comments", response_model=IssueDetail)
    async def api_comment_issue(
        issue_id: int,
        request: Request,
        body: Annotated[str, Form()] = "",
        pass_ball_to: Annotated[str | None, Form()] = None,
        files: Annotated[list[UploadFile] | None, File()] = None,
    ) -> IssueDetail:
        try:
            return issue_store.add_comment(
                cfg.wip_dir,
                issue_id,
                _principal(request),
                body,
                pass_ball_to=pass_ball_to or None,
                attachments=await _read_uploads(files),
            )
        except issue_store.IssueNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (ValueError, issue_store.IssueValidationError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/issues/{issue_id}/proposals", response_model=IssueDetail)
    def api_create_proposal(
        issue_id: int, payload: CreateProposalRequest, request: Request
    ) -> IssueDetail:
        try:
            draft = draft_opening_proposal(
                cfg.repo_root,
                payload.element_mark,
                payload.width_mm,
                payload.height_mm,
                payload.sill_mm,
            )
            return issue_store.add_proposal(
                cfg.wip_dir,
                issue_id,
                _principal(request),
                element_mark=draft.element_mark,
                record_id=draft.record_id,
                changes=draft.changes,
                impacts=draft.impacts,
                red_zone_note=draft.red_zone_note,
                note=payload.note,
            )
        except issue_store.IssueNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (ProposalDraftError, issue_store.IssueValidationError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/issues/{issue_id}/assist", response_model=AssistantProposalDraft)
    async def api_assist_issue(issue_id: int, request: Request) -> AssistantProposalDraft:
        """The assistant reads the issue text into a proposal draft (nothing is stored)."""
        principal = _principal(request)
        try:
            issue = issue_store.get_issue(cfg.wip_dir, issue_id, principal)
        except issue_store.IssueNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        text = "\n".join(part for part in (issue.title, issue.description) if part)
        try:
            result = await draft_from_issue_text(
                cfg,
                cfg.repo_root,
                text,
                fallback_mark=issue.location.element_mark,
                user=principal.name,
            )
        except ProposalDraftError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return AssistantProposalDraft(
            element_mark=result.draft.element_mark,
            width_mm=result.width_mm,
            height_mm=result.height_mm,
            sill_mm=result.sill_mm,
            changes=result.draft.changes,
            source=result.source,  # type: ignore[arg-type]
            model=result.model,
        )

    @app.post("/api/issues/{issue_id}/proposals/{proposal_id}/decision", response_model=IssueDetail)
    async def api_decide_proposal(
        issue_id: int, proposal_id: int, payload: ProposalDecisionRequest, request: Request
    ) -> IssueDetail:
        if payload.decision == "accept" and not payload.confirm_base_geometry:
            raise HTTPException(status_code=428, detail=BASE_GEOMETRY_CONFIRM_DETAIL)
        principal = _principal(request)
        try:
            detail = issue_store.decide_proposal(
                cfg.wip_dir, issue_id, proposal_id, principal, payload.decision, payload.note
            )
        except issue_store.IssueNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except issue_store.IssueValidationError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if payload.decision != "accept":
            return detail
        job = job_queue.enqueue(
            kind="apply_proposal",
            title=f"Решение по замечанию {issue_store.issue_number(issue_id)}: пересборка",
            fn=lambda cb: apply_opening_proposal(
                repo_root=cfg.repo_root,
                wip_dir=cfg.wip_dir,
                issue_id=issue_id,
                proposal_id=proposal_id,
                freecad_cmd=cfg.freecad_cmd,
                blender_cmd=cfg.blender_cmd,
                status_base_url=cfg.status_base_url,
                progress_cb=cb,
            ),
        )
        issue_store.set_proposal_job(cfg.wip_dir, issue_id, proposal_id, job.id)
        return issue_store.get_issue(cfg.wip_dir, issue_id, principal)

    @app.patch("/api/issues/{issue_id}", response_model=IssueDetail)
    def api_update_issue(
        issue_id: int, payload: UpdateIssueRequest, request: Request
    ) -> IssueDetail:
        try:
            return issue_store.update_issue(
                cfg.wip_dir,
                issue_id,
                _principal(request),
                status=payload.status,
                ball=payload.ball,
                note=payload.note,
            )
        except issue_store.IssueNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except issue_store.IssueValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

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
    # Public vendor assets of the Pascal editor (catalog models, icons, decoders), mirrored
    # locally by scripts/mirror_pascal_assets.py so the editor needs no external CDN.
    pascal_assets = cfg.pascal_assets_dir
    if pascal_assets.is_dir():
        app.mount("/pascal-assets", StaticFiles(directory=str(pascal_assets)), name="pascal-assets")
        if (pascal_assets / "icons").is_dir():
            # The editor asks for its UI icons at the site root (/icons/*.webp).
            app.mount("/icons", StaticFiles(directory=str(pascal_assets / "icons")), name="icons")

    @app.get("/furnish", response_model=None)
    def furnish_page() -> FileResponse | HTMLResponse:
        page = cfg.web_dist_dir / "furnish.html"
        if page.is_file():
            return FileResponse(page)
        return HTMLResponse("<p>Furnish page not built yet: pnpm --dir web build.</p>", 404)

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
