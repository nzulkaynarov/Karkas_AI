"""Karkas Desk API: jobs, ИИ-ГИП chat, LiDAR, visuals, datasheets, geometry files."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Callable
from pathlib import PurePath
from typing import Annotated, Any

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from pydantic import ValidationError

from karkas_ai.glossary import PACKAGE_NAMES
from karkas_ai.models import (
    ActivityItem,
    AiApplyRequest,
    AiApplyResponse,
    AiChatRequest,
    AiChatResponse,
    AiStatusResponse,
    BomPreviewResponse,
    DatasheetSearchResponse,
    FieldVoiceRfcRequest,
    JobRecord,
    RebuildJobRequest,
    RevisionDiffResponse,
    RfcItem,
    RoomPlanApplyRequest,
    RoomPlanPuzzleReport,
    VisualRenderItem,
)
from karkas_ai.routes.deps import (
    BASE_GEOMETRY_CONFIRM_DETAIL,
    Deps,
    _file_response,
    _principal,
)
from karkas_ai.services import (
    attached,
    base_plan,
    heard,
    issue_store,
    package_bom,
)
from karkas_ai.services.activity_service import list_activity
from karkas_ai.services.datasheet_rag_service import (
    search_datasheets_hybrid,
)
from karkas_ai.services.eh_table_service import (
    own_programs,
    refresh_eh_derived_artifacts,
)
from karkas_ai.services.intake_service import (
    sanitize_filename,
)
from karkas_ai.services.llm_gateway import LlmUnavailable
from karkas_ai.services.rebuild_tx import run_rebuild_transaction
from karkas_ai.services.revision_diff_service import (
    get_package_bom_preview,
    get_package_revision_diff,
)
from karkas_ai.services.rfc_service import create_rfc
from karkas_ai.services.roomplan_service import (
    apply_roomplan_scan,
    dismiss_scan,
    list_scans,
    load_demo_roomplan,
    mark_scan_applied,
    parse_roomplan_upload,
)

logger = logging.getLogger(__name__)
# Answers being prepared for pages that listen: kept so a slow one is not collected halfway.
_chats: set[asyncio.Task[None]] = set()


def register(app: FastAPI, d: Deps) -> None:
    cfg = d.cfg
    job_queue = d.job_queue
    ai_service = d.ai_service
    _start_summary = d.start_summary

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
        if packages_only and not any(own_programs(cfg.repo_root, pkg) for pkg in PACKAGE_NAMES):
            # no programs written for this house: its packages come from the sections' tables
            return job_queue.enqueue(
                kind="rebuild_packages",
                title="Пересборка пакетов по таблицам разделов",
                resource="cpu",
                fn=lambda cb: {
                    "packages_rebuilt": run_rebuild_transaction(
                        cfg.repo_root,
                        lambda: package_bom.rebuild(cfg.repo_root, cfg.status_base_url),
                    )
                },
            )
        if base_plan.file_names(cfg.repo_root):
            raise HTTPException(
                status_code=409,
                detail="Дом этого объекта пришёл файлом автора: пересобирать по таблице размеров "
                "нечего. Новый файл дома возвращается в «Модель» → «Файлы для работы» → "
                "«Дом и участок».",
            )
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
            ),
        )

    @app.get("/api/ai/status", response_model=AiStatusResponse)
    def api_ai_status() -> AiStatusResponse:
        return ai_service.get_status()

    @app.post("/api/ai/heard")
    async def api_ai_heard(request: Request, audio: UploadFile) -> dict[str, str]:
        """What a person said into the microphone, as text for the question's field.

        Nothing is asked of the ИИ-ГИП yet: the person reads what was heard, corrects it
        and sends it as any typed question.
        """
        principal = _principal(request)
        said = (audio.content_type or "").split(";")[0].strip().lower()
        kind = heard.RECORDED.get(said) or PurePath(audio.filename or "").suffix.lower()
        try:
            text = await heard.write_down(
                cfg, ai_service.llm, await audio.read(), kind, user=principal.name
            )
        except heard.HeardError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except LlmUnavailable as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except Exception as exc:  # the model's own refusal of a recording
            logger.exception("speech was not written down")
            raise HTTPException(
                status_code=502, detail="Запись не распозналась: скажите ещё раз или напишите."
            ) from exc
        return {"text": text}

    @app.post("/api/ai/chat", response_model=AiChatResponse)
    async def api_ai_chat(request: Request) -> Response:
        """A question to the ИИ-ГИП, answered at once from the portal's data.

        The body is JSON, or a form when files are attached (`message`, `history` as JSON,
        `session_id`, `files`). A page that asks for `application/x-ndjson` is told each
        thing the ИИ-ГИП does as a line of its own, then the answer.
        """
        principal = _principal(request)
        given: list[tuple[str, bytes]] = []
        try:
            if request.headers.get("content-type", "").startswith("multipart/form-data"):
                form = await request.form()
                payload = AiChatRequest(
                    message=str(form.get("message") or ""),
                    history=json.loads(str(form.get("history") or "[]")),
                    session_id=str(form.get("session_id") or "") or None,
                )
                for item in form.getlist("files"):
                    if not isinstance(item, str):
                        given.append((item.filename or "файл", await item.read()))
            else:
                payload = AiChatRequest.model_validate(await request.json())

            async def hear(name: str, data: bytes, kind: str) -> str:
                return await heard.write_down(
                    cfg, ai_service.llm, data, kind, user=principal.name, session_id=talk
                )

            talk = payload.session_id
            files = await attached.read(cfg, given, hear) if given else None
        except attached.AttachedError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except (ValidationError, ValueError) as exc:
            raise HTTPException(status_code=422, detail="Вопрос не прочитан.") from exc

        if "application/x-ndjson" not in request.headers.get("accept", ""):
            answer = await ai_service.chat(payload, principal=principal, files=files)
            return JSONResponse(answer.model_dump(mode="json"))

        told: asyncio.Queue[dict[str, Any]] = asyncio.Queue()

        async def work() -> None:
            try:
                answer = await ai_service.chat(
                    payload,
                    principal=principal,
                    files=files,
                    on_step=lambda step: told.put_nowait({"step": step}),
                )
                told.put_nowait({"done": answer.model_dump(mode="json")})
            except Exception:  # the page is told; the reason is in the log
                logger.exception("ИИ-ГИП chat failed")
                told.put_nowait({"error": "ИИ-ГИП не ответил: повторите вопрос."})

        job = asyncio.create_task(work())
        _chats.add(job)
        job.add_done_callback(_chats.discard)

        async def lines() -> AsyncIterator[str]:
            while True:
                item = await told.get()
                yield json.dumps(item, ensure_ascii=False) + "\n"
                if "step" not in item:
                    return

        return StreamingResponse(lines(), media_type="application/x-ndjson")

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
