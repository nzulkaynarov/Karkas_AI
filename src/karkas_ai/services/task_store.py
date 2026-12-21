"""Assignments (plan package 2.6): one path for any work, in six steps.

Задание → Исходные → Работа → Результат → Проверка → Утверждение. The issuer writes the
task and names its inputs; the assignee confirms receiving the inputs at their versions,
works, and hands in a result as a version; calculation checks it; the approver approves or
returns it. An approved result is part of the object's documents with who made it, who
entered it and who approved it.

Records live in PostgreSQL (``tasks``, ``task_results``, ``task_events``); result files on
disk under ``02_WORK_IN_PROGRESS/tasks/<id>/v<N>/``.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, RowMapping, func, insert, select, update

from karkas_ai.db import transaction
from karkas_ai.db.schema import task_events, task_results, tasks
from karkas_ai.glossary import DOMAIN_NAMES, PACKAGE_NAMES, package_name
from karkas_ai.models import (
    ApprovedResult,
    TaskBoard,
    TaskCheck,
    TaskCreateRequest,
    TaskDetail,
    TaskEvent,
    TaskInputSpec,
    TaskInputState,
    TaskParty,
    TaskResult,
    TaskResultFile,
    TaskStageInfo,
    TaskSummary,
)
from karkas_ai.services import issue_store, team
from karkas_ai.services.auth import Principal
from karkas_ai.services.object_template import ObjectTemplate, TemplateTask
from scripts.verify_bom import verify_bom_workbook

logger = logging.getLogger(__name__)

TASKS_DIRNAME = "tasks"
AI_PARTY = "ai:gip"
# Team access levels that may approve an assignment.
APPROVERS = {"lead", "section", "reviewer"}
AI_LABEL = "ИИ-ГИП"
MAX_RESULT_BYTES = 200 * 1024 * 1024
_SAFE_NAME = re.compile(r"[^\w.\-() ]+", re.UNICODE)

STATE_LABELS = {
    "inputs": "Ждём подтверждения исходных",
    "work": "В работе",
    "check_failed": "Проверка не прошла",
    "approval": "На утверждении",
    "approved": "Утверждено",
}
# Index of the current step in Задание · Исходные · Работа · Результат · Проверка · Утверждение
STATE_STEP = {"inputs": 1, "work": 2, "check_failed": 4, "approval": 5, "approved": 6}


class TaskNotFoundError(LookupError):
    """No assignment with this id."""


class TaskError(ValueError):
    """The action is not possible now; the message says why, in plain words."""


class TaskForbiddenError(PermissionError):
    """The participant may not take this step."""


@dataclass(frozen=True)
class TaskContext:
    """Where the inputs of assignments live, and the object's template."""

    wip_dir: Path
    master_context_dir: Path
    base_geometry_dir: Path
    deliverables_dir: Path
    template: ObjectTemplate

    @property
    def files_root(self) -> Path:
        return self.wip_dir / TASKS_DIRNAME


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


# --- Parties -------------------------------------------------------------------------


def party_label(key: str) -> str:
    if key == AI_PARTY:
        return AI_LABEL
    try:
        return issue_store.party_label(key)
    except issue_store.IssueValidationError as exc:
        raise TaskError(f"Неизвестный участник: {key}.") from exc


def _party(key: str | None) -> TaskParty | None:
    return TaskParty(key=key, label=party_label(key)) if key else None


def list_parties() -> list[TaskParty]:
    keys = [p.key for p in issue_store.list_parties()] + [AI_PARTY]
    return [TaskParty(key=k, label=party_label(k)) for k in keys]


def section_label(code: str) -> str:
    """People's name of a section: the glossary's, or one the object added."""
    return DOMAIN_NAMES.get(code) or team.section_names().get(code, code)


def open_task_count(party: str) -> int:
    """Assignments given to this party and not approved yet."""
    with transaction() as conn:
        return int(
            conn.execute(
                select(func.count()).where(tasks.c.assignee == party, tasks.c.state != "approved")
            ).scalar_one()
        )


def _acts_as(principal: Principal, party: str) -> bool:
    """The ГИП acts for anyone (and is recorded as the one who entered it)."""
    return principal.role == "gip" or party in issue_store.principal_parties(principal)


def _who(principal: Principal) -> str:
    """What the records keep as the actor's role: a non-human actor by its own party."""
    return principal.party or principal.role


# --- Inputs --------------------------------------------------------------------------

INPUT_KINDS = ("passport", "house_model", "package", "task")


def _file_version(path: Path) -> str | None:
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()[:8]


def _package_version(ctx: TaskContext, pkg: str) -> str | None:
    meta = ctx.deliverables_dir / pkg / "package_meta.json"
    if not meta.is_file():
        return None
    data = json.loads(meta.read_text(encoding="utf-8"))
    version = (
        data.get("current_version") or data.get("approved_version") or data.get("draft_version")
    )
    return str(version) if version else None


def input_key(spec: TaskInputSpec | dict[str, Any]) -> str:
    kind = spec.kind if isinstance(spec, TaskInputSpec) else spec["kind"]
    ref = spec.ref if isinstance(spec, TaskInputSpec) else spec.get("ref")
    return f"{kind}:{ref}" if ref else kind


def _resolve_input(ctx: TaskContext, conn: Connection, spec: dict[str, Any]) -> TaskInputState:
    kind, ref = spec["kind"], spec.get("ref")
    key = input_key(spec)
    if kind == "passport":
        version = _file_version(ctx.master_context_dir / "project_passport.md")
        return TaskInputState(
            key=key, kind=kind, label="Паспорт объекта", version=version, link="/source"
        )
    if kind == "house_model":
        version = _file_version(ctx.base_geometry_dir / "dream_home.ifc")
        return TaskInputState(
            key=key, kind=kind, label="Модель дома по обмерам", version=version, link="/model"
        )
    if kind == "package" and ref:
        return TaskInputState(
            key=key,
            kind=kind,
            ref=ref,
            label=f"Пакет «{package_name(ref)}»",
            version=_package_version(ctx, ref),
            link=f"/documents/{ref}",
        )
    if kind == "task" and ref:
        source = conn.execute(select(tasks).where(tasks.c.template_key == ref)).mappings().first()
        template_task = ctx.template.task(ref)
        title = source["title"] if source else (template_task.title if template_task else ref)
        version = None
        if source is not None:
            approved = conn.execute(
                select(func.max(task_results.c.version)).where(
                    task_results.c.task_id == source["id"], task_results.c.status == "approved"
                )
            ).scalar()
            version = f"v{approved}" if approved else None
        return TaskInputState(
            key=key,
            kind=kind,
            ref=ref,
            label=f"Результат задания «{title}»",
            version=version,
            link=f"/tasks/{source['id']}" if source else None,
        )
    raise TaskError(f"Неизвестный вид исходных: {key}.")


def _inputs_now(ctx: TaskContext, conn: Connection, row: RowMapping) -> list[TaskInputState]:
    confirmed: dict[str, str] = row["inputs_confirmed"] or {}
    out = []
    for spec in row["inputs"]:
        state = _resolve_input(ctx, conn, spec)
        state.confirmed_version = confirmed.get(state.key)
        state.changed = (
            state.confirmed_version is not None and state.confirmed_version != state.version
        )
        out.append(state)
    return out


def _validate_inputs(specs: list[TaskInputSpec], ctx: TaskContext) -> list[dict[str, Any]]:
    out = []
    for spec in specs:
        if spec.kind not in INPUT_KINDS:
            raise TaskError(f"Неизвестный вид исходных: {spec.kind}.")
        if spec.kind in {"package", "task"} and not spec.ref:
            raise TaskError("Для пакета или результата задания укажите, какой именно.")
        if spec.kind == "package" and spec.ref not in PACKAGE_NAMES:
            raise TaskError(f"Нет такого пакета: {spec.ref}.")
        if spec.kind == "task" and ctx.template.task(spec.ref or "") is None:
            raise TaskError(f"В шаблоне объекта нет задания «{spec.ref}».")
        out.append({"kind": spec.kind, **({"ref": spec.ref} if spec.ref else {})})
    return out


# --- Checks by calculation -----------------------------------------------------------

CheckFn = Callable[[list[Path], list[TaskInputState]], tuple[bool, str]]


def _check_files(files: list[Path], _inputs: list[TaskInputState]) -> tuple[bool, str]:
    return (bool(files), f"Файлов: {len(files)}" if files else "Нет ни одного файла")


def _check_inputs(_files: list[Path], inputs: list[TaskInputState]) -> tuple[bool, str]:
    changed = [i.label for i in inputs if i.changed]
    missing = [i.label for i in inputs if i.confirmed_version is None]
    if missing:
        return False, "Получение не подтверждено: " + ", ".join(missing)
    if changed:
        return False, "Изменились после получения: " + ", ".join(changed)
    return True, "Все исходные действующие"


def _check_pdf(files: list[Path], _inputs: list[TaskInputState]) -> tuple[bool, str]:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    pdfs = [f for f in files if f.suffix.lower() == ".pdf"]
    if not pdfs:
        return False, "В результате нет PDF"
    bad = []
    for pdf in pdfs:
        try:
            if not PdfReader(str(pdf)).pages:
                bad.append(pdf.name)
        except (PdfReadError, OSError, ValueError):
            bad.append(pdf.name)
    return (not bad, "Не открываются: " + ", ".join(bad) if bad else f"PDF: {len(pdfs)}")


def _check_bom(files: list[Path], _inputs: list[TaskInputState]) -> tuple[bool, str]:
    books = [f for f in files if f.suffix.lower() == ".xlsx"]
    if not books:
        return False, "В результате нет ведомости материалов (.xlsx)"
    problems = []
    for book in books:
        try:
            result = verify_bom_workbook(book)
        except Exception as exc:  # noqa: BLE001 — a broken workbook is a failed check
            problems.append(f"{book.name}: не открывается ({exc.__class__.__name__})")
            continue
        problems.extend(f"{book.name}: {e}" for e in result.errors)
    return (not problems, "; ".join(problems[:3]) if problems else f"Ведомостей: {len(books)}")


CHECKS: dict[str, tuple[str, CheckFn]] = {
    "result_files": ("К результату приложены файлы", _check_files),
    "inputs_current": ("Исходные не менялись после получения", _check_inputs),
    "pdf_readable": ("Чертежи и схемы в PDF открываются", _check_pdf),
    "bom_formulas": ("Ведомость материалов без ошибок в формулах", _check_bom),
    # Checked from the result's views (see run_checks), not from its files alone.
    "room_views": ("Есть вид каждой комнаты и дома с улицы", _check_files),
    # Checked against the model now (the caller passes it in `live`, see run_checks).
    "model_sizes": ("Размеры стен и проёмов в модели не менялись", _check_files),
}

#: Checks the caller computes from the live model; without it they do not pass.
LIVE_CHECKS = {"model_sizes"}

LiveChecks = dict[str, tuple[bool, str]]


def _check_views(views: dict[str, Any] | None) -> tuple[bool, str]:
    items = (views or {}).get("items") or {}
    missing = list((views or {}).get("missing") or [])
    if not items and not missing:
        return False, "Виды комнат не сданы"
    if missing:
        return False, "Нет вида: " + ", ".join(missing)
    return True, f"Видов: {len(items)}"


def run_checks(
    names: list[str],
    files: list[Path],
    inputs: list[TaskInputState],
    views: dict[str, Any] | None = None,
    live: LiveChecks | None = None,
) -> list[TaskCheck]:
    out = []
    for name in names:
        label, fn = CHECKS[name]
        if name in LIVE_CHECKS:
            ok, detail = (live or {}).get(name, (False, "Модель сейчас не проверить"))
        elif name == "room_views":
            ok, detail = _check_views(views)
        else:
            ok, detail = fn(files, inputs)
        out.append(TaskCheck(key=name, label=label, ok=ok, detail=detail))
    return out


# --- Row mapping ---------------------------------------------------------------------


def _summary_fields(
    ctx: TaskContext, row: RowMapping, principal: Principal | None
) -> dict[str, Any]:
    ball = row["ball_party"]
    return {
        "id": row["id"],
        "title": row["title"],
        "domain": row["domain"],
        "domain_label": section_label(row["domain"]),
        "stage": ctx.template.resolve_stage(row["stage"]),
        "stage_label": ctx.template.stage_name(ctx.template.resolve_stage(row["stage"])),
        "template_key": row["template_key"],
        "assignee": _party(row["assignee"]),
        "approver": _party(row["approver"]),
        "state": row["state"],
        "state_label": STATE_LABELS[row["state"]],
        "step": STATE_STEP[row["state"]],
        "due_date": row["due_date"].isoformat() if row["due_date"] else None,
        "ball": _party(ball),
        "my_turn": bool(principal and ball and ball in issue_store.principal_parties(principal)),
        "updated_at": row["updated_at"].isoformat(),
    }


def _result(row: RowMapping, task_id: int) -> TaskResult:
    entered = row["entered_by_name"]
    if row["entered_by_role"] == AI_PARTY:
        how = f"Подготовил {AI_LABEL}"
    elif row["made_by"] == entered:
        how = "Сдан в портале"
    else:
        how = f"Внёс {entered}"
        if row["received_via"]:
            how += " · получено " + received_text(row["received_via"], row["received_on"])
    return TaskResult(
        version=row["version"],
        note=row["note"],
        made_by=row["made_by"],
        entered_by=entered,
        how=how,
        files=[
            TaskResultFile(
                name=f["name"],
                size=f["size"],
                url=f"/api/tasks/{task_id}/results/{row['version']}/files/{f['name']}",
            )
            for f in row["files"]
        ],
        checks=[TaskCheck.model_validate(c) for c in row["checks"]],
        status=row["status"],
        return_note=row["return_note"],
        submitted_at=row["submitted_at"].isoformat(),
        approved_by=row["approved_by"],
        approved_at=_iso(row["approved_at"]),
    )


def _event(
    conn: Connection, task_id: int, principal: Principal, kind: str, body: str = "", **data: Any
) -> None:
    conn.execute(
        insert(task_events).values(
            task_id=task_id,
            kind=kind,
            author_name=principal.name,
            author_role=_who(principal),
            body=body,
            data=data,
        )
    )


def _load(conn: Connection, task_id: int, *, lock: bool = False) -> RowMapping:
    query = select(tasks).where(tasks.c.id == task_id)
    if lock:
        query = query.with_for_update()
    row = conn.execute(query).mappings().first()
    if row is None:
        raise TaskNotFoundError(f"Задание №{task_id} не найдено.")
    return row


def _detail(
    ctx: TaskContext, conn: Connection, row: RowMapping, principal: Principal | None
) -> TaskDetail:
    results = [
        _result(r, row["id"])
        for r in conn.execute(
            select(task_results)
            .where(task_results.c.task_id == row["id"])
            .order_by(task_results.c.version.desc())
        ).mappings()
    ]
    events = [
        TaskEvent(
            id=e["id"],
            kind=e["kind"],
            author_name=e["author_name"],
            author_role=e["author_role"],
            body=e["body"],
            data=e["data"],
            created_at=e["created_at"].isoformat(),
        )
        for e in conn.execute(
            select(task_events).where(task_events.c.task_id == row["id"]).order_by(task_events.c.id)
        ).mappings()
    ]
    state = row["state"]
    assignee_ok = principal is not None and _acts_as(principal, row["assignee"])
    enter_ok = (
        principal is not None
        and state != "approved"
        and row["assignee"] != AI_PARTY
        and _may_enter_for(principal, row["assignee"])
    )
    approver_ok = principal is not None and row["approver"] in issue_store.principal_parties(
        principal
    )
    return TaskDetail(
        **_summary_fields(ctx, row, principal),
        ai_class=row["ai_class"],
        latest_version=results[0].version if results else None,
        brief=row["brief"],
        issued_by=row["issued_by_name"],
        work_hint=row["work_hint"],
        work_link=row["work_link"],
        inputs=_inputs_now(ctx, conn, row),
        inputs_confirmed_at=_iso(row["inputs_confirmed_at"]),
        inputs_confirmed_by=row["inputs_confirmed_by"],
        check_names=list(row["checks"]),
        results=results,
        events=events,
        can_confirm_inputs=assignee_ok and state in {"inputs", "work", "check_failed"},
        can_submit=assignee_ok and state in {"work", "check_failed", "approval"},
        can_decide=approver_ok and state == "approval",
        can_enter_for=enter_ok,
        views_required="room_views" in row["checks"],
    )


# --- Queries -------------------------------------------------------------------------


def list_tasks(
    ctx: TaskContext,
    principal: Principal | None,
    *,
    stage: str | None = None,
    mine: bool = False,
) -> list[TaskSummary]:
    with transaction() as conn:
        query = select(tasks).order_by(tasks.c.id)
        if stage:
            query = query.where(tasks.c.stage.in_(ctx.template.stage_aliases(stage)))
        if mine and principal is not None:
            query = query.where(tasks.c.ball_party.in_(issue_store.principal_parties(principal)))
        rows = list(conn.execute(query).mappings())
        latest = dict(
            conn.execute(
                select(task_results.c.task_id, func.max(task_results.c.version)).group_by(
                    task_results.c.task_id
                )
            ).all()
        )
    return [
        TaskSummary(**_summary_fields(ctx, r, principal), latest_version=latest.get(r["id"]))
        for r in rows
    ]


def get_task(ctx: TaskContext, task_id: int, principal: Principal | None) -> TaskDetail:
    with transaction() as conn:
        return _detail(ctx, conn, _load(conn, task_id), principal)


def board(ctx: TaskContext) -> TaskBoard:
    with transaction() as conn:
        rows = list(conn.execute(select(tasks.c.stage, tasks.c.state, tasks.c.template_key)).all())
        input_kinds = [
            _resolve_input(ctx, conn, {"kind": "passport"}),
            _resolve_input(ctx, conn, {"kind": "house_model"}),
            *[_resolve_input(ctx, conn, {"kind": "package", "ref": p}) for p in PACKAGE_NAMES],
            *[
                _resolve_input(ctx, conn, {"kind": "task", "ref": t.key})
                for t in ctx.template.tasks
            ],
        ]
    issued_keys = {r.template_key for r in rows if r.template_key}
    resolved = [(ctx.template.resolve_stage(r.stage), r.state) for r in rows]
    stages = []
    for key, name in ctx.template.stages:
        template_tasks = [t for t in ctx.template.tasks if t.stage == key]
        stages.append(
            TaskStageInfo(
                key=key,
                name=name,
                template_tasks=len(template_tasks),
                issued=sum(1 for stage, _ in resolved if stage == key),
                approved=sum(1 for stage, st in resolved if stage == key and st == "approved"),
                not_issued=[t.title for t in template_tasks if t.key not in issued_keys],
            )
        )
    return TaskBoard(
        template_name=ctx.template.name,
        stages=stages,
        parties=list_parties(),
        input_kinds=input_kinds,
        checks=[TaskCheck(key=k, label=label, ok=True) for k, (label, _) in CHECKS.items()],
    )


def approved_results(ctx: TaskContext) -> list[ApprovedResult]:
    with transaction() as conn:
        rows = conn.execute(
            select(task_results, tasks.c.title, tasks.c.domain)
            .join(tasks, tasks.c.id == task_results.c.task_id)
            .where(task_results.c.status == "approved")
            .order_by(task_results.c.approved_at.desc())
        ).mappings()
        out = []
        for r in rows:
            result = _result(r, r["task_id"])
            out.append(
                ApprovedResult(
                    task_id=r["task_id"],
                    task_title=r["title"],
                    domain_label=section_label(r["domain"]),
                    version=result.version,
                    made_by=result.made_by,
                    entered_by=result.entered_by,
                    how=result.how,
                    approved_by=result.approved_by or "",
                    approved_at=result.approved_at or "",
                    files=result.files,
                )
            )
    return out


def result_file(ctx: TaskContext, task_id: int, version: int, name: str) -> Path:
    with transaction() as conn:
        row = conn.execute(
            select(task_results.c.files).where(
                task_results.c.task_id == task_id, task_results.c.version == version
            )
        ).first()
    if row is None or name not in {f["name"] for f in row.files}:
        raise TaskNotFoundError("Файл не найден.")
    path = ctx.files_root / str(task_id) / f"v{version}" / name
    if not path.is_file():
        raise TaskNotFoundError("Файл не найден.")
    return path


# --- Steps ---------------------------------------------------------------------------


def _insert_task(
    conn: Connection,
    principal: Principal,
    *,
    title: str,
    brief: str,
    domain: str,
    stage: str,
    assignee: str,
    approver: str,
    due: date | None,
    inputs: list[dict[str, Any]],
    checks: list[str],
    template_key: str | None = None,
    work_hint: str = "",
    work_link: str = "",
    ai_class: str | None = None,
) -> int:
    task_id = conn.execute(
        insert(tasks)
        .values(
            title=title.strip(),
            brief=brief.strip(),
            domain=domain,
            stage=stage,
            template_key=template_key,
            assignee=assignee,
            approver=approver,
            issued_by_name=principal.name,
            issued_by_role=_who(principal),
            due_date=due,
            state="inputs" if inputs else "work",
            ball_party=assignee,
            inputs=inputs,
            checks=checks,
            work_hint=work_hint,
            work_link=work_link,
            ai_class=ai_class,
        )
        .returning(tasks.c.id)
    ).scalar_one()
    _event(conn, task_id, principal, "issued", brief.strip(), assignee=assignee)
    return int(task_id)


def _validate_common(
    ctx: TaskContext, domain: str, stage: str, parties: list[str], checks: list[str]
) -> str:
    """Check what an assignment names; returns its stage as the template calls it now."""
    if domain not in DOMAIN_NAMES and domain not in team.section_names():
        raise TaskError(f"Нет такого раздела: {domain}.")
    stage = ctx.template.resolve_stage(stage)
    if stage not in ctx.template.stage_keys():
        raise TaskError(f"Нет такой стадии: {stage}.")
    for party in parties:
        party_label(party)
    unknown = [c for c in checks if c not in CHECKS]
    if unknown:
        raise TaskError("Неизвестная проверка: " + ", ".join(unknown))
    return stage


def create_task(ctx: TaskContext, principal: Principal, req: TaskCreateRequest) -> TaskDetail:
    if principal.role != "gip":
        raise TaskForbiddenError("Выдать задание может ГИП.")
    stage = _validate_common(ctx, req.domain, req.stage, [req.assignee, req.approver], req.checks)
    if not req.approver.startswith("role:") and team.member_access(req.approver) not in APPROVERS:
        raise TaskError("Утверждает тот, кто ведёт объект или раздел, или проверяет.")
    due = date.fromisoformat(req.due_date) if req.due_date else None
    inputs = _validate_inputs(req.inputs, ctx)
    with transaction() as conn:
        task_id = _insert_task(
            conn,
            principal,
            title=req.title,
            brief=req.brief,
            domain=req.domain,
            stage=stage,
            assignee=req.assignee,
            approver=req.approver,
            due=due,
            inputs=inputs,
            checks=req.checks,
        )
        return _detail(ctx, conn, _load(conn, task_id), principal)


def issue_stage(ctx: TaskContext, principal: Principal, stage: str) -> list[TaskSummary]:
    """Issue the stage's assignments from the object template (those not issued yet)."""
    if principal.role != "gip":
        raise TaskForbiddenError("Выдать задания стадии может ГИП.")
    stage = ctx.template.resolve_stage(stage)
    if stage not in ctx.template.stage_keys():
        raise TaskError(f"Нет такой стадии: {stage}.")
    todo: list[TemplateTask] = [t for t in ctx.template.tasks if t.stage == stage]
    with transaction() as conn:
        issued = set(
            conn.execute(
                select(tasks.c.template_key).where(tasks.c.template_key.is_not(None))
            ).scalars()
        )
        for t in todo:
            if t.key in issued:
                continue
            _validate_common(ctx, t.domain, t.stage, [t.assignee, t.approver], t.checks)
            _insert_task(
                conn,
                principal,
                title=t.title,
                brief=t.brief,
                domain=t.domain,
                stage=t.stage,
                assignee=t.assignee,
                approver=t.approver,
                due=None,
                inputs=_validate_inputs([TaskInputSpec(**i) for i in t.inputs], ctx),
                checks=t.checks,
                template_key=t.key,
                work_hint=t.work_hint,
                work_link=t.work_link,
            )
    return list_tasks(ctx, principal, stage=stage)


def confirm_inputs(
    ctx: TaskContext, task_id: int, principal: Principal, proxy: ProxyMark | None = None
) -> TaskDetail:
    """The assignee confirms receiving the inputs at their current versions."""
    with transaction() as conn:
        row = _load(conn, task_id, lock=True)
        if not _acts_as(principal, row["assignee"]):
            raise TaskForbiddenError("Подтвердить получение исходных может исполнитель.")
        if row["state"] not in {"inputs", "work", "check_failed"}:
            raise TaskError("Исходные подтверждаются до сдачи результата на утверждение.")
        inputs = _inputs_now(ctx, conn, row)
        missing = [i.label for i in inputs if i.version is None]
        if missing:
            raise TaskError("Исходные ещё не готовы: " + ", ".join(missing) + ".")
        versions = {i.key: i.version for i in inputs}
        state = "work" if row["state"] == "inputs" else row["state"]
        conn.execute(
            update(tasks)
            .where(tasks.c.id == task_id)
            .values(
                inputs_confirmed=versions,
                inputs_confirmed_at=_now(),
                inputs_confirmed_by=proxy.for_label if proxy else principal.name,
                state=state,
                updated_at=_now(),
            )
        )
        _event(
            conn,
            task_id,
            principal,
            "inputs_confirmed",
            versions=versions,
            **({"proxy": proxy.data()} if proxy else {}),
        )
        return _detail(ctx, conn, _load(conn, task_id), principal)


def safe_name(name: str) -> str:
    base = Path(name).name.strip()
    clean = _SAFE_NAME.sub("_", base).strip(" .")
    if not clean:
        raise TaskError("У файла нет имени.")
    return clean[:120]


def submit_result(
    ctx: TaskContext,
    task_id: int,
    principal: Principal,
    *,
    files: list[tuple[str, bytes]],
    note: str = "",
    made_by: str | None = None,
    trace_id: str | None = None,
    proxy: ProxyMark | None = None,
    views: dict[str, Any] | None = None,
    live: LiveChecks | None = None,
) -> TaskDetail:
    """Hand in a result version; calculation checks it and passes the move on."""
    if not files:
        raise TaskError("Приложите хотя бы один файл результата.")
    if sum(len(data) for _, data in files) > MAX_RESULT_BYTES:
        raise TaskError("Результат больше 200 МБ: разделите его.")
    names = [safe_name(n) for n, _ in files]
    if len(set(names)) != len(names):
        raise TaskError("Имена файлов результата повторяются.")
    with transaction() as conn:
        row = _load(conn, task_id, lock=True)
        if not _acts_as(principal, row["assignee"]):
            raise TaskForbiddenError("Сдать результат может исполнитель.")
        if row["state"] == "inputs":
            raise TaskError("Сначала подтвердите получение исходных.")
        if row["state"] == "approved":
            raise TaskError("Задание уже утверждено.")
        maker = (made_by or "").strip() or principal.name
        own = {issue_store.principal_party(principal), *principal.acts_for}
        if row["assignee"] not in own and maker == principal.name:
            # Entered for someone else: who made it must be named.
            maker = party_label(row["assignee"])
        version = (
            conn.execute(
                select(func.max(task_results.c.version)).where(task_results.c.task_id == task_id)
            ).scalar()
            or 0
        ) + 1
        folder = ctx.files_root / str(task_id) / f"v{version}"
        if folder.exists():
            # Files without a record (a crash, or another database on this tree): keep them
            # aside rather than refuse the result or mix them into it.
            aside = ctx.files_root / "_orphaned" / f"{task_id}-v{version}-{_now():%Y%m%dT%H%M%S}"
            aside.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(folder), str(aside))
            logger.warning("Result folder without a record moved aside: %s -> %s", folder, aside)
        folder.mkdir(parents=True, exist_ok=False)
        try:
            stored = []
            for name, (_, data) in zip(names, files, strict=True):
                (folder / name).write_bytes(data)
                stored.append({"name": name, "size": len(data)})
            inputs = _inputs_now(ctx, conn, row)
            checks = run_checks(
                list(row["checks"]), [folder / n for n in names], inputs, views, live
            )
            passed = all(c.ok for c in checks)
            conn.execute(
                update(task_results)
                .where(task_results.c.task_id == task_id, task_results.c.status == "submitted")
                .values(status="superseded")
            )
            conn.execute(
                insert(task_results).values(
                    task_id=task_id,
                    version=version,
                    note=note.strip(),
                    made_by=maker,
                    entered_by_name=principal.name,
                    entered_by_role=_who(principal),
                    files=stored,
                    checks=[c.model_dump() for c in checks],
                    inputs={i.key: i.version for i in inputs},
                    trace_id=trace_id,
                    received_via=proxy.via if proxy else "",
                    received_on=proxy.on if proxy else None,
                    final_confirmed=proxy.final if proxy else None,
                    views=views or {},
                )
            )
            conn.execute(
                update(tasks)
                .where(tasks.c.id == task_id)
                .values(
                    state="approval" if passed else "check_failed",
                    ball_party=row["approver"] if passed else row["assignee"],
                    updated_at=_now(),
                )
            )
            _event(
                conn,
                task_id,
                principal,
                "result",
                note.strip(),
                version=version,
                made_by=maker,
                passed=passed,
                **({"proxy": proxy.data()} if proxy else {}),
            )
            return _detail(ctx, conn, _load(conn, task_id), principal)
        except Exception:
            shutil.rmtree(folder, ignore_errors=True)
            raise


def _latest_result(conn: Connection, task_id: int) -> RowMapping | None:
    return (
        conn.execute(
            select(task_results)
            .where(task_results.c.task_id == task_id)
            .order_by(task_results.c.version.desc())
            .limit(1)
        )
        .mappings()
        .first()
    )


def _require_approver(principal: Principal, row: RowMapping) -> None:
    if row["approver"] not in issue_store.principal_parties(principal):
        raise TaskForbiddenError(f"Решение по заданию принимает {party_label(row['approver'])}.")


def approve(
    ctx: TaskContext,
    task_id: int,
    principal: Principal,
    version: int,
    live: LiveChecks | None = None,
) -> TaskDetail:
    """The approver approves the latest version once the checks pass again now."""
    with transaction() as conn:
        row = _load(conn, task_id, lock=True)
        _require_approver(principal, row)
        latest = _latest_result(conn, task_id)
        if row["state"] != "approval" or latest is None:
            raise TaskError("Утверждать нечего: результат не сдан или не прошёл проверку.")
        if latest["version"] != version:
            raise TaskError(f"Есть более новая версия результата: v{latest['version']}.")
        folder = ctx.files_root / str(task_id) / f"v{version}"
        checks = run_checks(
            list(row["checks"]),
            [folder / f["name"] for f in latest["files"]],
            _inputs_now(ctx, conn, row),
            latest["views"],
            live,
        )
        failed = [c.label for c in checks if not c.ok]
        if failed:
            conn.execute(
                update(task_results)
                .where(task_results.c.id == latest["id"])
                .values(checks=[c.model_dump() for c in checks])
            )
            conn.execute(
                update(tasks)
                .where(tasks.c.id == task_id)
                .values(state="check_failed", ball_party=row["assignee"], updated_at=_now())
            )
            _event(conn, task_id, principal, "checks_failed", "; ".join(failed), version=version)
            return _detail(ctx, conn, _load(conn, task_id), principal)
        conn.execute(
            update(task_results)
            .where(task_results.c.id == latest["id"])
            .values(status="approved", approved_by=principal.name, approved_at=_now())
        )
        conn.execute(
            update(tasks)
            .where(tasks.c.id == task_id)
            .values(state="approved", ball_party=None, updated_at=_now())
        )
        _event(conn, task_id, principal, "approved", version=version)
        return _detail(ctx, conn, _load(conn, task_id), principal)


def return_for_rework(
    ctx: TaskContext, task_id: int, principal: Principal, note: str
) -> TaskDetail:
    if not note.strip():
        raise TaskError("Напишите, что доработать.")
    with transaction() as conn:
        row = _load(conn, task_id, lock=True)
        _require_approver(principal, row)
        if row["state"] != "approval":
            raise TaskError("Вернуть можно результат, который ждёт утверждения.")
        latest = _latest_result(conn, task_id)
        if latest is not None:
            conn.execute(
                update(task_results)
                .where(task_results.c.id == latest["id"])
                .values(status="returned", return_note=note.strip())
            )
        conn.execute(
            update(tasks)
            .where(tasks.c.id == task_id)
            .values(state="work", ball_party=row["assignee"], updated_at=_now())
        )
        _event(conn, task_id, principal, "returned", note.strip())
        return _detail(ctx, conn, _load(conn, task_id), principal)


# --- Entered for a participant without access (plan package 2.8) ---------------------

RECEIVED_VIA: dict[str, str] = {
    "telegram": "в Telegram",
    "whatsapp": "в WhatsApp",
    "email": "по почте",
    "paper": "на бумаге",
    "phone": "по телефону",
    "meeting": "на встрече",
}
_MONTHS = (
    "января",
    "февраля",
    "марта",
    "апреля",
    "мая",
    "июня",
    "июля",
    "августа",
    "сентября",
    "октября",
    "ноября",
    "декабря",
)


def received_text(via: str, on: date | None) -> str:
    text = RECEIVED_VIA.get(via, via)
    return f"{text}, {on.day} {_MONTHS[on.month - 1]}" if on else text


@dataclass(frozen=True)
class ProxyMark:
    """Who it is from, how and when it came; the one who entered it is the event's author."""

    for_party: str
    for_label: str
    via: str
    on: date | None
    final: bool | None = None

    def data(self) -> dict[str, Any]:
        return {
            "for": self.for_party,
            "for_label": self.for_label,
            "via": self.via,
            "on": self.on.isoformat() if self.on else None,
            "final": self.final,
            "received": received_text(self.via, self.on),
        }


PROXY_KINDS = ("result", "inputs", "question")


def _may_enter_for(principal: Principal, party: str) -> bool:
    own = {issue_store.principal_party(principal), *principal.acts_for}
    return party not in own and (principal.role == "gip" or party in principal.enters_for)


def enter_for(
    ctx: TaskContext,
    task_id: int,
    principal: Principal,
    kind: str,
    *,
    via: str,
    on: date | None,
    body: str = "",
    files: list[tuple[str, bytes]] | None = None,
    final: bool | None = None,
    made_by: str = "",
) -> TaskDetail:
    """Enter the assignee's result, receipt of inputs or question on their behalf."""
    if kind not in PROXY_KINDS:
        raise TaskError("Неизвестно, что вносится.")
    if via not in RECEIVED_VIA:
        raise TaskError("Укажите, как получено от участника.")
    if on is not None and on > date.today():
        raise TaskError("Дата получения ещё не наступила.")
    with transaction() as conn:
        row = _load(conn, task_id)
    party = row["assignee"]
    if party == AI_PARTY or not _may_enter_for(principal, party):
        raise TaskForbiddenError("Вносить за участника может его уполномоченный или ГИП.")
    mark = ProxyMark(party, party_label(party), via, on, final if kind == "result" else None)
    if kind == "inputs":
        return confirm_inputs(ctx, task_id, principal, proxy=mark)
    if kind == "result":
        if final is not True:
            raise TaskError("Отметьте, что участник подтвердил окончательный вариант.")
        return submit_result(
            ctx,
            task_id,
            principal,
            files=files or [],
            note=body,
            made_by=made_by.strip() or mark.for_label,
            proxy=mark,
        )
    if not body.strip():
        raise TaskError("Пустой вопрос.")
    return record_event(ctx, task_id, principal, "comment", body.strip(), proxy=mark.data())


def comment(ctx: TaskContext, task_id: int, principal: Principal, body: str) -> TaskDetail:
    if not body.strip():
        raise TaskError("Пустой вопрос.")
    return record_event(ctx, task_id, principal, "comment", body.strip())


def record_event(
    ctx: TaskContext, task_id: int, principal: Principal, kind: str, body: str = "", **data: Any
) -> TaskDetail:
    """A line in the assignment's history (a question, or why the ИИ-ГИП is waiting)."""
    with transaction() as conn:
        _load(conn, task_id)
        _event(conn, task_id, principal, kind, body, **data)
        return _detail(ctx, conn, _load(conn, task_id), principal)


def issue_to_ai(
    ctx: TaskContext,
    principal: Principal,
    *,
    title: str,
    brief: str,
    domain: str,
    stage: str,
    inputs: list[TaskInputSpec],
    ai_class: str,
    approver: str | None = None,
) -> TaskDetail:
    """An instruction to the ИИ-ГИП: an assignment like any other, approved by who gave it
    (a standing instruction names its approver from the object template)."""
    approver = approver or issue_store.principal_party(principal)
    checks = ["result_files", "inputs_current"]
    stage = _validate_common(ctx, domain, stage, [AI_PARTY, approver], checks)
    with transaction() as conn:
        task_id = _insert_task(
            conn,
            principal,
            title=title,
            brief=brief,
            domain=domain,
            stage=stage,
            assignee=AI_PARTY,
            approver=approver,
            due=None,
            inputs=_validate_inputs(inputs, ctx),
            checks=checks,
            work_hint=f"Делает {AI_LABEL}: готовит ответ по исходным и сдаёт его версией.",
            ai_class=ai_class,
        )
        return _detail(ctx, conn, _load(conn, task_id), principal)


def latest_trace(task_id: int) -> tuple[str | None, str]:
    """Langfuse trace of the latest result and the assignment's kind of instruction."""
    with transaction() as conn:
        row = _load(conn, task_id)
        latest = _latest_result(conn, task_id)
    return (latest["trace_id"] if latest is not None else None), row["ai_class"] or ""
