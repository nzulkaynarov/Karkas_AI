"""Assignments (plan packages 2.6, 3.2): one path for any work, in the eight steps of the
reference process (docs/PROCESS.md).

Задание → Исходные → Работа → Результат → Расчёт → Проверка → Пакет → Подпись. The issuer
writes the task and names its inputs; the assignee confirms receiving the inputs at their
versions, works, and hands in a result as a version; calculation checks it; the approver
(never the author) admits it or returns it. Internal work ends there. Work signed from
outside goes as a package (the version, its inputs and checks, who did what) to the party
the template names, who signs or returns it; work signed with the stage result waits for
the stage package. A done result is part of the object's documents with who made it, who
entered it, who admitted it and who signed it.

Records live in PostgreSQL (``tasks``, ``task_results``, ``task_events``, ``signatures``);
result files on disk under ``02_WORK_IN_PROGRESS/tasks/<id>/v<N>/``.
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

from sqlalchemy import Connection, RowMapping, String, cast, func, insert, select, update

from karkas_ai.db import transaction
from karkas_ai.db.schema import signatures, task_events, task_results, tasks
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
    TaskMetrics,
    TaskParty,
    TaskResult,
    TaskResultFile,
    TaskRework,
    TaskSignature,
    TaskStageInfo,
    TaskSummary,
)
from karkas_ai.services import issue_store, team
from karkas_ai.services.auth import Principal
from karkas_ai.services.object_template import (
    INTERNAL,
    SIGNED_WITH_STAGE,
    ObjectTemplate,
    TemplateTask,
)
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
    "check_failed": "Расчёт не сошёлся",
    "approval": "Ждёт допуска",
    "approved": "Допущено",
    "signing": "Ждёт подписи",
    "signed": "Подписано",
}
# Index of the current step in the eight steps of the reference process: Задание · Исходные ·
# Работа · Результат · Расчёт · Проверка · Пакет · Подпись. Internal work has the first six.
STATE_STEP = {
    "inputs": 1,
    "work": 2,
    "check_failed": 4,
    "approval": 5,
    "approved": 6,
    "signing": 7,
    "signed": 8,
}
#: Nothing more is done on these: admitted internal work, admitted for the stage, signed.
DONE_STATES = ("approved", "signed")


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
    #: People whose sign-in is set up on the server (.env); team members are read from
    #: the records. Together they say whether a party has anyone but the one who asks.
    server_people: tuple[Principal, ...] = ()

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
                select(func.count()).where(
                    tasks.c.assignee == party, tasks.c.state.not_in(DONE_STATES)
                )
            ).scalar_one()
        )


def _acts_as(principal: Principal, party: str) -> bool:
    """The ГИП acts for anyone (and is recorded as the one who entered it)."""
    return principal.role == "gip" or party in issue_store.principal_parties(principal)


# --- No person behind a party: the ГИП stands in --------------------------------------

#: `signatures.received_via` of a decision the ГИП took for an outside party nobody in the
#: team signs as. The work never waits for a person who is not there; the record says so.
STAND_IN = "stand_in"


def _person(principal: Principal) -> str:
    if principal.member_id is not None:
        return f"member:{principal.member_id}"
    return f"user:{principal.role}:{principal.name}"


def _others(ctx: TaskContext, principal: Principal) -> list[Principal]:
    me = _person(principal)
    return [p for p in (*ctx.server_people, *team.active_principals()) if _person(p) != me]


def _stands_in(ctx: TaskContext, principal: Principal | None, party: str) -> bool:
    """The ГИП decides for a party nobody else answers for: absence does not stop the work."""
    return (
        principal is not None
        and principal.role == "gip"
        and not any(party in issue_store.principal_parties(p) for p in _others(ctx, principal))
    )


def _admits_alone(ctx: TaskContext, principal: Principal | None, party: str) -> bool:
    """The ГИП admits their own result only when nobody else could: no one else answers
    for the admitting party and no one else leads the object."""
    return (
        principal is not None
        and _stands_in(ctx, principal, party)
        and not any(p.role == "gip" for p in _others(ctx, principal))
    )


def absent_section_of(
    ctx: TaskContext, principal: Principal, assignee: str, latest: RowMapping
) -> str | None:
    """The section's name when nobody answers for it and the ГИП entered its result."""
    if (
        not assignee.startswith("domain:")
        or latest["entered_by_name"] != principal.name
        or latest["made_by"] != party_label(assignee)  # a named maker is a person
        or not _stands_in(ctx, principal, assignee)
    ):
        return None
    return party_label(assignee)


def absent_section_note(section: str) -> str:
    return f"Допустил результат, который сам внёс за раздел «{section}»: человека в разделе нет."


def stand_in_name(principal: Principal) -> str:
    """How the records name the one who decided for a party without a person."""
    return f"{principal.name} (за сторону: человека нет)"


def _who(principal: Principal) -> str:
    """What the records keep as the actor's role: a non-human actor by its own party."""
    return principal.party or principal.role


# --- Inputs --------------------------------------------------------------------------

INPUT_KINDS = ("passport", "house_model", "package", "task", "release", "returns")


def waiting_returns(repo_root: Path) -> list[dict[str, Any]]:
    """The returned files of the sections nobody has written in or left yet, the latest first."""
    from karkas_ai.services import section_return

    return [
        r for r in section_return.listing(repo_root) if not (r.get("applied") or r.get("dismissed"))
    ]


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
        if source is not None and source["state"] in DONE_STATES:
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
    if kind == "release":
        from karkas_ai.services import release

        made = release.listing(ctx.base_geometry_dir.parent)
        return TaskInputState(
            key=key,
            kind=kind,
            label="Последний выпуск",
            version=f"выпуск {made[0]['number']}" if made else None,
            link="/documents",
        )
    if kind == "returns":
        waiting = waiting_returns(ctx.base_geometry_dir.parent)
        return TaskInputState(
            key=key,
            kind=kind,
            label="Возвращённые файлы, которые ждут решения",
            version=", ".join(f"№ {r['number']}" for r in waiting) or "нет",
            link="/model?tab=files",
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
    # Retired with the editor inside the portal: kept for the results that recorded it.
    "model_sizes": ("Размеры стен и проёмов в модели не менялись", _check_files),
}

#: Checks no longer run: an assignment issued with one is checked without it.
RETIRED_CHECKS = {"model_sizes"}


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
) -> list[TaskCheck]:
    out = []
    for name in names:
        if name in RETIRED_CHECKS:
            continue
        label, fn = CHECKS[name]
        if name == "room_views":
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
        "steps": 6 if row["signed_by"] == INTERNAL else 8,
        "signed_by": row["signed_by"],
        "signed_by_label": ctx.template.signed_by_label(row["signed_by"]),
        "due_date": row["due_date"].isoformat() if row["due_date"] else None,
        "ball": _party(ball),
        "my_turn": bool(principal and ball and ball in issue_store.principal_parties(principal)),
        "updated_at": row["updated_at"].isoformat(),
    }


def _signature(row: RowMapping, template: ObjectTemplate | None = None) -> TaskSignature:
    if row["received_via"] == STAND_IN:
        how = f"Решил {row['entered_by_name']} за сторону: человека в команде нет"
    elif row["received_via"]:
        how = f"Внёс {row['entered_by_name']} · получено " + received_text(
            row["received_via"], row["received_on"]
        )
    else:
        how = "Подписал в портале"
    subject = row["subject"]
    return TaskSignature(
        signer=row["signer"],
        signer_label=(
            dict(template.signers).get(row["signer"], row["signer"]) if template else row["signer"]
        ),
        signer_name=row["signer_name"],
        decision=row["decision"],
        note=row["note"],
        entered_by=row["entered_by_name"],
        how=how,
        stand_in=row["received_via"] == STAND_IN,
        proof=[
            TaskResultFile(
                name=f["name"],
                size=f["size"],
                url=f"/api/signatures/{row['id']}/proof/{f['name']}",
            )
            for f in row["proof"]
        ]
        if subject
        else [],
        at=row["created_at"].isoformat(),
    )


def absent_sections(conn: Connection, task_id: int | None = None) -> dict[tuple[int, int], str]:
    """(assignment, version) -> the section without a person whose result the ГИП entered and
    admitted, as recorded at the admission: people who join later do not change it."""
    query = select(task_events.c.task_id, task_events.c.data).where(
        task_events.c.kind == "approved", task_events.c.data.has_key("absent_section")
    )
    if task_id is not None:
        query = query.where(task_events.c.task_id == task_id)
    return {
        (r.task_id, r.data["version"]): str(r.data["absent_section"]) for r in conn.execute(query)
    }


def _result(
    row: RowMapping,
    task_id: int,
    signature: TaskSignature | None = None,
    absent_section: str | None = None,
) -> TaskResult:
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
        absent_section=absent_section if row["status"] == "approved" else None,
        signature=signature,
    )


def _signatures_of(
    conn: Connection, task_id: int, template: ObjectTemplate
) -> dict[int, TaskSignature]:
    """The latest outside decision on each result version of an assignment."""
    out: dict[int, TaskSignature] = {}
    for r in conn.execute(
        select(signatures)
        .where(signatures.c.subject == f"task:{task_id}")
        .order_by(signatures.c.id)
    ).mappings():
        out[r["version"]] = _signature(r, template)
    return out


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


def _norm_fields(ctx: TaskContext, row: RowMapping) -> dict[str, Any]:
    tt = ctx.template.task(row["template_key"]) if row["template_key"] else None
    norm = ctx.template.norm(tt.norm) if tt and tt.norm else None
    if norm is None:
        return {}
    return {"norm_text": norm.text, "norm_ref": norm.ref, "norm_checked": norm.verified}


def _detail(
    ctx: TaskContext, conn: Connection, row: RowMapping, principal: Principal | None
) -> TaskDetail:
    signed = _signatures_of(conn, row["id"], ctx.template)
    absent = absent_sections(conn, row["id"])
    results = [
        _result(r, row["id"], signed.get(r["version"]), absent.get((row["id"], r["version"])))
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
        and state not in {*DONE_STATES, "signing"}
        and row["assignee"] != AI_PARTY
        and _may_enter_for(principal, row["assignee"])
    )
    approver_ok = principal is not None and (
        row["approver"] in issue_store.principal_parties(principal)
        or _stands_in(ctx, principal, row["approver"])
    )
    return TaskDetail(
        **_summary_fields(ctx, row, principal),
        ai_class=row["ai_class"],
        latest_version=results[0].version if results else None,
        brief=row["brief"],
        issued_by=row["issued_by_name"],
        work_hint=row["work_hint"],
        work_link=row["work_link"],
        **_norm_fields(ctx, row),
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
        **_sign_rights(row, principal),
    )


# --- Step 8: the outside signature ---------------------------------------------------


def _sign_rights(row: RowMapping, principal: Principal | None) -> dict[str, Any]:
    """Who may sign this result now: the outside party itself, or who enters for it."""
    signer = row["signed_by"]
    if signer in {SIGNED_WITH_STAGE, INTERNAL}:
        return {}
    member = team.signer_member(signer)
    rights: dict[str, Any] = {"signer_name": member["name"] if member else None}
    if row["state"] != "signing" or principal is None:
        return rights
    if member is None:
        # Nobody in the team signs as this party: the ГИП decides for it, on the record.
        rights["can_stand_in"] = principal.role == "gip"
        return rights
    rights["can_sign"], rights["can_enter_signature"] = team.sign_rights(member, principal)
    return rights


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
        returned = {
            r["task_id"]: r["return_note"]
            for r in conn.execute(
                select(task_results.c.task_id, task_results.c.return_note)
                .where(task_results.c.status == "returned")
                .order_by(task_results.c.version)
            ).mappings()
        }
    return [
        TaskSummary(
            **_summary_fields(ctx, r, principal),
            latest_version=latest.get(r["id"]),
            rework_note=returned.get(r["id"], "") if r["state"] == "work" else "",
        )
        for r in rows
    ]


def metrics(ctx: TaskContext, *, stage: str | None = None) -> TaskMetrics:
    """Э7: admission time (a version handed in → the approver's decision) and rework."""
    with transaction() as conn:
        query = select(tasks.c.id, tasks.c.title)
        if stage:
            query = query.where(tasks.c.stage.in_(ctx.template.stage_aliases(stage)))
        titles = {r.id: r.title for r in conn.execute(query)}
        results = list(
            conn.execute(
                select(task_results)
                .where(task_results.c.task_id.in_(titles))
                .order_by(task_results.c.task_id, task_results.c.version)
            ).mappings()
        )
        decisions = list(
            conn.execute(
                select(task_events)
                .where(
                    task_events.c.task_id.in_(titles),
                    task_events.c.kind.in_(("approved", "returned")),
                )
                .order_by(task_events.c.created_at)
            ).mappings()
        )
    waits: list[float] = []
    for ev in decisions:
        version = ev["data"].get("version")
        handed = [
            r
            for r in results
            if r["task_id"] == ev["task_id"]
            and (r["version"] == version if version else r["submitted_at"] <= ev["created_at"])
        ]
        if handed:
            delta = ev["created_at"] - handed[-1]["submitted_at"]
            waits.append(max(delta.total_seconds(), 0) / 3600)
    reworks = [
        TaskRework(
            task_id=r["task_id"],
            title=titles[r["task_id"]],
            version=r["version"],
            reason=r["return_note"],
        )
        for r in results
        if r["status"] == "returned"
    ]
    return TaskMetrics(
        decided=len(waits),
        admission_avg_hours=round(sum(waits) / len(waits), 1) if waits else None,
        results=len(results),
        reworked=len(reworks),
        reworks=reworks,
    )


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
                approved=sum(1 for stage, st in resolved if stage == key and st in DONE_STATES),
                not_issued=[t.title for t in template_tasks if t.key not in issued_keys],
            )
        )
    return TaskBoard(
        template_name=ctx.template.name,
        stages=stages,
        parties=list_parties(),
        input_kinds=input_kinds,
        checks=[TaskCheck(key=k, label=label, ok=True) for k, (label, _) in CHECKS.items()],
        signers=[
            TaskParty(key=k, label=ctx.template.signed_by_label(k))
            for k in [SIGNED_WITH_STAGE, *dict(ctx.template.signers), INTERNAL]
        ],
    )


def approved_results(ctx: TaskContext) -> list[ApprovedResult]:
    with transaction() as conn:
        rows = list(
            conn.execute(
                select(task_results, tasks.c.title, tasks.c.domain)
                .join(tasks, tasks.c.id == task_results.c.task_id)
                .where(task_results.c.status == "approved", tasks.c.state.in_(DONE_STATES))
                .order_by(task_results.c.approved_at.desc())
            ).mappings()
        )
        signed: dict[tuple[int, int], TaskSignature] = {}
        for sig in conn.execute(
            select(signatures)
            .where(signatures.c.subject.like("task:%"), signatures.c.decision == "signed")
            .order_by(signatures.c.id)
        ).mappings():
            signed[(int(sig["subject"].split(":", 1)[1]), sig["version"])] = _signature(
                sig, ctx.template
            )
        absent = absent_sections(conn)
        out = []
        for r in rows:
            done_sig = signed.get((r["task_id"], r["version"]))
            section = absent.get((r["task_id"], r["version"]))
            result = _result(r, r["task_id"], done_sig, section)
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
                    absent_section=result.absent_section,
                    files=result.files,
                    signed_by_name=done_sig.signer_name if done_sig else None,
                    signed_by_label=done_sig.signer_label if done_sig else None,
                    signed_stand_in=bool(done_sig and done_sig.stand_in),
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
    signed_by: str = SIGNED_WITH_STAGE,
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
            signed_by=signed_by,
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
        raise TaskError("Допускает тот, кто ведёт объект или раздел, или проверяет.")
    if req.assignee == req.approver and not _admits_alone(ctx, principal, req.approver):
        raise TaskError("Исполнитель не допускает свой результат: выберите другого участника.")
    if not ctx.template.signed_by_ok(req.signed_by):
        raise TaskError("Нет такой подписывающей стороны.")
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
            signed_by=req.signed_by,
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
                signed_by=t.signed_by,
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
            raise TaskError("Исходные подтверждаются до сдачи результата на допуск.")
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
        extra: dict[str, Any] = {"proxy": proxy.data()} if proxy else {}
        _event(conn, task_id, principal, "inputs_confirmed", versions=versions, **extra)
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
        if row["state"] in {*DONE_STATES, "signing"}:
            raise TaskError("Результат уже допущен: изменения пойдут новым заданием.")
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
            checks = run_checks(list(row["checks"]), [folder / n for n in names], inputs, views)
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


def _require_approver(
    ctx: TaskContext, principal: Principal, row: RowMapping, latest: RowMapping | None = None
) -> str:
    """Who may decide on a result. Returns what the history says when the ГИП decided where
    the rule names someone else and there is nobody else ('' when decided the usual way)."""
    holds = row["approver"] in issue_store.principal_parties(principal)
    alone = _stands_in(ctx, principal, row["approver"])
    if not holds and not alone:
        raise TaskForbiddenError(f"Решение по заданию принимает {party_label(row['approver'])}.")
    own = {issue_store.principal_party(principal), *principal.acts_for}
    mine = latest is not None and (row["assignee"] in own or latest["made_by"] == principal.name)
    if mine and not _admits_alone(ctx, principal, row["approver"]):
        raise TaskForbiddenError("Свой результат не допускают: его допускает другой участник.")
    if mine:
        return "Допустил свой результат: другого участника для допуска нет."
    if not holds:
        return f"Допустил за сторону «{party_label(row['approver'])}»: человека за ней нет."
    return ""


def approve(
    ctx: TaskContext,
    task_id: int,
    principal: Principal,
    version: int,
) -> TaskDetail:
    """The approver approves the latest version once the checks pass again now."""
    with transaction() as conn:
        row = _load(conn, task_id, lock=True)
        _require_approver(ctx, principal, row)
        latest = _latest_result(conn, task_id)
        if row["state"] != "approval" or latest is None:
            raise TaskError("Допускать нечего: результат не сдан или расчёт не сошёлся.")
        if latest["version"] != version:
            raise TaskError(f"Есть более новая версия результата: v{latest['version']}.")
        stand_in = _require_approver(ctx, principal, row, latest)
        folder = ctx.files_root / str(task_id) / f"v{version}"
        checks = run_checks(
            list(row["checks"]),
            [folder / f["name"] for f in latest["files"]],
            _inputs_now(ctx, conn, row),
            latest["views"],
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
        signer = row["signed_by"]
        if signer in {SIGNED_WITH_STAGE, INTERNAL}:
            # Internal work ends here; work for the stage goes into the stage package (3.3).
            nxt, ball = "approved", None
        else:
            # Step 7: the package is this version with its inputs, checks and who did what;
            # step 8 waits for the outside party (or for whoever enters it for them).
            member = team.signer_member(signer)
            nxt, ball = "signing", f"member:{member['id']}" if member else "role:gip"
        conn.execute(
            update(tasks)
            .where(tasks.c.id == task_id)
            .values(state=nxt, ball_party=ball, updated_at=_now())
        )
        section = None if stand_in else absent_section_of(ctx, principal, row["assignee"], latest)
        _event(
            conn,
            task_id,
            principal,
            "approved",
            absent_section_note(section) if section else stand_in,
            version=version,
            **({"stand_in": True} if stand_in else {}),
            **({"absent_section": section} if section else {}),
        )
        return _detail(ctx, conn, _load(conn, task_id), principal)


def return_for_rework(
    ctx: TaskContext, task_id: int, principal: Principal, note: str
) -> TaskDetail:
    if not note.strip():
        raise TaskError("Напишите, что доработать.")
    with transaction() as conn:
        row = _load(conn, task_id, lock=True)
        _require_approver(ctx, principal, row)
        if row["state"] != "approval":
            raise TaskError("Вернуть можно результат, который ждёт допуска.")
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
        _event(
            conn,
            task_id,
            principal,
            "returned",
            note.strip(),
            version=latest["version"] if latest is not None else None,
        )
        return _detail(ctx, conn, _load(conn, task_id), principal)


MAX_PROOF_BYTES = 50 * 1024 * 1024


def signatures_root(ctx: TaskContext) -> Path:
    """Proof of signatures entered for an outside party (outside Git, in the records backup)."""
    return ctx.files_root.parent / "signatures"


def sign(
    ctx: TaskContext,
    task_id: int,
    principal: Principal,
    *,
    decision: str,
    note: str = "",
    via: str = "",
    on: date | None = None,
    proof: list[tuple[str, bytes]] | None = None,
) -> TaskDetail:
    """Step 8: the outside party signs the admitted version, or returns it with notes.

    The party signs under their own sign-in (a reviewer), or the one who enters for them
    records it with how and when it came and the proof attached. The firm never signs.
    """
    if decision not in {"signed", "returned"}:
        raise TaskError("Решение: подписать или вернуть с замечаниями.")
    if decision == "returned" and not note.strip():
        raise TaskError("Напишите замечания: что исправить.")
    proof = proof or []
    if sum(len(d) for _, d in proof) > MAX_PROOF_BYTES:
        raise TaskError("Подтверждение больше 50 МБ.")
    with transaction() as conn:
        row = _load(conn, task_id, lock=True)
        if row["state"] != "signing":
            raise TaskError("Подписывать нечего: результат не допущен к подписи.")
        signer = row["signed_by"]
        label = ctx.template.signed_by_label(signer)
        member = team.signer_member(signer)
        rights = _sign_rights(row, principal)
        stand_in = member is None
        entering = bool(rights.get("can_enter_signature"))
        if stand_in:
            if not rights.get("can_stand_in"):
                raise TaskForbiddenError(f"За сторону «{label}» человека нет: решает ГИП.")
        elif not rights.get("can_sign") and not entering:
            raise TaskForbiddenError(f"Подписывает {label}: {member['name'] if member else ''}.")
        if entering:
            if via not in RECEIVED_VIA:
                raise TaskError("Укажите, как получено решение.")
            if on is None:
                raise TaskError("Укажите, когда получено решение.")
            if not proof:
                raise TaskError("Приложите подтверждение: фото подписанного листа или сообщение.")
        latest = _latest_result(conn, task_id)
        if latest is None or latest["status"] != "approved":
            raise TaskError("Нет допущенной версии результата.")
        names = [safe_name(n) for n, _ in proof]
        signer_name = member["name"] if member else stand_in_name(principal)
        sig_id = conn.execute(
            insert(signatures)
            .values(
                subject=f"task:{task_id}",
                version=latest["version"],
                signer=signer,
                member_id=member["id"] if member else None,
                signer_name=signer_name,
                decision=decision,
                note=note.strip(),
                entered_by_name=principal.name,
                entered_by_role=_who(principal),
                received_via=STAND_IN if stand_in else via if entering else "",
                received_on=on if entering else None,
                proof=[{"name": n, "size": len(d)} for n, (_, d) in zip(names, proof, strict=True)],
            )
            .returning(signatures.c.id)
        ).scalar_one()
        if proof:
            folder = signatures_root(ctx) / str(sig_id)
            folder.mkdir(parents=True, exist_ok=False)
            for n, (_, data) in zip(names, proof, strict=True):
                (folder / n).write_bytes(data)
        if decision == "signed":
            conn.execute(
                update(tasks)
                .where(tasks.c.id == task_id)
                .values(state="signed", ball_party=None, updated_at=_now())
            )
        else:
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
        _event(
            conn,
            task_id,
            principal,
            "signed" if decision == "signed" else "sign_returned",
            note.strip(),
            version=latest["version"],
            signer=label,
            signer_name=signer_name,
            entered=entering,
            **({"stand_in": True} if stand_in else {}),
        )
        return _detail(ctx, conn, _load(conn, task_id), principal)


def signature_proof(ctx: TaskContext, signature_id: int, name: str) -> Path:
    with transaction() as conn:
        row = conn.execute(
            select(signatures.c.proof).where(signatures.c.id == signature_id)
        ).first()
    if row is None or name not in {f["name"] for f in row.proof}:
        raise TaskNotFoundError(signature_id)
    path = signatures_root(ctx) / str(signature_id) / name
    if not path.is_file():
        raise TaskNotFoundError(signature_id)
    return path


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
    template_key: str | None = None,
) -> TaskDetail:
    """An instruction to the ИИ-ГИП: an assignment like any other, approved by who gave it
    (a standing instruction names its approver from the object template)."""
    approver = approver or issue_store.principal_party(principal)
    checks = ["result_files", "inputs_current"]
    stage = _validate_common(ctx, domain, stage, [AI_PARTY, approver], checks)
    with transaction() as conn:
        if template_key:
            # A frequent instruction is given again and again: the key stays with the latest,
            # an earlier one keeps it with its own number (one key, one row in the index).
            conn.execute(
                update(tasks)
                .where(tasks.c.template_key == template_key)
                .values(template_key=tasks.c.template_key + "#" + cast(tasks.c.id, String))
            )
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
            signed_by=INTERNAL,  # what the ИИ-ГИП prepares is internal work
            template_key=template_key,
        )
        return _detail(ctx, conn, _load(conn, task_id), principal)


def latest_trace(task_id: int) -> tuple[str | None, str]:
    """Langfuse trace of the latest result and the assignment's kind of instruction."""
    with transaction() as conn:
        row = _load(conn, task_id)
        latest = _latest_result(conn, task_id)
    return (latest["trace_id"] if latest is not None else None), row["ai_class"] or ""
