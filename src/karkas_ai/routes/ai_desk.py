"""Karkas Desk API: the ИИ-ГИП desk and standing instructions."""

from __future__ import annotations

import asyncio
import logging

from fastapi import FastAPI, Request

from karkas_ai.models import (
    AiDesk,
    AiInstructRequest,
    AiRoutinesView,
    AiRoutineToggle,
    JobRecord,
    TaskDetail,
)
from karkas_ai.routes.deps import (
    Deps,
    _principal,
)
from karkas_ai.services import (
    ai_desk,
    ai_routines,
    task_store,
)

logger = logging.getLogger(__name__)


def register(app: FastAPI, d: Deps) -> None:
    cfg = d.cfg
    ai_service = d.ai_service
    _template = d.template
    _task_ctx = d.task_ctx
    _task_call = d.task_call
    _photo_view = d.photo_view
    _queue_photo = d.queue_photo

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

    if cfg.ai_routines_interval_s > 0:
        d.background.append(_routines_loop)
