"""Karkas Desk API: the Pascal project and editing it at home (plan К11)."""

from __future__ import annotations

import asyncio
import json
import threading
from collections.abc import Callable
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from karkas_ai.models import (
    ModelChange,
    ModelCheckoutView,
    ModelExportView,
    ModelReturnPreview,
    ModelReturnResult,
    PascalAccess,
)
from karkas_ai.routes.deps import (
    Deps,
    _principal,
)
from karkas_ai.services import (
    issue_store,
    model_checkout,
    model_export,
    pascal_scene,
    team,
)
from karkas_ai.services.auth import (
    Principal,
)
from karkas_ai.services.object_template import TemplateError, load_template


def register(app: FastAPI, d: Deps) -> None:
    cfg = d.cfg
    _master_scene = d.master_scene
    _queue_photo = d.queue_photo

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

    # ---- The model as a file for Blender ----

    export_job: dict[str, Any] = {"id": None, "version": None}

    def _export_running() -> bool:
        job = d.job_queue.get_job(export_job["id"]) if export_job["id"] else None
        return job is not None and job.status in {"queued", "waiting_resources", "running"}

    def _export_view() -> ModelExportView:
        try:
            now: int | None = pascal_scene.fetch_record(cfg.pascal_upstream, cfg.pascal_project)[
                "version"
            ]
        except pascal_scene.PascalSceneError:
            now = None
        if _export_running():
            return ModelExportView(
                state="building", project_version=now, version=export_job["version"]
            )
        job = d.job_queue.get_job(export_job["id"]) if export_job["id"] else None
        if job is not None and job.status == "failed":
            return ModelExportView(
                state="failed", project_version=now, error=model_export.failure_text(job.error)
            )
        last = model_export.current(cfg.wip_dir)
        if last is None:
            return ModelExportView(state="none", project_version=now)
        old = now is not None and last["version"] != now
        return ModelExportView(state="outdated" if old else "ready", project_version=now, **last)

    @app.get("/api/pascal/export", response_model=ModelExportView)
    def api_model_export() -> ModelExportView:
        return _export_view()

    @app.post("/api/pascal/export", response_model=ModelExportView, status_code=202)
    async def api_model_export_build() -> ModelExportView:
        """Build the file from the project as it is now; a second press joins the first."""
        view = await asyncio.to_thread(_export_view)
        if view.state == "building":
            return view
        if view.project_version is None:
            raise HTTPException(status_code=503, detail="Редактор 3D-модели не отвечает.")

        def run(progress: Callable[[int, str], None]) -> dict[str, Any]:
            progress(10, "Выгрузка 3D-модели")
            return model_export.build(
                cfg.wip_dir,
                read_version=lambda: int(
                    pascal_scene.fetch_record(cfg.pascal_upstream, cfg.pascal_project)["version"]
                ),
                export=lambda: pascal_scene.export_glb(
                    cfg.repo_root,
                    cfg.pascal_upstream,
                    cfg.pascal_project,
                    node_cmd=cfg.node_cmd,
                    timeout_s=cfg.pascal_export_timeout_s,
                ),
            )

        # Checked again after the await: two presses at once start one job.
        if not _export_running():
            job = d.job_queue.enqueue(kind="model_export", title="Модель для Blender", fn=run)
            export_job.update(id=job.id, version=view.project_version)
        return await asyncio.to_thread(_export_view)

    @app.get("/api/pascal/export/model.glb")
    def api_model_export_file() -> FileResponse:
        last = model_export.current(cfg.wip_dir)
        if last is None:
            raise HTTPException(status_code=404, detail="Файл ещё не собран.")
        return FileResponse(
            model_export.export_dir(cfg.wip_dir) / model_export.FILE,
            media_type="model/gltf-binary",
            filename=f"{cfg.pascal_project}_v{last['version']}.glb",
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

    @app.get("/api/pascal/checkout/download")
    def api_model_checkout_download(request: Request) -> FileResponse:
        """The project given out, as a plain file from the portal itself: it comes through any
        network the portal does, and loads into the editor on any port («Load build»)."""
        principal = _principal(request)
        record = model_checkout.current(cfg.pascal_project)
        if record is None:
            raise HTTPException(status_code=409, detail="Проект не на правке.")
        if principal.role != "gip" and record["taken_by_party"] != issue_store.principal_party(
            principal
        ):
            raise HTTPException(
                status_code=403, detail=f"Проект на правке у {record['taken_by_name']}."
            )
        return FileResponse(
            model_checkout.checkout_dir(cfg.wip_dir, int(record["id"])) / "base.json",
            media_type="application/json",
            filename=f"{cfg.pascal_project}_v{record['base_version']}_na_pravke.json",
            headers={"Cache-Control": "no-store"},
        )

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
