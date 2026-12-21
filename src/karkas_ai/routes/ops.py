"""Karkas Desk API: health and operations (restart notice, activity)."""

from __future__ import annotations

import shutil

from fastapi import FastAPI, HTTPException, Request

from karkas_ai.models import (
    HealthResponse,
    RestartAnnouncement,
)
from karkas_ai.routes.deps import (
    Deps,
)
from karkas_ai.services import (
    activity,
)
from karkas_ai.services.wireviz_service import is_wireviz_available


def register(app: FastAPI, d: Deps) -> None:
    cfg = d.cfg
    job_queue = d.job_queue
    ai_service = d.ai_service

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
