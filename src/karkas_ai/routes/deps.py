"""What the API areas share (plan К1): settings, the job queue, the ИИ-ГИП service,
sign-in tokens and the helpers more than one area calls.

Each area lives in its own module with a `register(app, d)` that adds its routes;
`app.create_app` builds one `Deps` and registers the areas in a fixed order.
"""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from pathlib import Path
from typing import Any, TypeVar

from fastapi import HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from karkas_ai.config import Settings
from karkas_ai.models import IssueDetail
from karkas_ai.services import (
    ai_routines,
    base_plan,
    proposal_summary,
    task_store,
)
from karkas_ai.services.ai_assistant import AiAssistantService
from karkas_ai.services.auth import AuthConfigError, Principal, parse_tokens
from karkas_ai.services.job_queue import JobQueueManager
from karkas_ai.services.object_template import ObjectTemplate, TemplateError, load_template

R = TypeVar("R")

BASE_GEOMETRY_CONFIRM_DETAIL = "Действие меняет обмеры дома. Нужно явное подтверждение ГИП."

# SVG may carry scripts, so only our own generated SVG (WireViz) opens in place.
_INLINE_SUFFIXES = {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".txt"}


def _principal(request: Request) -> Principal:
    """Return the authenticated principal attached by the auth middleware."""
    principal = getattr(request.state, "principal", None)
    if not isinstance(principal, Principal):
        raise HTTPException(status_code=401, detail="Требуется вход в Karkas Desk.")
    return principal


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


class Deps:
    """Shared by every area of the API; built once per application."""

    def __init__(
        self,
        cfg: Settings,
        job_queue: JobQueueManager,
        ai_service: AiAssistantService,
        auth_enabled: bool,
        tokens: dict[str, Principal],
    ) -> None:
        self.cfg = cfg
        self.job_queue = job_queue
        self.ai_service = ai_service
        self.auth_enabled = auth_enabled
        self.tokens = tokens
        # loops that run while the portal runs (started by the application's lifespan)
        self.background: list[Callable[[], Coroutine[Any, Any, None]]] = []

    # --- Object template and assignments ---------------------------------------------

    def template(self) -> ObjectTemplate:
        return load_template(self.cfg.object_template_path)

    def server_people(self) -> tuple[Principal, ...]:
        try:
            return tuple(
                p for p in parse_tokens(self.cfg.auth_tokens).values() if p.role != "guest"
            )
        except AuthConfigError:
            return ()

    def task_ctx(self) -> task_store.TaskContext:
        cfg = self.cfg
        return task_store.TaskContext(
            wip_dir=cfg.wip_dir,
            master_context_dir=cfg.master_context_dir,
            base_geometry_dir=cfg.base_geometry_dir,
            deliverables_dir=cfg.deliverables_dir,
            template=load_template(cfg.object_template_path),
            server_people=self.server_people(),
        )

    @staticmethod
    def task_call(fn: Callable[[], R]) -> R:
        try:
            return fn()
        except task_store.TaskNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except task_store.TaskForbiddenError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (task_store.TaskError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @staticmethod
    async def read_uploads(files: list[UploadFile] | None) -> list[tuple[str, str, bytes]]:
        out: list[tuple[str, str, bytes]] = []
        for upload in files or []:
            if upload and upload.filename:
                out.append((upload.filename, upload.content_type or "", await upload.read()))
        return out

    # --- Issues ----------------------------------------------------------------------

    def _routine_allows_summary(self, issue_id: int, proposal_id: int) -> bool:
        try:
            template = self.template()
        except TemplateError:
            return True  # no object template: the summary is prepared as before
        return ai_routines.note_proposal(template, issue_id, proposal_id)

    def start_summary(self, issue: IssueDetail) -> IssueDetail:
        """The ИИ-ГИП prepares its summary of the newest pending proposal."""
        latest = issue.proposals[0] if issue.proposals else None
        if (
            latest
            and latest.status == "pending"
            and not latest.ai_summary
            # «Что заденет изменение» is a standing instruction that can be switched off.
            and self._routine_allows_summary(issue.id, latest.id)
        ):
            proposal_summary.start(self.cfg, self.ai_service.llm, issue.id, latest.id)
        return proposal_summary.with_working(issue)

    # --- The plan of the house -----------------------------------------------------------

    def house_plan(self) -> dict[str, Any]:
        """Rooms, walls and openings of the house as the last rebuild left them."""
        try:
            return base_plan.load(self.cfg.repo_root)
        except base_plan.BasePlanError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
