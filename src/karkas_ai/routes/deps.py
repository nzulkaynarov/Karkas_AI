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
from karkas_ai.models import IssueDetail, JobRecord
from karkas_ai.services import (
    ai_routines,
    model_export,
    pascal_scene,
    photo_render,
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

    # --- The master Pascal project -----------------------------------------------------

    def master_scene(self) -> dict[str, Any]:
        cfg = self.cfg
        try:
            return pascal_scene.fetch_scene(cfg.pascal_upstream, cfg.pascal_project)
        except pascal_scene.PascalSceneError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    def photo_view(self, view_id: str) -> dict[str, Any]:
        """One of the master project's views to photograph (reads the scene: a worker thread)."""
        views = {v["id"]: v for v in pascal_scene.photo_views(self.master_scene())}
        view = views.get(view_id)
        if view is None:
            raise HTTPException(status_code=404, detail="Такого вида в модели нет.")
        return view

    def model_version(self) -> int:
        cfg = self.cfg
        return int(pascal_scene.fetch_record(cfg.pascal_upstream, cfg.pascal_project)["version"])

    def export_model(self) -> bytes:
        cfg = self.cfg
        return pascal_scene.export_glb(
            cfg.repo_root,
            cfg.pascal_upstream,
            cfg.pascal_project,
            node_cmd=cfg.node_cmd,
            timeout_s=cfg.pascal_export_timeout_s,
        )

    def queue_photo(self, view: dict[str, Any], quality: str, who: str) -> JobRecord:
        """Queue a Blender photo of the master project from one of its views (a D05 draft):
        the stock editor exports the scene (headless), then Blender renders it. On the
        server's loop (the job queue lives there)."""
        cfg = self.cfg

        def run(progress: Callable[[int, str], None]) -> dict[str, Any]:
            progress(5, "Выгрузка 3D-модели")
            glb = model_export.fresh(
                cfg.wip_dir, read_version=self.model_version, export=self.export_model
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
        return self.job_queue.enqueue(
            kind="pascal_photo",
            title=f"Фото: {view['label']}",
            fn=run,
            resource="gpu" if quality == "fast" else "cpu",
        )
