"""Karkas Desk API: assignments."""

from __future__ import annotations

import asyncio
from datetime import date
from typing import Annotated

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse

from karkas_ai.models import (
    ApprovedResult,
    TaskBoard,
    TaskCreateRequest,
    TaskDetail,
    TaskMetrics,
    TaskSummary,
)
from karkas_ai.routes.deps import (
    Deps,
    _file_response,
    _principal,
)
from karkas_ai.services import (
    ai_desk,
    ai_routines,
    room_views,
    task_store,
)


def register(app: FastAPI, d: Deps) -> None:
    cfg = d.cfg
    ai_service = d.ai_service
    _task_ctx = d.task_ctx
    _task_call = d.task_call
    _read_uploads = d.read_uploads
    _master_scene = d.master_scene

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
