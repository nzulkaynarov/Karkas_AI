"""FastAPI application for Karkas Desk (Cycle 2 v0.2)."""

from __future__ import annotations

import asyncio
import html
import json
import logging
import re
import shutil
import threading
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import UploadFile as StarletteUpload

from karkas_ai.config import Settings, get_settings
from karkas_ai.glossary import screen_text
from karkas_ai.models import (
    ActivityItem,
    AdmitPackageRequest,
    AiApplyRequest,
    AiApplyResponse,
    AiChatRequest,
    AiChatResponse,
    AiDesk,
    AiInstructRequest,
    AiRoutinesView,
    AiRoutineToggle,
    AiStatusResponse,
    ApprovedResult,
    AssistantProposalDraft,
    AuthMeResponse,
    BomPreviewResponse,
    BomVerifyResponse,
    BuildPackageRequest,
    CreateProposalRequest,
    DatasheetSearchResponse,
    DesignMaterials,
    DesignViews,
    DomainCode,
    EhSectionResponse,
    FieldVoiceRfcRequest,
    FurnishPhoto,
    GeometryImportRequest,
    GeometryStatusResponse,
    HealthResponse,
    IntakeFileItem,
    InviteInfo,
    InviteLink,
    IssueDetail,
    IssueLocation,
    IssueParty,
    IssueSummary,
    JobRecord,
    JoinRequest,
    LoginRequest,
    MasterBudgetResponse,
    ModelChange,
    ModelCheckoutView,
    ModelReturnPreview,
    ModelReturnResult,
    NotificationPrefs,
    NotificationsView,
    ObjectClassRequest,
    ObjectClassView,
    ObjectStage,
    PackageSummary,
    PascalAccess,
    PascalModel,
    PascalPhotoRequest,
    PascalPhotoView,
    PascalPlace,
    PassportData,
    PassportUpdateRequest,
    ProposalDecisionRequest,
    ProposalEffect,
    QrStatusResponse,
    RebuildJobRequest,
    RestartAnnouncement,
    RevisionDiffResponse,
    RfcItem,
    RoomPlanApplyRequest,
    RoomPlanPuzzleReport,
    SelfLinkRequest,
    StageAwaiting,
    StageGateView,
    TaskBoard,
    TaskCreateRequest,
    TaskDetail,
    TaskMetrics,
    TaskParty,
    TaskSummary,
    TaskViewSlot,
    TeamMember,
    TeamMemberRequest,
    TeamSectionRequest,
    TeamView,
    TelegramLink,
    UpdateIssueRequest,
    UpdateRfcStatusRequest,
    VisualRenderItem,
    WireVizDiagramItem,
)
from karkas_ai.services import (
    activity,
    ai_desk,
    ai_routines,
    furnish_takeoff,
    issue_store,
    model_checkout,
    notifications,
    object_class,
    object_stage,
    pascal_models,
    pascal_scene,
    photo_render,
    proposal_summary,
    room_views,
    stage_package,
    task_store,
    team,
)
from karkas_ai.services.activity_service import list_activity
from karkas_ai.services.ai_assistant import AiAssistantService
from karkas_ai.services.assistant_drafts import draft_from_issue_text
from karkas_ai.services.auth import (
    ROLE_LABELS,
    SESSION_COOKIE,
    AuthConfigError,
    Principal,
    access_allows,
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
    PackageNotSignedError,
    admit_package,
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
from karkas_ai.services.object_template import ObjectTemplate, TemplateError, load_template
from karkas_ai.services.pascal_mcp import PascalMcp, PascalMcpError
from karkas_ai.services.passport_service import passport_pdf, read_passport, update_passport
from karkas_ai.services.proposal_service import (
    ProposalDraftError,
    apply_opening_proposal,
    draft_opening_proposal,
    proposal_effect,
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

BASE_GEOMETRY_CONFIRM_DETAIL = "Действие меняет обмеры дома. Нужно явное подтверждение ГИП."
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
            f"<p><strong>Подписал:</strong> {html.escape(status.signoff.approver_name)} "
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


def _file_response(
    path: Path, name: str | None = None, *, generated_svg: bool = False
) -> FileResponse:
    suffix = path.suffix.lower()
    inline = suffix in _INLINE_SUFFIXES or (generated_svg and suffix == ".svg")
    return FileResponse(
        path,
        filename=name or path.name,
        content_disposition_type="inline" if inline else "attachment",
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    """Construct and configure the Karkas Desk FastAPI application."""
    cfg = settings or get_settings()
    job_queue = JobQueueManager(concurrency=cfg.job_concurrency, cfg=cfg)
    try:
        interrupted = issue_store.fail_interrupted_proposals(cfg.wip_dir)
        if interrupted:
            logger.warning("Marked %d interrupted proposal rebuild(s) as failed", interrupted)
    except Exception:  # noqa: BLE001 - startup must not fail on the issue store
        logger.exception("Could not check interrupted proposal rebuilds")
    ai_service = AiAssistantService(cfg=cfg, job_queue=job_queue)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        """Standing instructions of the ИИ-ГИП look for events while the portal runs."""
        loops = []
        if cfg.ai_routines_interval_s > 0:
            loops.append(asyncio.create_task(_routines_loop()))
        if cfg.notifications_interval_s > 0:
            loops.append(asyncio.create_task(_notifications_loop()))
        try:
            yield
        finally:
            for loop_task in loops:
                loop_task.cancel()

    app = FastAPI(
        lifespan=lifespan,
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
    team.use_template(cfg.object_template_path)

    async def _resolve_principal(request: Request) -> Principal | None:
        if not auth_enabled:
            return local_principal
        header = request.headers.get("authorization", "")
        bearer = header[7:].strip() if header.lower().startswith("bearer ") else None
        cookie = request.cookies.get(SESSION_COOKIE)
        found = lookup_token(tokens, bearer) or lookup_token(tokens, cookie)
        if found is not None:
            return found
        # A team member's session opened by a personal link (services/team.py).
        for candidate in (bearer, cookie):
            if candidate:
                try:
                    member = await run_in_threadpool(team.principal_for_session, candidate)
                except Exception:  # the record store is down: no member sessions
                    logger.exception("Team session lookup failed")
                    return None
                if member is not None:
                    return member
        return None

    def _me(principal: Principal) -> AuthMeResponse:
        return AuthMeResponse(
            name=principal.name,
            role=principal.role,
            role_label=principal.level_label or ROLE_LABELS[principal.role],
            auth_enabled=auth_enabled,
            party=f"member:{principal.member_id}" if principal.member_id is not None else None,
            access=principal.access,
        )

    @app.middleware("http")
    async def auth_middleware(request: Request, call_next):  # type: ignore[no-untyped-def]
        principal = await _resolve_principal(request)
        request.state.principal = principal
        if principal is not None and request.url.path.startswith("/api/"):
            activity.touch(principal)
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
            if not access_allows(principal, request.method, request.url.path):
                return JSONResponse(
                    status_code=403,
                    content={
                        "detail": "Проверяющий читает объект, пишет замечания и подписывает; "
                        "остальное делает команда."
                    },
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
        return _me(principal)

    @app.post("/api/auth/logout")
    def api_logout(request: Request, response: Response) -> dict[str, bool]:
        principal = getattr(request.state, "principal", None)
        if principal is not None and principal.member_id is not None:
            team.end_session(request.cookies.get(SESSION_COOKIE))
        response.delete_cookie(SESSION_COOKIE, path="/")
        return {"ok": True}

    @app.get("/api/auth/me", response_model=AuthMeResponse)
    def api_me(request: Request) -> AuthMeResponse:
        return _me(_principal(request))

    def _object_name() -> str:
        return read_passport(cfg.master_context_dir).object_name or "Объект"

    @app.get("/api/auth/invite/{token}", response_model=InviteInfo)
    def api_invite_info(token: str) -> InviteInfo:
        """What a personal link is for: shown before signing in with it."""
        try:
            return team.invite_info(token, _object_name())
        except team.TeamError as exc:
            raise HTTPException(status_code=410, detail=str(exc)) from exc

    @app.post("/api/auth/join", response_model=AuthMeResponse)
    def api_join(payload: JoinRequest, response: Response) -> AuthMeResponse:
        """Sign in once by the personal link; the device then keeps a session."""
        try:
            session = team.join(payload.token.strip(), payload.name)
        except team.TeamError as exc:
            raise HTTPException(status_code=410, detail=str(exc)) from exc
        principal = team.principal_for_session(session)
        if principal is None:  # pragma: no cover - the session was just written
            raise HTTPException(status_code=410, detail="Вход не удался. Попросите новую ссылку.")
        response.set_cookie(
            SESSION_COOKIE,
            session,
            max_age=team.SESSION_DAYS * 24 * 3600,
            httponly=True,
            samesite="strict",
            path="/",
        )
        return _me(principal)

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

    @app.get("/api/ops/activity")
    def api_ops_activity(request: Request, within_s: float = 600.0) -> dict[str, object]:
        """Who made a request lately: for the deploy script on this host only."""
        if request.client is None or request.client.host not in {"127.0.0.1", "::1"}:
            raise HTTPException(status_code=404, detail="API endpoint not found.")
        return {"people": activity.recent(within_s), "active_jobs": job_queue.active_count()}

    def _loopback_only(request: Request) -> None:
        if request.client is None or request.client.host not in {"127.0.0.1", "::1"}:
            raise HTTPException(status_code=404, detail="API endpoint not found.")

    @app.get("/api/ops/restart", response_model=RestartAnnouncement)
    def api_ops_restart() -> RestartAnnouncement:
        """The announced restart, for the notice above every page."""
        return RestartAnnouncement(at=activity.restart_at())

    @app.put("/api/ops/restart", response_model=RestartAnnouncement)
    def api_ops_announce_restart(
        request: Request, payload: RestartAnnouncement
    ) -> RestartAnnouncement:
        _loopback_only(request)
        if payload.at is None or payload.at.tzinfo is None:
            raise HTTPException(status_code=422, detail="Нужно время перезапуска с часовым поясом.")
        activity.announce_restart(payload.at)
        return RestartAnnouncement(at=activity.restart_at())

    @app.delete("/api/ops/restart", response_model=RestartAnnouncement)
    def api_ops_withdraw_restart(request: Request) -> RestartAnnouncement:
        _loopback_only(request)
        activity.announce_restart(None)
        return RestartAnnouncement()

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
            "Пересборка пакета «Электрика»"
            if packages_only
            else "Пересборка проекта: модель Старого дома и пакеты"
        )
        return job_queue.enqueue(
            kind="rebuild_pkg01" if packages_only else "rebuild_eh",
            title=title,
            # the full EH rebuild re-renders D05 in Blender EEVEE (GPU)
            resource="cpu" if packages_only else "gpu",
            fn=lambda cb: refresh_eh_derived_artifacts(
                repo_root=cfg.repo_root,
                freecad_cmd=cfg.freecad_cmd,
                blender_cmd=cfg.blender_cmd,
                status_base_url=cfg.status_base_url,
                packages_only=packages_only,
                progress_cb=cb,
                pascal_scene=cfg.pascal_project,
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
        proposal_id: str, request: Request, payload: AiApplyRequest | None = None
    ) -> AiApplyResponse:
        confirm = payload.confirm_base_geometry if payload else False
        try:
            result = ai_service.apply_proposal(
                proposal_id, confirm_base_geometry=confirm, principal=_principal(request)
            )
            if result.issue_id is not None:  # a size change became an issue with a proposal
                _start_summary(issue_store.get_issue(cfg.wip_dir, result.issue_id))
            return result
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
            title=f"Пересборка Старого дома по скану ({scan_id}, правок: {len(diffs)})",
            resource="gpu",  # full EH rebuild: D05 renders in EEVEE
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

    def _model_sections() -> frozenset[str]:
        """Sections the object template lets arrange furniture, light and finishes."""
        try:
            return load_template(cfg.object_template_path).model_sections
        except TemplateError:
            return frozenset()

    @app.get("/api/pascal", response_model=PascalAccess)
    def api_pascal(request: Request) -> PascalAccess:
        """Where the stock Pascal editor (ГИП) or the project's viewer (others) answers."""
        principal: Principal | None = request.state.principal
        project = cfg.pascal_project
        return PascalAccess(
            available=bool(cfg.pascal_port and cfg.https_port),
            port=cfg.pascal_port,
            project=project,
            can_edit=team.may_edit_model(principal, _model_sections()),
            editor_path=f"/project/{project}",
            viewer_path=f"/embed/{project}",
            portal_https_port=cfg.https_port,
        )

    # ---- The project edited in a local stock editor (plan К11) ----

    # One return at a time: a second press must not write the same version and issues twice.
    model_return_lock = threading.Lock()

    def _import_url(request: Request, record: dict[str, Any], token: str) -> str:
        host = request.url.hostname or "127.0.0.1"
        src = f"https://{host}:{cfg.https_port}/api/pascal/checkout/file/{token}"
        name = f"Проект v{record['base_version']} на правке"
        return (
            f"{cfg.pascal_local_editor_url.rstrip('/')}/import?src={quote(src, safe='')}"
            f"&name={quote(name, safe='')}"
        )

    def _checkout_view(request: Request, import_url: str | None = None) -> ModelCheckoutView:
        principal = _principal(request)
        may_edit = team.may_edit_model(principal, _model_sections())
        record = model_checkout.current(cfg.pascal_project)
        try:
            version: int | None = pascal_scene.fetch_record(
                cfg.pascal_upstream, cfg.pascal_project
            )["version"]
        except pascal_scene.PascalSceneError:
            version = None
        mine = record is not None and record["taken_by_party"] == issue_store.principal_party(
            principal
        )
        return ModelCheckoutView(
            project_version=version,
            taken=record is not None,
            mine=mine,
            # Who works on the model is the team's own: the client sees only that it is taken.
            taken_by=record["taken_by_name"] if record and principal.role != "guest" else None,
            taken_at=record["taken_at"] if record else None,
            base_version=record["base_version"] if record else None,
            can_take=may_edit and record is None and version is not None,
            can_release=record is not None and (mine or principal.role == "gip"),
            editor_version=pascal_scene.editor_version(cfg.pascal_upstream),
            local_editor_url=cfg.pascal_local_editor_url,
            import_url=import_url,
        )

    @app.get("/api/pascal/checkout", response_model=ModelCheckoutView)
    def api_model_checkout(request: Request) -> ModelCheckoutView:
        return _checkout_view(request)

    @app.post("/api/pascal/checkout", response_model=ModelCheckoutView)
    def api_model_take(request: Request) -> ModelCheckoutView:
        """Take the master project for editing in the local editor; returns the link that
        brings it there (the local editor fetches the file from the portal)."""
        principal = _principal(request)
        if not team.may_edit_model(principal, _model_sections()):
            raise HTTPException(
                status_code=403,
                detail="Брать проект на правку может ведущий объекта или раздела дизайна.",
            )
        try:
            scene = pascal_scene.fetch_record(cfg.pascal_upstream, cfg.pascal_project)
        except pascal_scene.PascalSceneError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        try:
            record, token = model_checkout.take(
                cfg.wip_dir,
                cfg.pascal_project,
                scene,
                principal,
                issue_store.principal_party(principal),
            )
        except model_checkout.CheckoutError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return _checkout_view(request, import_url=_import_url(request, record, token))

    @app.post("/api/pascal/checkout/link", response_model=ModelCheckoutView)
    def api_model_relink(request: Request) -> ModelCheckoutView:
        """A fresh link to the project given out, for the one who has it: the editor was not
        running when it was taken, or the page was reloaded. The earlier link stops working."""
        try:
            record, token = model_checkout.relink(
                cfg.pascal_project, issue_store.principal_party(_principal(request))
            )
        except model_checkout.CheckoutError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return _checkout_view(request, import_url=_import_url(request, record, token))

    @app.get("/api/pascal/checkout/file/{token}")
    def api_model_checkout_file(token: str) -> FileResponse:
        """The project given out, for the local editor's import (a cross-origin fetch)."""
        try:
            path = model_checkout.base_file(cfg.wip_dir, cfg.pascal_project, token)
        except model_checkout.CheckoutError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return FileResponse(
            path,
            media_type="application/json",
            headers={"Access-Control-Allow-Origin": "*", "Cache-Control": "no-store"},
        )

    def _returned(request: Request, raw: bytes) -> tuple[dict[str, Any], dict[str, Any], Any]:
        principal = _principal(request)
        record = model_checkout.current(cfg.pascal_project)
        if record is None:
            raise HTTPException(status_code=409, detail="Проект не на правке.")
        if record["taken_by_party"] != issue_store.principal_party(principal):
            raise HTTPException(
                status_code=403, detail=f"Проект на правке у {record['taken_by_name']}."
            )
        try:
            mine = model_checkout.read_returned(raw, record)
        except model_checkout.CheckoutError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        base = json.loads(
            (model_checkout.checkout_dir(cfg.wip_dir, record["id"]) / "base.json").read_text(
                encoding="utf-8"
            )
        )
        try:
            now = pascal_scene.fetch_record(cfg.pascal_upstream, cfg.pascal_project)
        except pascal_scene.PascalSceneError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        names = model_checkout.item_names(cfg.repo_root)
        return record, now, (base, mine, model_checkout.compare(base, mine, now["graph"], names))

    def _changes(rows: list[model_checkout.Change]) -> list[ModelChange]:
        return [
            ModelChange(
                node_id=c.node_id,
                label=c.label,
                detail=c.detail,
                conflict=c.conflict,
                theirs=c.theirs if c.conflict else "",
            )
            for c in rows
        ]

    @app.post("/api/pascal/checkout/compare", response_model=ModelReturnPreview)
    async def api_model_compare(
        request: Request, file: Annotated[UploadFile, File()]
    ) -> ModelReturnPreview:
        """What a returned file would change: nothing is written."""
        raw = await file.read(model_checkout.MAX_FILE_BYTES + 1)
        record, now, (_, _, comparison) = await asyncio.to_thread(_returned, request, raw)
        return ModelReturnPreview(
            base_version=record["base_version"],
            project_version=now["version"],
            portal_changed_since=comparison.portal_changed_since,
            furnish=_changes(comparison.furnish),
            finish=_changes(comparison.finish),
            shell=_changes(comparison.shell),
            skipped=_changes(comparison.skipped),
        )

    @app.post("/api/pascal/checkout/return", response_model=ModelReturnResult)
    async def api_model_return(
        request: Request,
        file: Annotated[UploadFile, File()],
        keep_mine: Annotated[str, Form()] = "[]",
    ) -> ModelReturnResult:
        """Return the project: furniture, light and finishes go in as a new version; each
        change of walls and openings becomes an issue for the ГИП."""
        principal = _principal(request)
        raw = await file.read(model_checkout.MAX_FILE_BYTES + 1)
        try:
            chosen = {str(x) for x in json.loads(keep_mine)}
        except (ValueError, TypeError) as exc:
            raise HTTPException(
                status_code=400, detail="Неверный выбор по совпавшим правкам."
            ) from exc

        def apply() -> tuple[ModelReturnResult, set[str]]:
            with model_return_lock:
                return apply_locked()

        def apply_locked() -> tuple[ModelReturnResult, set[str]]:
            record, now, (base, mine, comparison) = _returned(request, raw)
            merged, lost = model_checkout.merge(base, mine, now["graph"], comparison, chosen)
            accepted = (
                len(comparison.furnish)
                + len(comparison.finish)
                - len(lost)
                - sum(1 for c in comparison.conflicts if c.node_id not in chosen)
            )
            version: int | None = None
            if merged["nodes"] != now["graph"]["nodes"]:
                try:
                    version = pascal_scene.save_scene(
                        cfg.pascal_upstream, cfg.pascal_project, merged, now["version"]
                    )
                except pascal_scene.PascalVersionConflict as exc:
                    raise HTTPException(status_code=409, detail=str(exc)) from exc
                except pascal_scene.PascalSceneError as exc:
                    raise HTTPException(status_code=503, detail=str(exc)) from exc
            issue_ids = []
            for change in comparison.shell:
                issue = issue_store.create_issue(
                    cfg.wip_dir,
                    principal,
                    title=f"{change.label}: {change.detail}",
                    description=(
                        f"Предложено в правке модели у себя (взята версия "
                        f"{record['base_version']}). Размеры стен и проёмов меняются только "
                        "решением ГИП и пересборкой модели и документов."
                    ),
                    # a repeated return of the same file opens nothing twice
                    client_id=f"checkout-{record['id']}-{change.node_id}",
                )
                issue_ids.append(issue.id)
            result = ModelReturnResult(
                version=version,
                accepted=max(accepted, 0),
                issues=issue_ids,
                lost=lost,
                skipped=sorted({c.label for c in comparison.skipped}),
            )
            model_checkout.close(
                record["id"],
                principal,
                "returned",
                {
                    **model_checkout.describe(comparison),
                    "version": version,
                    "issues": issue_ids,
                    "lost": lost,
                    "keep_mine": sorted(chosen),
                },
            )
            return result, model_checkout.rooms_touched(comparison, merged, mine)

        result, rooms = await asyncio.to_thread(apply)
        if result.version is not None and rooms:
            views = {
                v["id"]: v
                for v in await asyncio.to_thread(lambda: pascal_scene.photo_views(_master_scene()))
            }
            for zone_id in sorted(rooms):
                view = views.get(f"room-{zone_id}")
                if view is not None:
                    _queue_photo(view, "fast", principal.name)
                    result.photos_queued += 1
        return result

    @app.delete("/api/pascal/checkout", response_model=ModelCheckoutView)
    def api_model_release(request: Request) -> ModelCheckoutView:
        """Take the project off editing without changes (the one who took it, or the ГИП)."""
        principal = _principal(request)
        record = model_checkout.current(cfg.pascal_project)
        if record is None:
            raise HTTPException(status_code=409, detail="Проект не на правке.")
        mine = record["taken_by_party"] == issue_store.principal_party(principal)
        if not (mine or principal.role == "gip"):
            raise HTTPException(
                status_code=403, detail=f"Проект на правке у {record['taken_by_name']}."
            )
        try:
            model_checkout.close(record["id"], principal, "released")
        except model_checkout.CheckoutError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return _checkout_view(request)

    def _master_scene() -> dict[str, Any]:
        try:
            return pascal_scene.fetch_scene(cfg.pascal_upstream, cfg.pascal_project)
        except pascal_scene.PascalSceneError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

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

    def _photo_view(view_id: str) -> dict[str, Any]:
        """One of the master project's views to photograph (reads the scene: a worker thread)."""
        views = {v["id"]: v for v in pascal_scene.photo_views(_master_scene())}
        view = views.get(view_id)
        if view is None:
            raise HTTPException(status_code=404, detail="Такого вида в модели нет.")
        return view

    def _queue_photo(view: dict[str, Any], quality: str, who: str) -> JobRecord:
        """Queue a Blender photo of the master project from one of its views (a D05 draft):
        the stock editor exports the scene (headless), then Blender renders it. On the
        server's loop (the job queue lives there)."""

        def run(progress: Callable[[int, str], None]) -> dict[str, Any]:
            progress(5, "Выгрузка 3D-модели")
            glb = pascal_scene.export_glb(
                cfg.repo_root,
                cfg.pascal_upstream,
                cfg.pascal_project,
                node_cmd=cfg.node_cmd,
                timeout_s=cfg.pascal_export_timeout_s,
            )
            record = photo_render.create_photo(
                cfg.wip_dir,
                scene_glb=glb,
                camera=view["camera"],
                quality=quality,
                variant=view["label"],
                view_id=view["id"],
                requested_by=who,
                max_scene_bytes=cfg.photo_max_scene_mb * 1024 * 1024,
            )
            return photo_render.render_photo(
                cfg.wip_dir,
                record["id"],
                blender_cmd=cfg.blender_cmd,
                script=cfg.repo_root / "scripts" / "render_furnish_photo.py",
                timeout_s=cfg.photo_render_timeout_s,
                progress=progress,
            )

        # EEVEE renders on the GPU; Cycles (high) on the CPU
        return job_queue.enqueue(
            kind="pascal_photo",
            title=f"Фото: {view['label']}",
            fn=run,
            resource="gpu" if quality == "fast" else "cpu",
        )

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
        except PackageNotSignedError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/packages/{pkg}/admit", response_model=PackageSummary)
    def api_admit_package(
        pkg: str, payload: AdmitPackageRequest, request: Request
    ) -> PackageSummary:
        """Admit the current draft for the outside signature; nothing is stamped (Р14)."""
        if not payload.confirmed:
            raise HTTPException(status_code=400, detail="Подтвердите допуск.")
        principal = _principal(request)
        try:
            return admit_package(
                deliverables_dir=cfg.deliverables_dir,
                archive_dir=cfg.archive_dir,
                master_context_dir=cfg.master_context_dir,
                status_base_url=cfg.status_base_url,
                pkg=pkg,
                version=payload.version,
                by_name=principal.name,
                by_role=ROLE_LABELS[principal.role],
            )
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.get("/api/budget", response_model=MasterBudgetResponse)
    def api_get_budget() -> MasterBudgetResponse:
        summary_path = cfg.repo_root / "04_BUDGET_AND_PROCUREMENT" / "budget_summary.json"
        if summary_path.is_file():
            try:
                raw = json.loads(summary_path.read_text(encoding="utf-8"))
                budget = MasterBudgetResponse.model_validate(raw)
            except (OSError, ValueError) as exc:
                # Never rebuilt quietly: the estimate would change without anyone seeing why
                # (plan К6). The next rebuild of the packages writes it again.
                logger.exception("Budget summary %s does not read", summary_path)
                raise HTTPException(
                    status_code=409,
                    detail="Сводка сметы не читается. Пересоберите пакеты: сводка сложится заново.",
                ) from exc
        else:
            # The first summary of the object: built from the packages' workbooks.
            budget = MasterBudgetResponse.model_validate(build_master_budget(cfg.repo_root))
        # The workbook keeps its marks (RED ZONE, ASSUMPTION); screens show them as words.
        budget = budget.model_copy(
            update={
                "packages": [
                    row.model_copy(update={"risk_note": screen_text(row.risk_note)})
                    for row in budget.packages
                ]
            }
        )
        try:
            acc = object_stage.estimate(_task_ctx())
        except Exception:  # the record store or the template is unreadable
            logger.exception("Estimate accuracy failed")
            return budget
        return budget.model_copy(
            update={
                "accuracy_class": acc.cls,
                "accuracy_range": acc.range,
                "accuracy_basis": acc.basis,
            }
        )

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

    def _held_parties() -> set[str]:
        """Э5: parties a person answers for (a sign-in, a team member, or their proxy)."""
        try:
            env = list(parse_tokens(cfg.auth_tokens).values())
        except AuthConfigError:
            env = []
        held: set[str] = {"ai:gip"}
        for p in [*env, *team.active_principals()]:
            held.update(issue_store.principal_parties(p))
        if not auth_enabled:
            held.update(f"role:{r}" for r in ("gip", "foreman", "guest"))
        return held

    def _require_held(ball: str | None) -> None:
        if ball and ball not in _held_parties():
            try:
                label = issue_store.party_label(ball)
            except issue_store.IssueValidationError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            raise HTTPException(
                status_code=409,
                detail=f"За «{label}» в команде никто не отвечает: передайте ход человеку.",
            )

    @app.get("/api/issues/parties", response_model=list[IssueParty])
    def api_issue_parties() -> list[IssueParty]:
        held = _held_parties()
        return [p for p in issue_store.list_parties() if p.key in held]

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
        blocks_work: Annotated[bool, Form()] = False,
        due_date: Annotated[str, Form()] = "",
        affects_price: Annotated[bool, Form()] = False,
        affects_time: Annotated[bool, Form()] = False,
        files: Annotated[list[UploadFile] | None, File()] = None,
    ) -> IssueDetail:
        _require_held(ball or None)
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
                blocks_work=blocks_work,
                due_date=date.fromisoformat(due_date) if due_date else None,
                affects_price=affects_price,
                affects_time=affects_time,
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

    def _routine_allows_summary(issue_id: int, proposal_id: int) -> bool:
        try:
            template = _template()
        except TemplateError:
            return True  # no object template: the summary is prepared as before
        return ai_routines.note_proposal(template, issue_id, proposal_id)

    def _start_summary(issue: IssueDetail) -> IssueDetail:
        """The ИИ-ГИП prepares its summary of the newest pending proposal."""
        latest = issue.proposals[0] if issue.proposals else None
        if (
            latest
            and latest.status == "pending"
            and not latest.ai_summary
            # «Что заденет изменение» is a standing instruction that can be switched off.
            and _routine_allows_summary(issue.id, latest.id)
        ):
            proposal_summary.start(cfg, ai_service.llm, issue.id, latest.id)
        return proposal_summary.with_working(issue)

    @app.get("/api/issues/{issue_id}", response_model=IssueDetail)
    def api_get_issue(issue_id: int, request: Request) -> IssueDetail:
        working = proposal_summary.working_now()  # before the read, see with_working
        try:
            issue = issue_store.get_issue(cfg.wip_dir, issue_id, _principal(request))
        except issue_store.IssueNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return proposal_summary.with_working(issue, working)

    @app.get("/api/issues/{issue_id}/proposals/{proposal_id}/effect", response_model=ProposalEffect)
    def api_proposal_effect(issue_id: int, proposal_id: int, request: Request) -> ProposalEffect:
        """«Что изменится», если принять: a trial recalculation, nothing is written."""
        try:
            issue = issue_store.get_issue(cfg.wip_dir, issue_id, _principal(request))
            proposal = issue_store.get_proposal(cfg.wip_dir, issue_id, proposal_id)
            return proposal_effect(
                cfg.repo_root, proposal, list(issue.affected_domains), issue.red_zone
            )
        except issue_store.IssueNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ProposalDraftError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/api/issues/{issue_id}/proposals/{proposal_id}/summary", response_model=IssueDetail)
    async def api_proposal_summary(
        issue_id: int, proposal_id: int, request: Request
    ) -> IssueDetail:
        """Ask the ИИ-ГИП again for its summary (after the gateway was unavailable)."""
        try:
            proposal = issue_store.get_proposal(cfg.wip_dir, issue_id, proposal_id)
            if proposal.status != "pending":
                raise HTTPException(status_code=409, detail="Решение уже принято: сводка не нужна.")
            proposal_summary.start(cfg, ai_service.llm, issue_id, proposal_id)
            issue = issue_store.get_issue(cfg.wip_dir, issue_id, _principal(request))
        except issue_store.IssueNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return proposal_summary.with_working(issue)

    @app.post("/api/issues/{issue_id}/comments", response_model=IssueDetail)
    async def api_comment_issue(
        issue_id: int,
        request: Request,
        body: Annotated[str, Form()] = "",
        pass_ball_to: Annotated[str | None, Form()] = None,
        files: Annotated[list[UploadFile] | None, File()] = None,
    ) -> IssueDetail:
        _require_held(pass_ball_to or None)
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
    async def api_create_proposal(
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
            issue = issue_store.add_proposal(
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
            return _start_summary(issue)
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
            resource="gpu",  # full EH rebuild: D05 renders in EEVEE
            fn=lambda cb: apply_opening_proposal(
                repo_root=cfg.repo_root,
                wip_dir=cfg.wip_dir,
                issue_id=issue_id,
                proposal_id=proposal_id,
                freecad_cmd=cfg.freecad_cmd,
                blender_cmd=cfg.blender_cmd,
                status_base_url=cfg.status_base_url,
                progress_cb=cb,
                pascal_scene=cfg.pascal_project,
            ),
        )
        issue_store.set_proposal_job(cfg.wip_dir, issue_id, proposal_id, job.id)
        return issue_store.get_issue(cfg.wip_dir, issue_id, principal)

    @app.patch("/api/issues/{issue_id}", response_model=IssueDetail)
    def api_update_issue(
        issue_id: int, payload: UpdateIssueRequest, request: Request
    ) -> IssueDetail:
        if payload.ball:
            _require_held(payload.ball)
        try:
            return issue_store.update_issue(
                cfg.wip_dir,
                issue_id,
                _principal(request),
                status=payload.status,
                ball=payload.ball,
                note=payload.note,
                due_date=False
                if payload.due_date is None
                else (date.fromisoformat(payload.due_date) if payload.due_date else None),
                affects_price=payload.affects_price,
                affects_time=payload.affects_time,
            )
        except issue_store.IssueNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except issue_store.IssueForbiddenError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (ValueError, issue_store.IssueValidationError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # --- Assignments: six steps ------------------------------------------------------

    def _template() -> ObjectTemplate:
        return load_template(cfg.object_template_path)

    def _task_ctx() -> task_store.TaskContext:
        return task_store.TaskContext(
            wip_dir=cfg.wip_dir,
            master_context_dir=cfg.master_context_dir,
            base_geometry_dir=cfg.base_geometry_dir,
            deliverables_dir=cfg.deliverables_dir,
            template=load_template(cfg.object_template_path),
            server_people=_server_people(),
        )

    def _server_people() -> tuple[Principal, ...]:
        try:
            return tuple(p for p in parse_tokens(cfg.auth_tokens).values() if p.role != "guest")
        except AuthConfigError:
            return ()

    def _team_view(request: Request) -> TeamView:
        template = load_template(cfg.object_template_path)
        principal = _principal(request)
        members = team.list_members(template)
        # People whose sign-in is set up on the server (.env) are in the team too.
        server: list[TeamMember] = []
        seen: set[tuple[str, str]] = set()
        for p in tokens.values():
            if (p.name, p.role) in seen:
                continue
            seen.add((p.name, p.role))
            access = {"gip": "lead", "foreman": "section", "guest": "client"}[p.role]
            server.append(
                TeamMember(
                    party=f"role:{p.role}",
                    source="server",
                    name=p.name,
                    works_as=issue_store.PARTY_ROLE_LABELS[p.role],
                    section_names=["Весь объект"] if p.role == "gip" else [],
                    access=access,  # type: ignore[arg-type]
                    access_label=team.level_label(access),
                    signed_in=True,
                    open_tasks=task_store.open_task_count(f"role:{p.role}"),
                )
            )
        ai = TeamMember(
            party=task_store.AI_PARTY,
            source="ai",
            name=task_store.AI_LABEL,
            works_as="Готовит и предлагает по поручениям",
            section_names=["Все"],
            access="reviewer",
            access_label="Предлагает, не допускает",
            signed_in=True,
            open_tasks=task_store.open_task_count(task_store.AI_PARTY),
        )
        return TeamView(
            members=[ai, *server, *members],
            sections=team.sections(template),
            levels=team.levels(),
            signers=[TaskParty(key=k, label=v) for k, v in template.signers],
            can_edit=principal.role == "gip",
        )

    def _team_call(fn: Callable[[], Any]) -> Any:
        try:
            return fn()
        except team.TeamNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Участник не найден.") from exc
        except team.TeamError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.get("/api/team", response_model=TeamView)
    def api_team(request: Request) -> TeamView:
        """The object's team: who, what they work as, sections, access."""
        return _team_view(request)

    @app.post("/api/team/members", response_model=TeamView)
    def api_add_member(payload: TeamMemberRequest, request: Request) -> TeamView:
        template = load_template(cfg.object_template_path)
        _team_call(lambda: team.create_member(template, payload, _principal(request)))
        return _team_view(request)

    @app.put("/api/team/members/{member_id}", response_model=TeamView)
    def api_update_member(member_id: int, payload: TeamMemberRequest, request: Request) -> TeamView:
        template = load_template(cfg.object_template_path)
        _team_call(lambda: team.update_member(template, member_id, payload))
        return _team_view(request)

    @app.post("/api/team/members/{member_id}/invite", response_model=InviteLink)
    def api_invite(member_id: int, request: Request) -> InviteLink:
        """A personal sign-in link, shown once to the lead engineer to pass on."""
        token, expires = _team_call(lambda: team.invite(member_id, _principal(request)))
        base = str(request.base_url).rstrip("/")
        return InviteLink(link=f"{base}/join/{token}", expires_at=expires.isoformat())

    @app.post("/api/team/members/{member_id}/revoke", response_model=TeamView)
    def api_revoke(member_id: int, request: Request) -> TeamView:
        team.revoke(member_id)
        return _team_view(request)

    @app.post("/api/team/sections", response_model=TeamView)
    def api_add_section(payload: TeamSectionRequest, request: Request) -> TeamView:
        template = load_template(cfg.object_template_path)
        _team_call(lambda: team.add_section(template, payload.name))
        return _team_view(request)

    @app.get("/api/object/stage", response_model=ObjectStage)
    def api_object_stage(request: Request) -> ObjectStage:
        """The object's stage, the gates to leave it (checked by code) and who may move it."""
        return object_stage.state(_task_ctx(), _principal(request))

    # --- The stage gate: the package for the outside parties and their signatures (3.3) ---

    def _gate_call(fn: Callable[[], Any]) -> Any:
        try:
            return fn()
        except stage_package.StagePackageForbiddenError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except task_store.TaskNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Нет такой версии пакета.") from exc
        except (stage_package.StagePackageError, task_store.TaskError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.get("/api/object/gates/{stage}", response_model=StageGateView)
    def api_stage_gate(stage: str, request: Request) -> StageGateView:
        return _gate_call(lambda: stage_package.view(_task_ctx(), _principal(request), stage))

    @app.post("/api/object/gates/{stage}/send", response_model=StageGateView)
    async def api_send_stage_package(stage: str, request: Request) -> StageGateView:
        ctx, principal = _task_ctx(), _principal(request)
        return await asyncio.to_thread(
            _gate_call, lambda: stage_package.send(ctx, principal, stage, cfg.portal_url)
        )

    @app.post("/api/object/gates/{stage}/sign", response_model=StageGateView)
    async def api_sign_stage(
        stage: str,
        request: Request,
        signer: Annotated[str, Form()],
        decision: Annotated[str, Form()],
        note: Annotated[str, Form()] = "",
        via: Annotated[str, Form()] = "",
        on: Annotated[str, Form()] = "",
        norm: Annotated[str, Form()] = "",
        place: Annotated[str, Form()] = "",
        due: Annotated[str, Form()] = "",
        files: Annotated[list[UploadFile] | None, File()] = None,
    ) -> StageGateView:
        proof = [(name, data) for name, _type, data in await _read_uploads(files)]
        ctx, principal = _task_ctx(), _principal(request)
        received = date.fromisoformat(on) if on else None
        return await asyncio.to_thread(
            _gate_call,
            lambda: stage_package.sign(
                ctx,
                principal,
                stage,
                status_base_url=cfg.status_base_url,
                signer=signer,
                decision=decision,
                note=note,
                via=via,
                on=received,
                proof=proof,
                norm=norm,
                place=place,
                due=date.fromisoformat(due) if due else None,
            ),
        )

    @app.get("/api/object/awaiting-signature", response_model=list[StageAwaiting])
    def api_awaiting_signature(request: Request) -> list[StageAwaiting]:
        """Stage packages that wait for this person's signature, or one they enter."""
        return stage_package.awaiting(_task_ctx(), _principal(request))

    @app.get("/api/object/gates/{stage}/packages/{version}/files/{part}/{index}")
    def api_stage_frozen_file(stage: str, version: int, part: int, index: int) -> FileResponse:
        path, name = _gate_call(
            lambda: stage_package.frozen_file(_task_ctx(), stage, version, part, index)
        )
        return _file_response(path, name)

    @app.get("/api/object/gates/{stage}/packages/{version}/inventory")
    def api_stage_inventory(stage: str, version: int) -> FileResponse:
        path = _gate_call(lambda: stage_package.inventory_file(_task_ctx(), stage, version))
        return _file_response(path)

    def _task_call(fn: Callable[[], Any]) -> Any:
        try:
            return fn()
        except task_store.TaskNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except task_store.TaskForbiddenError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (task_store.TaskError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/tasks/board", response_model=TaskBoard)
    def api_task_board() -> TaskBoard:
        return task_store.board(_task_ctx())

    @app.get("/api/tasks/results", response_model=list[ApprovedResult])
    def api_task_results() -> list[ApprovedResult]:
        return task_store.approved_results(_task_ctx())

    @app.get("/api/tasks", response_model=list[TaskSummary])
    def api_list_tasks(
        request: Request,
        stage: Annotated[str | None, Query()] = None,
        mine: Annotated[bool, Query()] = False,
    ) -> list[TaskSummary]:
        return task_store.list_tasks(_task_ctx(), _principal(request), stage=stage, mine=mine)

    @app.get("/api/tasks/metrics", response_model=TaskMetrics)
    def api_task_metrics(stage: Annotated[str | None, Query()] = None) -> TaskMetrics:
        """Э7: admission time and what went back for rework."""
        return task_store.metrics(_task_ctx(), stage=stage)

    @app.post("/api/tasks", response_model=TaskDetail)
    def api_create_task(payload: TaskCreateRequest, request: Request) -> TaskDetail:
        return _task_call(lambda: task_store.create_task(_task_ctx(), _principal(request), payload))

    @app.post("/api/tasks/stages/{stage}/issue", response_model=list[TaskSummary])
    def api_issue_stage(stage: str, request: Request) -> list[TaskSummary]:
        return _task_call(lambda: task_store.issue_stage(_task_ctx(), _principal(request), stage))

    @app.get("/api/tasks/{task_id}", response_model=TaskDetail)
    def api_get_task(task_id: int, request: Request) -> TaskDetail:
        # «Working» is read first: a run that ends while the record is read is still reported
        # as working, so a reader that sees «not working» always sees what the run left.
        working = ai_desk.is_working(task_id)
        detail = _task_call(lambda: task_store.get_task(_task_ctx(), task_id, _principal(request)))
        return detail.model_copy(update={"ai_working": working})

    @app.post("/api/tasks/{task_id}/inputs/confirm", response_model=TaskDetail)
    def api_confirm_task_inputs(task_id: int, request: Request) -> TaskDetail:
        return _task_call(
            lambda: task_store.confirm_inputs(_task_ctx(), task_id, _principal(request))
        )

    @app.post("/api/tasks/{task_id}/results", response_model=TaskDetail)
    async def api_submit_task_result(
        task_id: int,
        request: Request,
        note: Annotated[str, Form()] = "",
        made_by: Annotated[str, Form()] = "",
        files: Annotated[list[UploadFile] | None, File()] = None,
    ) -> TaskDetail:
        uploads = [(name, data) for name, _type, data in await _read_uploads(files)]
        return _task_call(
            lambda: task_store.submit_result(
                _task_ctx(),
                task_id,
                _principal(request),
                files=uploads,
                note=note,
                made_by=made_by or None,
            )
        )

    @app.post("/api/tasks/{task_id}/approve", response_model=TaskDetail)
    async def api_approve_task(
        task_id: int, request: Request, version: Annotated[int, Form()]
    ) -> TaskDetail:
        ctx, principal = _task_ctx(), _principal(request)

        def run() -> TaskDetail:
            names = task_store.get_task(ctx, task_id, principal).check_names
            live = (
                room_views.live_checks(cfg.repo_root, _master_scene())
                if task_store.LIVE_CHECKS & set(names)
                else None
            )
            return task_store.approve(ctx, task_id, principal, version, live)

        detail: TaskDetail = await asyncio.to_thread(_task_call, run)
        if detail.assignee.key == task_store.AI_PARTY and detail.state == "approved":
            ai_desk.record_decision(cfg, task_id, approved=True)
            # An approved answer to a question goes where the question was asked.
            await asyncio.to_thread(ai_routines.on_approved, ctx, task_id, principal.name)
        return detail

    @app.post("/api/tasks/{task_id}/return", response_model=TaskDetail)
    async def api_return_task(
        task_id: int, request: Request, note: Annotated[str, Form()] = ""
    ) -> TaskDetail:
        ctx, principal = _task_ctx(), _principal(request)
        detail: TaskDetail = await asyncio.to_thread(
            _task_call, lambda: task_store.return_for_rework(ctx, task_id, principal, note)
        )
        if detail.assignee.key == task_store.AI_PARTY:
            # The ИИ-ГИП takes the remark and prepares the next version by itself.
            ai_desk.record_decision(cfg, task_id, approved=False, note=note)
            ai_desk.start(ctx, cfg, ai_service.llm, task_id)
            detail = ai_desk.with_working(detail)
        return detail

    @app.post("/api/tasks/{task_id}/sign", response_model=TaskDetail)
    async def api_sign_task(
        task_id: int,
        request: Request,
        decision: Annotated[str, Form()],
        note: Annotated[str, Form()] = "",
        via: Annotated[str, Form()] = "",
        on: Annotated[str, Form()] = "",
        files: Annotated[list[UploadFile] | None, File()] = None,
    ) -> TaskDetail:
        """Step 8: the outside party signs, or it is entered for them with proof."""
        proof = [(name, data) for name, _type, data in await _read_uploads(files)]
        ctx, principal = _task_ctx(), _principal(request)
        received = date.fromisoformat(on) if on else None
        return await asyncio.to_thread(
            _task_call,
            lambda: task_store.sign(
                ctx,
                task_id,
                principal,
                decision=decision,
                note=note,
                via=via,
                on=received,
                proof=proof,
            ),
        )

    @app.get("/api/signatures/{signature_id}/proof/{name}")
    def api_signature_proof(signature_id: int, name: str) -> FileResponse:
        path = _task_call(lambda: task_store.signature_proof(_task_ctx(), signature_id, name))
        return _file_response(path)

    # --- Notifications (plan package 2.14) --------------------------------------------

    async def _notifications_loop() -> None:
        while True:
            try:
                await notifications.tick(cfg)
            except Exception:  # a failed pass is logged; the next one tries again
                logger.exception("Notifications pass failed")
            await asyncio.sleep(cfg.notifications_interval_s)

    @app.get("/api/notifications", response_model=NotificationsView)
    def api_notifications(request: Request) -> NotificationsView:
        return notifications.view(cfg, _principal(request))

    @app.post("/api/notifications/read", response_model=NotificationsView)
    def api_notifications_read(request: Request, id: int | None = None) -> NotificationsView:
        principal = _principal(request)
        notifications.mark_read(principal, id)
        return notifications.view(cfg, principal)

    @app.put("/api/notifications/prefs", response_model=NotificationsView)
    def api_notification_prefs(payload: NotificationPrefs, request: Request) -> NotificationsView:
        principal = _principal(request)
        notifications.save_prefs(principal, payload)
        return notifications.view(cfg, principal)

    @app.post("/api/notifications/self", response_model=NotificationsView)
    def api_notification_to_self(payload: SelfLinkRequest, request: Request) -> NotificationsView:
        """«Отправить ссылку себе»: an irreversible step seen on a phone, done at a computer."""
        principal = _principal(request)
        try:
            notifications.send_to_self(principal, payload.link, payload.title)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return notifications.view(cfg, principal)

    @app.post("/api/notifications/telegram/link", response_model=TelegramLink)
    def api_telegram_link(request: Request) -> TelegramLink:
        try:
            return TelegramLink(link=notifications.link_telegram(cfg, _principal(request)))
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/api/notifications/telegram/unlink", response_model=NotificationsView)
    def api_telegram_unlink(request: Request) -> NotificationsView:
        principal = _principal(request)
        notifications.unlink_telegram(principal)
        return notifications.view(cfg, principal)

    # --- Standing instructions (plan package 2.11) ------------------------------------

    def _routine_hooks() -> ai_routines.Hooks:
        loop = asyncio.get_running_loop()

        def start_ai(task_id: int) -> None:
            # Called from a worker thread: the assignment runs on the server's loop.
            loop.call_soon_threadsafe(ai_desk.start, _task_ctx(), cfg, ai_service.llm, task_id)

        def photo(view_id: str) -> str:
            # Called from a worker thread: the scene is read here, the job queued on the loop.
            view = _photo_view(view_id)

            async def queue() -> JobRecord:
                return _queue_photo(view, "fast", f"{task_store.AI_LABEL}: черновые виды")

            return asyncio.run_coroutine_threadsafe(queue(), loop).result(timeout=60).id

        return ai_routines.Hooks(start_ai=start_ai, photo=photo, gateway=ai_service.llm, cfg=cfg)

    async def _routines_loop() -> None:
        hooks = _routine_hooks()
        while True:
            try:
                await ai_routines.tick(_task_ctx(), hooks)
            except Exception:  # a failed pass is logged; the next one tries again
                logger.exception("Standing instructions pass failed")
            await asyncio.sleep(cfg.ai_routines_interval_s)

    @app.get("/api/ai/routines", response_model=AiRoutinesView)
    def api_ai_routines(request: Request) -> AiRoutinesView:
        return ai_routines.view(_template(), _principal(request))

    @app.put("/api/ai/routines/{key}", response_model=AiRoutinesView)
    def api_ai_routine_toggle(
        key: str, payload: AiRoutineToggle, request: Request
    ) -> AiRoutinesView:
        principal = _principal(request)
        _task_call(lambda: ai_routines.set_enabled(_template(), key, payload.enabled, principal))
        return ai_routines.view(_template(), principal)

    @app.get("/api/ai/desk", response_model=AiDesk)
    def api_ai_desk(request: Request) -> AiDesk:
        return ai_desk.desk(_task_ctx(), _principal(request), ai_service.llm.gateway_ready)

    @app.post("/api/ai/assignments", response_model=TaskDetail)
    async def api_ai_instruct(payload: AiInstructRequest, request: Request) -> TaskDetail:
        ctx, principal = _task_ctx(), _principal(request)
        detail: TaskDetail = await asyncio.to_thread(
            _task_call,
            lambda: ai_desk.instruct(ctx, principal, text=payload.text, key=payload.key),
        )
        ai_desk.start(ctx, cfg, ai_service.llm, detail.id)
        return ai_desk.with_working(detail)

    @app.post("/api/ai/assignments/{task_id}/retry", response_model=TaskDetail)
    async def api_ai_retry(task_id: int, request: Request) -> TaskDetail:
        ctx, principal = _task_ctx(), _principal(request)
        detail: TaskDetail = await asyncio.to_thread(
            _task_call, lambda: task_store.get_task(ctx, task_id, principal)
        )
        _task_call(lambda: ai_desk.retry_allowed(detail, principal))
        ai_desk.start(ctx, cfg, ai_service.llm, task_id)
        return ai_desk.with_working(detail)

    @app.post("/api/tasks/{task_id}/proxy", response_model=TaskDetail)
    async def api_enter_for(
        task_id: int,
        request: Request,
        kind: Annotated[str, Form()],
        received_via: Annotated[str, Form()],
        received_on: Annotated[str, Form()] = "",
        body: Annotated[str, Form()] = "",
        final_confirmed: Annotated[bool, Form()] = False,
        made_by: Annotated[str, Form()] = "",
        files: Annotated[list[UploadFile] | None, File()] = None,
    ) -> TaskDetail:
        """Entered for a participant without access: marked whose it is and how it came."""
        try:
            on = date.fromisoformat(received_on) if received_on else None
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Дата получения неверная.") from exc
        uploads = [(name, data) for name, _type, data in await _read_uploads(files)]
        return _task_call(
            lambda: task_store.enter_for(
                _task_ctx(),
                task_id,
                _principal(request),
                kind,
                via=received_via,
                on=on,
                body=body,
                files=uploads,
                final=final_confirmed,
                made_by=made_by,
            )
        )

    @app.post("/api/tasks/{task_id}/comments", response_model=TaskDetail)
    def api_comment_task(
        task_id: int, request: Request, body: Annotated[str, Form()] = ""
    ) -> TaskDetail:
        return _task_call(
            lambda: task_store.comment(_task_ctx(), task_id, _principal(request), body)
        )

    # --- Design and visualisation (plan package 2.9) ---------------------------------

    def _views_call(fn: Callable[[], Any]) -> Any:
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

    @app.get("/furnish", include_in_schema=False)
    def furnish_moved() -> RedirectResponse:
        """The furnish page is gone: Pascal's own viewer and editor are on «Модель»."""
        return RedirectResponse("/model", status_code=308)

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
