"""FastAPI application for Karkas Desk (Cycle 2 v0.2)."""

from __future__ import annotations

import asyncio
import html
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from karkas_ai.config import Settings, get_settings
from karkas_ai.models import (
    AuthMeResponse,
    InviteInfo,
    JoinRequest,
    LoginRequest,
    QrStatusResponse,
)
from karkas_ai.routes import AREAS
from karkas_ai.routes.deps import Deps, _principal
from karkas_ai.services import (
    activity,
    issue_store,
    team,
)
from karkas_ai.services.ai_assistant import AiAssistantService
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
from karkas_ai.services.deliverables_service import (
    get_qr_status,
)
from karkas_ai.services.job_queue import JobQueueManager
from karkas_ai.services.passport_service import read_passport

logger = logging.getLogger(__name__)
SESSION_MAX_AGE_S = 30 * 24 * 3600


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
        loops = [asyncio.create_task(run()) for run in deps.background]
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

    deps = Deps(cfg, job_queue, ai_service, auth_enabled, tokens)
    for area in AREAS:  # the order the routes are matched in
        area.register(app, deps)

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
