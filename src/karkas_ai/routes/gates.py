"""Karkas Desk API: object stage and stage gates."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import date
from typing import Annotated

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from karkas_ai.models import (
    ObjectStage,
    StageAwaiting,
    StageGateView,
    TemplateRefusal,
    TemplateStatus,
)
from karkas_ai.routes.deps import (
    Deps,
    R,
    _file_response,
    _principal,
)
from karkas_ai.services import (
    object_stage,
    object_template,
    stage_package,
    task_store,
)


def register(app: FastAPI, d: Deps) -> None:
    cfg = d.cfg
    _task_ctx = d.task_ctx
    _read_uploads = d.read_uploads

    @app.get("/api/object/stage", response_model=ObjectStage)
    def api_object_stage(request: Request) -> ObjectStage:
        """The object's stage, the gates to leave it (checked by code) and who may move it."""
        return object_stage.state(_task_ctx(), _principal(request))

    @app.get("/api/object/template", response_model=TemplateStatus)
    def api_object_template() -> TemplateStatus:
        """For the ГИП: an edit of the object template the portal refused, and why (plan К2)."""
        found = object_template.refusal(cfg.object_template_path)
        if found is None:
            return TemplateStatus()
        try:
            file = found.path.resolve().relative_to(cfg.repo_root.resolve()).as_posix()
        except ValueError:
            file = str(found.path)
        return TemplateStatus(
            refused=TemplateRefusal(
                missing=found.missing,
                reason=found.reason,
                file=file,
                changed_at=found.changed_at,
                good_since=found.good_since,
            )
        )

    # --- The stage gate: the package for the outside parties and their signatures (3.3) ---

    def _gate_call(fn: Callable[[], R]) -> R:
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
