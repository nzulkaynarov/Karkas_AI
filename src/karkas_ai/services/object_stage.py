"""The object's stage and the conditions to move to the next one (plan packages 2.13, 3.1,
3.3).

Stages and the gates to leave each come from the object template (the reference process,
``docs/PROCESS.md``); code checks every gate and says what fails it, with links to those
things. The last gate of a stage is its result signed from outside on the package the
portal assembles (``services/stage_package.py``): when every party has signed, code moves
the object on and records who signed. Nobody in the firm closes a gate by hand. Records
keep the stage key they were written with: a key from before the reference process reads
as the stage it is now.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from sqlalchemy import select

from karkas_ai.db import transaction
from karkas_ai.db.schema import object_stage_events, tasks
from karkas_ai.glossary import package_name
from karkas_ai.models import (
    ObjectStage,
    ObjectStageEvent,
    ObjectStageStep,
    StageGate,
    StageGateLink,
)
from karkas_ai.services import issue_store, task_store
from karkas_ai.services.auth import Principal
from karkas_ai.services.deliverables_service import MANDATORY_SLOTS, PACKAGE_TITLE_MAP
from karkas_ai.services.eh_table_service import list_eh_openings
from karkas_ai.services.estimate_accuracy import Accuracy, accuracy
from karkas_ai.services.object_template import NORM_UNVERIFIED
from karkas_ai.services.passport_service import read_passport
from karkas_ai.services.site_freshness import stale_packages, stale_site_artifacts

#: Passport fields a project cannot start without, with people's names for them.
PASSPORT_REQUIRED: dict[str, str] = {
    "object_name": "название",
    "project_code": "код",
    "owner_name": "кто ведёт объект",
    "location": "адрес",
    "standards": "нормы",
    "budget_cap": "бюджет",
    "object_class": "класс объекта",
}
VERIFIED_OPENINGS = {"замер", "решение"}
MAX_LINKS = 5
logger = logging.getLogger(__name__)


def _list(items: list[str]) -> str:
    return ", ".join(items[:MAX_LINKS]) + (
        f" и ещё {len(items) - MAX_LINKS}" if len(items) > MAX_LINKS else ""
    )


def current(ctx: task_store.TaskContext) -> str:
    """The recorded stage; before any move, the latest stage with issued assignments."""
    keys = ctx.template.stage_keys()
    with transaction() as conn:
        last = conn.execute(
            select(object_stage_events.c.stage).order_by(object_stage_events.c.id.desc()).limit(1)
        ).scalar()
        used = set(conn.execute(select(tasks.c.stage).distinct()).scalars())
    used = {ctx.template.resolve_stage(k) for k in used}
    if last is not None and ctx.template.resolve_stage(last) in keys:
        return ctx.template.resolve_stage(last)
    return next((k for k in reversed(keys) if k in used), keys[0])


# ---------- the gates ----------


def _passport(ctx: task_store.TaskContext, _stage: str) -> StageGate:
    passport = read_passport(ctx.master_context_dir)
    missing = [
        label
        for attr, label in PASSPORT_REQUIRED.items()
        if attr in passport.tbd_fields or not str(getattr(passport, attr)).strip()
    ]
    return StageGate(
        key="passport_filled",
        title="Паспорт объекта заполнен",
        state="wait" if missing else "ok",
        detail=f"Не заполнено: {_list(missing)}" if missing else "Все основные поля есть",
        links=[StageGateLink(label="Паспорт", to="/source?tab=passport")] if missing else [],
    )


def _tasks(ctx: task_store.TaskContext, stage: str) -> StageGate:
    rows = [
        t
        for t in task_store.list_tasks(ctx, None, stage=stage)
        if t.assignee.key != task_store.AI_PARTY  # the ИИ-ГИП's routine is not stage work
    ]
    issued = {t.template_key for t in rows if t.template_key}
    not_issued = [t.title for t in ctx.template.tasks if t.stage == stage and t.key not in issued]
    # Done: admitted (internal work, or work signed with the stage result) or signed.
    open_rows = [t for t in rows if t.state not in task_store.DONE_STATES]
    total = len(rows) + len(not_issued)
    if total == 0:
        return StageGate(
            key="tasks_approved",
            title="Все задания стадии допущены к подписи",
            state="ok",
            detail="У стадии нет заданий",
        )
    parts = [f"Готово {len(rows) - len(open_rows)} из {total}"]
    if not_issued:
        parts.append(f"не выдано: {_list(not_issued)}")
    links = [StageGateLink(label=t.title, to=f"/tasks/{t.id}") for t in open_rows[:MAX_LINKS]]
    if not_issued:
        links.append(StageGateLink(label="Выдать задания стадии", to=f"/tasks?tab=stage:{stage}"))
    return StageGate(
        key="tasks_approved",
        title="Все задания стадии допущены к подписи",
        state="wait" if open_rows or not_issued else "ok",
        detail="; ".join(parts),
        links=links,
    )


def _openings(ctx: task_store.TaskContext, _stage: str) -> StageGate:
    repo_root = ctx.base_geometry_dir.parent
    openings = list_eh_openings(repo_root)
    unmeasured = [o.mark for o in openings if o.status not in VERIFIED_OPENINGS]
    return StageGate(
        key="openings_measured",
        title="Все проёмы замерены",
        state="wait" if unmeasured or not openings else "ok",
        detail=(
            "Обмеров проёмов ещё нет"
            if not openings
            else f"Без замера: {_list(unmeasured)}"
            if unmeasured
            else f"Замерено {len(openings)} из {len(openings)}"
        ),
        links=(
            [StageGateLink(label="Обмеры", to="/source?tab=measurements")]
            if unmeasured or not openings
            else []
        ),
    )


def _packages(ctx: task_store.TaskContext, _stage: str) -> StageGate:
    repo_root = ctx.base_geometry_dir.parent
    stale = set(stale_packages(repo_root))
    problems: list[tuple[str, str]] = []
    for pkg in PACKAGE_TITLE_MAP:
        pkg_dir = ctx.deliverables_dir / pkg
        names = [f.name for f in pkg_dir.iterdir()] if pkg_dir.is_dir() else []
        missing = [
            label
            for prefix, label, _ in MANDATORY_SLOTS
            if not any(n.startswith(prefix) for n in names)
        ]
        if missing:
            problems.append((pkg, f"«{package_name(pkg)}»: не хватает — {_list(missing)}"))
        elif pkg in stale:
            meta = pkg_dir / "package_meta.json"
            marked = meta.is_file() and '"sources"' in meta.read_text(encoding="utf-8")
            problems.append(
                (
                    pkg,
                    f"«{package_name(pkg)}» собран из прежней модели"
                    if marked
                    else f"«{package_name(pkg)}»: неизвестно, из какой модели собран",
                )
            )
    return StageGate(
        key="packages_fresh",
        title="Все пакеты документов собраны и свежие",
        state="wait" if problems else "ok",
        detail="; ".join(text for _, text in problems) or "Все пакеты собраны из текущей модели",
        links=[
            StageGateLink(label=package_name(pkg), to=f"/documents/{pkg}") for pkg, _ in problems
        ],
    )


def _issues(ctx: task_store.TaskContext, _stage: str) -> StageGate:
    active = issue_store.list_issues(ctx.wip_dir, status="active")
    return StageGate(
        key="no_open_issues",
        title="Нет открытых замечаний",
        state="wait" if active else "ok",
        detail=f"Открыто {len(active)}: {_list([i.number for i in active])}"
        if active
        else "Открытых нет",
        links=[
            StageGateLink(label=f"{i.number} {i.title}", to=f"/issues/{i.id}")
            for i in active[:MAX_LINKS]
        ],
    )


def _signatures(ctx: task_store.TaskContext, _stage: str) -> StageGate:
    marked = [i for i in issue_store.list_issues(ctx.wip_dir, status="active") if i.red_zone]
    return StageGate(
        key="engineer_signatures",
        title="Подписи инженера по отмеченным узлам",
        state="sign" if marked else "ok",
        detail=(
            f"Ждут подписи: {_list([f'{i.number} {i.title}' for i in marked])}"
            if marked
            else "Отмеченных узлов без подписи нет"
        ),
        links=[
            StageGateLink(label=f"{i.number} {i.title}", to=f"/issues/{i.id}")
            for i in marked[:MAX_LINKS]
        ],
    )


def _model(ctx: task_store.TaskContext, _stage: str) -> StageGate:
    stale = stale_site_artifacts(ctx.base_geometry_dir.parent)
    return StageGate(
        key="model_fresh",
        title="Модель и виды собраны из текущих обмеров",
        state="wait" if stale else "ok",
        detail=f"Устарело: {_list(stale)}" if stale else "Всё собрано из текущей модели",
        links=[StageGateLink(label="Модель", to="/model")] if stale else [],
    )


def estimate(ctx: task_store.TaskContext) -> Accuracy:
    """The estimate's accuracy class on the object's current stage."""
    keys = ctx.template.stage_keys()
    here = current(ctx)
    now = keys.index(here) if here in keys else 0
    working = any(
        (info := ctx.template.stage_info.get(k)) is not None and info.estimate_class == 2
        for k in keys[: now + 1]
    )
    return accuracy(ctx.base_geometry_dir.parent, working_documents=working)


def _estimate(ctx: task_store.TaskContext, stage: str) -> StageGate:
    info = ctx.template.stage_info.get(stage)
    need = info.estimate_class if info and info.estimate_class else 5
    acc = estimate(ctx)
    ok = acc.cls is not None and acc.cls <= need
    return StageGate(
        key="estimate_class",
        title=f"Смета не грубее класса {need}",
        state="ok" if ok else "wait",
        detail=(f"Смета: {acc.label}, {acc.basis}" if acc.cls else "Сметы ещё нет")
        + ("" if ok else f"; нужен класс {need} или точнее"),
        links=[] if ok else [StageGateLink(label="Смета", to="/documents")],
    )


def _norms(ctx: task_store.TaskContext, stage: str) -> StageGate:
    """Р17: a condition resting on a norm nobody checked is never done by itself."""
    norms = ctx.template.stage_norms(stage)
    unchecked = [n for n in norms if not n.verified]
    if unchecked:
        return StageGate(
            key="norms_verified",
            title="Нормы условий стадии проверены",
            state="wait",
            detail=f"{NORM_UNVERIFIED}: " + "; ".join(n.text for n in unchecked),
        )
    return StageGate(
        key="norms_verified",
        title="Нормы условий стадии проверены",
        state="ok",
        detail="; ".join(f"{n.text} — {n.ref}" for n in norms) or "Нормативных условий нет",
    )


def _outcome(ctx: task_store.TaskContext, stage: str) -> StageGate:
    from karkas_ai.services import stage_package  # the package reads the other gates

    ok, detail = stage_package.outcome_status(ctx, stage)
    names = ctx.template.signer_names(stage)
    return StageGate(
        key="outcome_signed",
        title="Итог стадии подписан снаружи" + (f": {', '.join(names).lower()}" if names else ""),
        state="ok" if ok else "sign",
        detail=detail,
        links=[] if ok else [StageGateLink(label="Ворота стадии", to=f"/gates/{stage}")],
    )


GATES: dict[str, Callable[[task_store.TaskContext, str], StageGate]] = {
    "passport_filled": _passport,
    "tasks_approved": _tasks,
    "openings_measured": _openings,
    "packages_fresh": _packages,
    "no_open_issues": _issues,
    "engineer_signatures": _signatures,
    "model_fresh": _model,
    "estimate_class": _estimate,
    "norms_verified": _norms,
    "outcome_signed": _outcome,
}


def check_gates(ctx: task_store.TaskContext, stage: str) -> list[StageGate]:
    return [GATES[kind](ctx, stage) for kind in ctx.template.stage_gates(stage)]


def check_one(ctx: task_store.TaskContext, stage: str, kind: str) -> StageGate:
    return GATES[kind](ctx, stage)


# ---------- the stage and the move ----------


def missing_text(ctx: task_store.TaskContext) -> str:
    """What is missing for the gates of the object's stage, as text for the ИИ-ГИП (3.8)."""
    try:
        stage = current(ctx)
        failing = [g for g in check_gates(ctx, stage) if g.state != "ok"]
    except Exception:  # the gates unreadable: the summary still goes
        logger.exception("Gates for the summary of the day failed")
        return ""
    name = ctx.template.stage_name(stage)
    if not failing:
        return f"## До ворот стадии «{name}»\n- все условия выполнены\n\n"
    return (
        f"## До ворот стадии «{name}» не хватает\n"
        + "\n".join(f"- {g.title}" + (f": {g.detail}" if g.detail else "") for g in failing)
        + "\n\n"
    )


def _history(ctx: task_store.TaskContext) -> list[ObjectStageEvent]:
    with transaction() as conn:
        rows = conn.execute(
            select(object_stage_events).order_by(object_stage_events.c.id.desc()).limit(20)
        ).mappings()
        return [
            ObjectStageEvent(
                stage=r["stage"],
                stage_name=ctx.template.stage_name(r["stage"]),
                from_stage=r["from_stage"],
                by_name=r["by_name"],
                note=r["note"],
                at=r["created_at"].isoformat(),
            )
            for r in rows
        ]


def state(ctx: task_store.TaskContext, principal: Principal | None) -> ObjectStage:
    keys = ctx.template.stage_keys()
    now = current(ctx)
    idx = keys.index(now)
    nxt = keys[idx + 1] if idx + 1 < len(keys) else None
    gates = check_gates(ctx, now) if nxt else []
    return ObjectStage(
        stages=[
            ObjectStageStep(
                key=k,
                name=name,
                state="done" if i < idx else "current" if i == idx else "next",
                number=i,
                outcome=ctx.template.stage_info[k].outcome if k in ctx.template.stage_info else "",
                signers=ctx.template.signer_names(k),
                package=(
                    ctx.template.stage_info[k].package if k in ctx.template.stage_info else []
                ),
            )
            for i, (k, name) in enumerate(ctx.template.stages)
        ],
        current=now,
        current_name=ctx.template.stage_name(now),
        next=nxt,
        next_name=ctx.template.stage_name(nxt) if nxt else None,
        gates=gates,
        can_send=nxt is not None
        and all(g.state == "ok" for g in gates if g.key != "outcome_signed"),
        can_change=principal is not None and principal.role == "gip",
        history=_history(ctx),
    )
