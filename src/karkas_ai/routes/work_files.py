"""«Файлы для работы»: what each person takes into their own program and what they return.

The base (the house and the plot) and every section give their files here; a returned file is
kept with its difference and changes nothing until the one who leads the object says so.
"""

from __future__ import annotations

import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from karkas_ai.glossary import domain_name, package_name
from karkas_ai.models import (
    BaseApplyRequest,
    JobRecord,
    ReturnChoices,
    ReturnDecision,
    ReturnPart,
    SectionApplyRequest,
    WorkFile,
    WorkFilesView,
    WorkReturn,
    WorkSection,
)
from karkas_ai.routes.deps import BASE_GEOMETRY_CONFIRM_DETAIL, Deps, _file_response, _principal
from karkas_ai.services import (
    base_plan,
    base_return,
    issue_store,
    object_plan,
    package_bom,
    section_files,
    section_return,
    sections,
)
from karkas_ai.services.eh_table_service import own_programs, refresh_eh_derived_artifacts
from karkas_ai.services.object_template import TemplateError
from karkas_ai.services.rebuild_tx import run_rebuild_transaction
from karkas_ai.services.section_files import SectionFileError
from karkas_ai.services.sections import plural
from scripts.run_dh_engine import resolve_freecad_python

MAX_BYTES = 32 * 1024 * 1024
BASE_FILES = ("Весь_участок.ifc", "Старый_дом.ifc", section_return.PLAN_FILE)
ELECTRICS_FILES = sections.ELECTRICS.files
__all__ = ["plural", "register"]


def register(app: FastAPI, d: Deps) -> None:
    cfg = d.cfg
    job_queue = d.job_queue
    out = cfg.repo_root / section_return.OUT

    def _files(names: tuple[str, ...], of: str = "") -> list[WorkFile]:
        """The files given out; `of` is the object of the plot whose folder they lie in."""
        folder = out / object_plan.slug(of) if of else out
        ask = f"?object={quote(of)}" if of else ""
        return [
            WorkFile(name=n, url=f"/api/work-files/file/{n}{ask}", view=n.endswith(".pdf"))
            for n in names
            if (folder / n).is_file()
        ]

    def _leads(part: sections.Section | sections.RoomTable) -> str:
        """The sections of the team whose people lead the part, by their names in «Команда»."""
        try:
            names = dict(d.template().sections)
        except TemplateError:
            names = {}
        own = part.table.parts[1]
        keys = [own, *(k for k in part.led_by if k != own)]
        return " или ".join(f"«{names.get(k, domain_name(k))}»" for k in keys)

    def _makes(part: sections.Section | sections.RoomTable) -> str:
        code = part.files[0].split("_")[0]
        if isinstance(part, sections.Section):
            code = part.standard.code  # an object's files start with the object's name
        named = package_bom.of(cfg.repo_root, part)
        pkg = f", пакет «{package_name(named)}»" if named else ""
        return f"листы {code}{pkg}"

    def _decision(value: dict[str, Any] | None) -> ReturnDecision | None:
        return ReturnDecision(by=value["by"], at=value["at"]) if value else None

    def _base_view(record: dict[str, Any]) -> WorkReturn:
        number = record["number"]
        failed = [c["text"] for c in record["checks"] if not c["ok"]]
        choices = base_return.choices(record)
        blocked = ""
        if failed:
            blocked = "Файл не прошёл приём: исправьте выгрузку и верните её снова."
        elif not record.get("applied") and not (
            base_return.writes_anything(record)
            or choices["windows"]
            or choices["new"]
            or choices["missing"]
        ):
            blocked = "Файл ничего не меняет: вносить нечего."
        return WorkReturn(
            section="base",
            number=number,
            by=record["by"],
            at=record["at"],
            files=[WorkFile(name=record["file"], url=f"/api/base/returns/{number}/file")],
            parts=[ReturnPart(**part) for part in base_return.sections(record)],
            choices=ReturnChoices(
                windows=choices["windows"], new=choices["new"], missing=choices["missing"]
            ),
            blocked=blocked,
            applied=_decision(record.get("applied")),
            dismissed=_decision(record.get("dismissed")),
        )

    def _section_view(record: dict[str, Any]) -> WorkReturn:
        number = record["number"]
        says = record["difference"]
        writes = says["changed"] or says["new"] or says["removed"]
        lost = any("нет на чертеже" in line for line in says["look"])
        return WorkReturn(
            section=record["section"],
            number=number,
            by=record["by"],
            at=record["at"],
            files=[
                WorkFile(name=n, url=f"/api/section/returns/{number}/file/{n}")
                for n in record["files"]
            ],
            parts=[ReturnPart(**part) for part in section_return.sections(says)],
            choices=ReturnChoices(remove_missing=lost),
            blocked=""
            if writes or lost or record["applied"]
            else "В файлах нет ни одной правки, которую можно внести.",
            applied=_decision(record["applied"]),
            dismissed=_decision(record.get("dismissed")),
        )

    def _waiting(views: list[WorkReturn]) -> tuple[WorkReturn | None, WorkReturn | None]:
        """The latest return nobody decided on (unless a later one was), and the last one in."""
        waiting = views[0] if views and not (views[0].applied or views[0].dismissed) else None
        return waiting, next((v for v in views if v.applied), None)

    @app.get("/api/work-files", response_model=WorkFilesView)
    def api_work_files() -> WorkFilesView:
        base = [  # an object's own file is decided on in «Объекты участка»
            _base_view(r) for r in base_return.listing(cfg.repo_root) if not r.get("object")
        ]
        base_waiting, base_last = _waiting(base)
        parts = []
        for section in sections.parts(cfg.repo_root):
            table = cfg.repo_root / section.table
            over = getattr(section, "object", "")
            standard: dict[str, Any] = {
                "leads": _leads(section),
                "returns": "таблицу, чертёж или оба" if ".dxf" in section.accepts else "таблицу",
                "makes": _makes(section),
                "layers": [name for name, _ in section.standard.layers]
                if isinstance(section, sections.Section)
                else [],
            }
            if not table.is_file():
                parts.append(
                    WorkSection(
                        key=section.key,
                        title=section.name,
                        note="Таблицы раздела ещё нет: файлы появятся вместе с ней.",
                        files=[],
                        **standard,
                    )
                )
                continue
            returns = section_return.listing(cfg.repo_root, section)
            waiting, last = _waiting([_section_view(r) for r in returns])
            count = section.count(table.read_text(encoding="utf-8"))
            parts.append(
                WorkSection(
                    key=section.key,
                    title=section.name,
                    note=f"{plural(count, *section.words)}. {section.about} {section.returned}",
                    files=_files(section.files, over),
                    object=over,
                    accepts=list(section.accepts),
                    several=len(section.accepts) > 2,
                    package=bool(package_bom.of(cfg.repo_root, section)),
                    waiting=waiting,
                    last_applied=last,
                    **standard,
                )
            )
        return WorkFilesView(
            sections=[
                WorkSection(
                    key="base",
                    title="Дом и участок",
                    note="Для SketchUp. Стены, двери, окна, кровля, двор. Возвращается "
                    "выгрузкой IFC. План в DXF — подложка для нового раздела.",
                    files=_files((*base_plan.file_names(cfg.repo_root), *BASE_FILES)),
                    accepts=[".ifc"],
                    waiting=base_waiting,
                    last_applied=base_last,
                    leads="один автор",
                    returns="выгрузку IFC",
                    makes="план дома, виды, подложку для частей",
                ),
                *parts,
            ],
            base_layers=[name for name, _ in section_files.BASE_LAYERS],
            columns=[c for c, _ in section_files.COLUMNS],
            refused=sections.refused(),
        )

    @app.get("/api/work-files/file/{name}")
    def api_work_file(name: str, object: str = "") -> FileResponse:
        """A file given out; with `object`, a file of a section that lies over that object."""
        # read at every ask: a section kept as data may have been added since the start
        known: tuple[str, ...] = (
            *BASE_FILES,
            *base_plan.file_names(cfg.repo_root),
            *(n for s in sections.house() for n in s.files),
        )
        folder = out
        if object:
            known = tuple(n for s in sections.objects(cfg.repo_root, object) for n in s.files)
            folder = out / object_plan.slug(object)
        if name not in known or not (folder / name).is_file():
            raise HTTPException(status_code=404, detail="Такого файла нет.")
        return _file_response(folder / name)

    # --- a section back from its specialist

    @app.post("/api/section/returns", response_model=WorkReturn)
    async def api_receive_section_return(
        request: Request,
        files: Annotated[list[UploadFile], File()],
        section: Annotated[str, Form()] = sections.ELECTRICS.key,
    ) -> WorkReturn:
        """Keep the returned table and drawing with their difference; the table is not changed."""
        by = _principal(request).name
        try:
            of = sections.by_key(section, cfg.repo_root)
        except SectionFileError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        with tempfile.TemporaryDirectory() as tmp:
            paths: list[Path] = []
            for upload in files:
                name = Path(upload.filename or "").name
                if not name:
                    raise HTTPException(status_code=400, detail="У файла нет имени.")
                content = await upload.read()
                if len(content) > MAX_BYTES:
                    raise HTTPException(status_code=400, detail=f"{name}: больше 32 МБ.")
                (Path(tmp) / name).write_bytes(content)
                paths.append(Path(tmp) / name)
            try:
                record = await run_in_threadpool(
                    section_return.receive, cfg.repo_root, paths, by, of
                )
            except SectionFileError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        return _section_view(record)

    def _section_record(number: int) -> dict[str, Any]:
        try:
            return section_return.load(cfg.repo_root, number)
        except SectionFileError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/section/returns/{number}", response_model=WorkReturn)
    def api_section_return(number: int) -> WorkReturn:
        return _section_view(_section_record(number))

    @app.get("/api/section/returns/{number}/file/{name}")
    def api_section_return_file(number: int, name: str) -> FileResponse:
        try:
            return _file_response(section_return.file_of(cfg.repo_root, number, name))
        except SectionFileError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/section/returns/{number}/dismiss", response_model=WorkReturn)
    def api_dismiss_section_return(number: int, request: Request) -> WorkReturn:
        try:
            record = section_return.dismiss(cfg.repo_root, number, _principal(request).name)
        except SectionFileError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return _section_view(record)

    @app.post("/api/section/returns/{number}/apply", response_model=JobRecord)
    async def api_apply_section_return(
        number: int, payload: SectionApplyRequest, request: Request
    ) -> JobRecord:
        """Write the edit into the table and rebuild the section's package alone, as one job."""
        record = _section_record(number)
        section = sections.by_key(record["section"], cfg.repo_root)
        if record["applied"]:
            raise HTTPException(status_code=409, detail="Эта правка уже внесена.")
        principal = _principal(request)
        by = principal.name

        def alone(before: Callable[[], object]) -> dict[str, Any]:
            """No programs of the object's own: the table, the files and, where the part
            goes into a package, that package made anew from the tables."""
            pkg = package_bom.from_tables(cfg.repo_root, section)

            def work() -> list[str]:
                before()
                if not pkg:
                    return []
                return package_bom.rebuild(cfg.repo_root, cfg.status_base_url, only=pkg)

            return {"packages_rebuilt": run_rebuild_transaction(cfg.repo_root, work)}

        def run(cb: Callable[[int, str], None]) -> dict[str, Any]:
            result = section_return.apply(
                cfg.repo_root,
                number,
                by,
                alone
                if not section.package or not own_programs(cfg.repo_root, section.package)
                else lambda before: refresh_eh_derived_artifacts(
                    repo_root=cfg.repo_root,
                    freecad_cmd=cfg.freecad_cmd,
                    blender_cmd=cfg.blender_cmd,
                    status_base_url=cfg.status_base_url,
                    only_package=section.package,
                    before_rebuild=before,
                    bump_versions=True,
                    progress_cb=cb,
                ),
                remove=payload.remove_missing,
            )
            meets = result["record"]["difference"].get("clashes", [])
            if meets:  # the edit is in; what it ran into is the ГИП's to decide
                issue_store.create_issue(
                    cfg.wip_dir,
                    principal,
                    title=f"Пересечения после правки раздела «{section.name}»",
                    description="\n".join(meets)
                    + f"\n\nВозврат {number}, вернул: {record['by']}. Правка внесена.",
                    client_id=f"clash-return-{number}",
                )
            return {"packages_rebuilt": result["packages_rebuilt"]}

        return job_queue.enqueue(
            kind="apply_section_return",
            title=f"{section.name}: внести правку и пересобрать листы"
            + (" и пакет" if package_bom.of(cfg.repo_root, section) else ""),
            resource="cpu",
            fn=run,
        )

    # --- the base back from its author

    def _base_record(number: int) -> dict[str, Any]:
        try:
            return base_return.load(cfg.repo_root, number)
        except base_return.BaseReturnError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/base/returns/{number}/view", response_model=WorkReturn)
    def api_base_return_view(number: int) -> WorkReturn:
        return _base_view(_base_record(number))

    @app.post("/api/base/returns/{number}/dismiss", response_model=WorkReturn)
    def api_dismiss_base_return(number: int, request: Request) -> WorkReturn:
        try:
            record = base_return.dismiss(cfg.repo_root, number, _principal(request).name)
        except base_return.BaseReturnError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return _base_view(record)

    @app.post("/api/base/returns/{number}/apply", response_model=JobRecord)
    async def api_apply_base_return(
        number: int, payload: BaseApplyRequest, request: Request
    ) -> JobRecord:
        """Write the returned file's edits into the base and rebuild what they touch."""
        if not payload.confirm_base_geometry:
            raise HTTPException(status_code=428, detail=BASE_GEOMETRY_CONFIRM_DETAIL)
        record = _base_record(number)
        if record.get("applied"):
            raise HTTPException(status_code=409, detail="Эта правка уже внесена.")
        by = _principal(request).name

        def run(cb: Callable[[int, str], None]) -> dict[str, Any]:
            # compared anew: what is written is what the base and the table say now
            base_return.compare_again(
                cfg.repo_root, resolve_freecad_python(cfg.freecad_cmd), number
            )
            result = base_return.apply(
                cfg.repo_root,
                cfg.freecad_cmd,
                cfg.blender_cmd,
                cfg.status_base_url,
                number,
                by,
                with_new_openings=payload.windows,
                take=payload.new,
                remove=[] if payload.remove_missing else None,
                progress_cb=cb,
            )
            return {
                "packages_rebuilt": result["packages_rebuilt"],
                "points_off": result.get("points_off", []),
            }

        return job_queue.enqueue(
            kind="apply_base_return",
            title="Дом и участок: внести правку и пересобрать",
            resource="gpu",  # the house's views and the plot are rendered again
            fn=run,
        )
