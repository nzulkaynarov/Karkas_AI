"""Standing instructions of the ИИ-ГИП (plan package 2.11).

The object template lists what the ИИ-ГИП does by itself, on an event or on a schedule:
what a proposed change would touch, an answer to an assignee's question, a draft furniture
layout, draft photos of the rooms, the summary of the day. Each can be switched off in the
interface. Code detects the events (a poll on the server, so every path that makes an
event is covered) and claims one run per event, never two; switching on does not replay
what happened before. What a routine prepares goes the usual way — an assignment to the
ИИ-ГИП that a person approves — unless it changes nothing (the summary, draft photos).
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from karkas_ai.config import Settings
from karkas_ai.db import transaction
from karkas_ai.db.schema import (
    ai_routine_runs,
    ai_routine_settings,
    task_events,
    task_results,
    tasks,
)
from karkas_ai.models import (
    ACTIVE_ISSUE_STATUSES,
    AiDigest,
    AiRoutineRun,
    AiRoutinesView,
    AiRoutineView,
    TaskInputSpec,
)
from karkas_ai.services import ai_prompt, issue_store, pascal_house, task_store
from karkas_ai.services.auth import Principal
from karkas_ai.services.llm_gateway import LlmGateway, LlmUnavailable
from karkas_ai.services.object_template import AiRoutine, ObjectTemplate

logger = logging.getLogger(__name__)

DAILY_RETRY = timedelta(minutes=15)
APPROVER_LABELS = {
    "role:gip": "Ведущий объекта",
    "task_approver": "Кто допускает задание",
    "none": "Без допуска: ничего не меняет",
}


@dataclass
class Hooks:
    """What the app lends the routines: starting an ИИ-ГИП assignment on the server's loop,
    queueing a photo of the model from one of its views, the model gateway."""

    start_ai: Callable[[int], None]
    photo: Callable[[str], str]
    gateway: LlmGateway
    cfg: Settings


def _now() -> datetime:
    return datetime.now(UTC)


def _principal(routine: AiRoutine) -> Principal:
    """Who issues a routine's assignment: the standing instruction itself."""
    return Principal(
        name=f"Постоянное поручение «{routine.title}»",
        role="gip",
        party=task_store.AI_PARTY,
    )


# --- Switching on and off ---------------------------------------------------------------


def _settings(template: ObjectTemplate) -> dict[str, dict[str, Any]]:
    """The routines' switches; a routine first seen takes the template's default from now."""
    with transaction() as conn:
        rows = {r["key"]: dict(r) for r in conn.execute(select(ai_routine_settings)).mappings()}
        for routine in template.ai_routines:
            if routine.key not in rows:
                values = {
                    "key": routine.key,
                    "enabled": routine.enabled,
                    "since": _now(),
                    "changed_by": "шаблон объекта",
                }
                conn.execute(
                    pg_insert(ai_routine_settings).values(**values).on_conflict_do_nothing()
                )
                rows[routine.key] = values
    return rows


def enabled(template: ObjectTemplate, key: str) -> bool:
    routine = template.ai_routine(key)
    return routine is not None and bool(_settings(template)[key]["enabled"])


def set_enabled(template: ObjectTemplate, key: str, on: bool, principal: Principal) -> None:
    if principal.role != "gip":
        raise task_store.TaskForbiddenError("Включает и выключает поручения ведущий объекта.")
    if template.ai_routine(key) is None:
        raise task_store.TaskNotFoundError("Такого поручения нет в шаблоне объекта.")
    current = _settings(template)[key]
    values: dict[str, Any] = {"enabled": on, "changed_by": principal.name, "changed_at": _now()}
    if on and not current["enabled"]:
        values["since"] = _now()  # what happened while it was off is not replayed
    with transaction() as conn:
        conn.execute(
            update(ai_routine_settings).where(ai_routine_settings.c.key == key).values(**values)
        )


def _hold(key: str, now: datetime) -> None:
    with transaction() as conn:
        conn.execute(
            update(ai_routine_settings).where(ai_routine_settings.c.key == key).values(since=now)
        )


# --- Runs --------------------------------------------------------------------------------


def claim(routine: str, ref: str, label: str, at: datetime | None = None) -> int | None:
    """One run per event: the id when this call claims it, None when it was claimed before."""
    with transaction() as conn:
        return conn.execute(
            pg_insert(ai_routine_runs)
            .values(routine=routine, ref=ref, label=label, created_at=at or _now())
            .on_conflict_do_nothing(index_elements=["routine", "ref"])
            .returning(ai_routine_runs.c.id)
        ).scalar()


def _update_run(run_id: int, **values: Any) -> None:
    with transaction() as conn:
        conn.execute(update(ai_routine_runs).where(ai_routine_runs.c.id == run_id).values(**values))


def run_for_task(task_id: int) -> dict[str, Any] | None:
    with transaction() as conn:
        row = (
            conn.execute(select(ai_routine_runs).where(ai_routine_runs.c.task_id == task_id))
            .mappings()
            .first()
        )
    return dict(row) if row else None


def _approver(routine: AiRoutine, task_row: Any | None) -> str:
    if routine.approver == "task_approver" and task_row is not None:
        return str(task_row["approver"])
    if routine.approver == "section":
        return f"domain:{routine.section}"
    return "role:gip"


def _assign(
    ctx: task_store.TaskContext,
    hooks: Hooks,
    routine: AiRoutine,
    run_id: int,
    *,
    title: str,
    brief: str,
    stage: str,
    domain: str | None = None,
    task_row: Any | None = None,
) -> int:
    detail = task_store.issue_to_ai(
        ctx,
        _principal(routine),
        title=title,
        brief=brief,
        domain=domain or routine.domain,
        stage=stage,
        inputs=[TaskInputSpec(**i) for i in routine.inputs],
        ai_class=routine.ai_class,
        approver=_approver(routine, task_row),
    )
    _update_run(run_id, task_id=detail.id)
    hooks.start_ai(detail.id)
    return detail.id


# --- Detecting events --------------------------------------------------------------------


def _questions(since: datetime) -> list[dict[str, Any]]:
    """Questions on assignments to people, asked by someone other than who approves or issued."""
    with transaction() as conn:
        rows = conn.execute(
            select(
                task_events.c.id.label("event_id"),
                task_events.c.author_name,
                task_events.c.author_role,
                task_events.c.body,
                tasks.c.id.label("task_id"),
                tasks.c.title,
                tasks.c.domain,
                tasks.c.stage,
                tasks.c.approver,
                tasks.c.issued_by_name,
            )
            .join(tasks, tasks.c.id == task_events.c.task_id)
            .where(
                task_events.c.kind == "comment",
                task_events.c.created_at > since,
                tasks.c.assignee != task_store.AI_PARTY,
                task_events.c.author_role != task_store.AI_PARTY,
            )
            .order_by(task_events.c.id)
        ).mappings()
        out = []
        for m in rows:
            approver_role = str(m["approver"]).removeprefix("role:")
            if m["author_role"] == approver_role or m["author_name"] == m["issued_by_name"]:
                continue
            out.append(dict(m))
    return out


def _design_tasks(since: datetime | None = None) -> list[Any]:
    with transaction() as conn:
        query = select(tasks).where(
            tasks.c.checks.contains(["room_views"]), tasks.c.state.not_in(["approved", "signed"])
        )
        if since is not None:
            query = query.where(tasks.c.created_at > since)
        return list(conn.execute(query.order_by(tasks.c.id)).mappings())


def _built_at(cfg: Settings) -> datetime | None:
    path = cfg.repo_root / pascal_house.RECORD
    if not path.is_file():
        return None
    raw = json.loads(path.read_text(encoding="utf-8")).get("built_at")
    return datetime.fromisoformat(raw) if raw else None


# --- The summary of the day ------------------------------------------------------------


def day_facts(ctx: task_store.TaskContext, cfg: Settings, day_start: datetime) -> str:
    """What the summary is written from: counted by code, worded by the ИИ-ГИП."""
    from karkas_ai.services import object_stage

    with transaction() as conn:
        events = conn.execute(
            select(task_events.c.kind, task_events.c.author_name, tasks.c.title)
            .join(tasks, tasks.c.id == task_events.c.task_id)
            .where(task_events.c.created_at >= day_start)
            .order_by(task_events.c.id)
        ).all()
        open_rows = list(
            conn.execute(
                select(tasks.c.title, tasks.c.state, tasks.c.ball_party, tasks.c.due_date).where(
                    tasks.c.state.not_in(["approved", "signed"])
                )
            ).all()
        )
    done = {
        "result": "сдан результат",
        "approved": "допущено",
        "signed": "подписано",
        "sign_returned": "возвращено с замечаниями при подписи",
        "returned": "возвращено на доработку",
        "issued": "выдано задание",
        "comment": "вопрос",
    }
    lines = [f"- {r.author_name}: {done[r.kind]} — «{r.title}»" for r in events if r.kind in done]
    today = day_start.date()
    waiting = [
        f"- «{r.title}»: {task_store.STATE_LABELS[r.state]}"
        + (f", ход: {task_store.party_label(r.ball_party)}" if r.ball_party else "")
        + (", просрочено" if r.due_date and r.due_date < today else "")
        for r in open_rows
    ]
    issues = [
        f"- №{x.id} {x.title} — ход: {x.ball.label if x.ball else 'ничей'}"
        for x in issue_store.list_issues(cfg.wip_dir)
        if x.status in ACTIVE_ISSUE_STATUSES
    ]
    gates = object_stage.missing_text(ctx)
    return (
        gates
        + "## Сегодня в заданиях\n"
        + ("\n".join(lines[:40]) or "- ничего")
        + "\n\n## Ждёт\n"
        + ("\n".join(waiting[:30]) or "- открытых заданий нет")
        + "\n\n## Открытые замечания\n"
        + ("\n".join(issues[:20]) or "- нет")
    )


async def _daily(
    ctx: task_store.TaskContext, hooks: Hooks, routine: AiRoutine, now: datetime
) -> None:
    local = now.astimezone()
    hh, mm = (int(x) for x in routine.at.split(":"))
    due = local.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if local < due:
        return
    ref = local.date().isoformat()
    run_id = await asyncio.to_thread(claim, routine.key, ref, f"Сводка за {ref}", now)
    if run_id is None:
        with transaction() as conn:
            row = (
                conn.execute(
                    select(ai_routine_runs).where(
                        and_(ai_routine_runs.c.routine == routine.key, ai_routine_runs.c.ref == ref)
                    )
                )
                .mappings()
                .first()
            )
        # The gateway was down: try again a while later, the same day.
        if row is None or row["body"] or now - row["created_at"] < DAILY_RETRY:
            return
        run_id = row["id"]
        await asyncio.to_thread(_update_run, run_id, created_at=now)
    day_start = local.replace(hour=0, minute=0, second=0, microsecond=0)
    facts = await asyncio.to_thread(day_facts, ctx, hooks.cfg, day_start)
    prompt = await ai_prompt.system_prompt(hooks.cfg)
    try:
        result = await hooks.gateway.complete(
            routine.ai_class,  # type: ignore[arg-type]
            [
                {"role": "system", "content": prompt.text},
                {"role": "user", "content": f"{routine.brief}\n\n{facts}"},
            ],
            task="ai-routine",
            session_id=f"routine-{routine.key}-{ref}",
            max_tokens=500,
            metadata={"routine": routine.key, "day": ref, "prompt_version": prompt.version},
        )
    except LlmUnavailable as exc:
        await asyncio.to_thread(_update_run, run_id, wait=str(exc))
        return
    except Exception as exc:  # the model's error: the run waits, nothing changes
        logger.warning("Daily summary failed: %s", type(exc).__name__)
        await asyncio.to_thread(
            _update_run, run_id, wait=f"Шлюз моделей не ответил ({type(exc).__name__})."
        )
        return
    await asyncio.to_thread(
        _update_run, run_id, body=result.text.strip(), trace_id=result.trace_id, wait=""
    )


# --- One pass ------------------------------------------------------------------------------


async def tick(ctx: task_store.TaskContext, hooks: Hooks, now: datetime | None = None) -> None:
    """Look for new events and start what the switched-on routines do about them."""
    from karkas_ai.services import object_stage

    now = now or _now()
    template = ctx.template
    switches = await asyncio.to_thread(_settings, template)
    stage = await asyncio.to_thread(object_stage.current, ctx)
    for routine in template.ai_routines:
        state = switches[routine.key]
        if not state["enabled"]:
            continue
        if not routine.works_on(stage):
            # Not its stage: what happens meanwhile is not replayed when the stage comes.
            await asyncio.to_thread(_hold, routine.key, now)
            continue
        since: datetime = state["since"]
        try:
            await _one(ctx, hooks, routine, since, now)
        except Exception:
            logger.exception("Standing instruction %s failed", routine.key)


async def _one(
    ctx: task_store.TaskContext,
    hooks: Hooks,
    routine: AiRoutine,
    since: datetime,
    now: datetime,
) -> None:
    def run(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Awaitable[Any]:
        return asyncio.to_thread(fn, *args, **kwargs)

    if routine.trigger == "daily":
        await _daily(ctx, hooks, routine, now)
    elif routine.trigger == "task_question":
        for q in await run(_questions, since):
            run_id = await run(
                claim, routine.key, f"event-{q['event_id']}", f"Вопрос в «{q['title']}»"
            )
            if run_id is None:
                continue
            brief = (
                f"{routine.brief}\n\nЗадание: «{q['title']}» "
                f"(раздел «{task_store.section_label(q['domain'])}»).\n"
                f"Вопрос от {q['author_name']}: {q['body']}"
            )
            await run(
                _assign,
                ctx,
                hooks,
                routine,
                run_id,
                title=f"Ответ на вопрос в «{q['title']}»",
                brief=brief,
                stage=q["stage"],
                domain=q["domain"],
                task_row=q,
            )
    elif routine.trigger == "design_task_issued":
        for task_row in await run(_design_tasks, since):
            run_id = await run(
                claim, routine.key, f"task-{task_row['id']}", f"Задание «{task_row['title']}»"
            )
            if run_id is not None:
                await run(
                    _assign,
                    ctx,
                    hooks,
                    routine,
                    run_id,
                    title=f"Черновая расстановка: «{task_row['title']}»",
                    brief=routine.brief,
                    stage=task_row["stage"],
                )
    elif routine.trigger == "model_changed":
        built = await run(_built_at, hooks.cfg)
        if built is None:
            return
        for task_row in await run(_design_tasks):
            # The house rebuilt while views are made, or a new design assignment.
            if built <= since and task_row["created_at"] <= since:
                continue
            ref = f"task-{task_row['id']}@{built.isoformat()}"
            run_id = await run(claim, routine.key, ref, f"Модель от {built:%d.%m %H:%M}")
            if run_id is None:
                continue
            views = await run(_view_ids, hooks)
            jobs = []
            for view_id in views:
                try:
                    jobs.append(await run(hooks.photo, view_id))
                except Exception as exc:  # the scene is unreachable: say so, try nothing else
                    await run(_update_run, run_id, wait=f"Фото не поставлены: {exc}")
                    break
            await run(_update_run, run_id, job_ids=",".join(jobs), task_id=task_row["id"])
    # issue_proposal runs where the proposal is made (app): see note_proposal.


def _view_ids(hooks: Hooks) -> list[str]:
    from karkas_ai.services import pascal_scene, room_views

    scene = pascal_scene.fetch_scene(hooks.cfg.pascal_upstream, hooks.cfg.pascal_project)
    return [key for key, _ in room_views.required(scene)]


def note_proposal(template: ObjectTemplate, issue_id: int, proposal_id: int) -> bool:
    """«Что заденет изменение»: whether to prepare the summary now (counted as a run)."""
    routine = next((r for r in template.ai_routines if r.trigger == "issue_proposal"), None)
    if routine is None:
        return True  # not a standing instruction on this object: the summary is as before
    if not enabled(template, routine.key):
        return False
    claim(routine.key, f"proposal-{proposal_id}", f"Замечание №{issue_id}")
    return True


def on_approved(ctx: task_store.TaskContext, task_id: int, approved_by: str) -> None:
    """An approved answer goes to the assignment where the question was asked."""
    run = run_for_task(task_id)
    if run is None or not run["ref"].startswith("event-"):
        return
    with transaction() as conn:
        event = conn.execute(
            select(task_events.c.task_id).where(
                task_events.c.id == int(run["ref"].removeprefix("event-"))
            )
        ).first()
        answer = conn.execute(
            select(task_results.c.note)
            .where(task_results.c.task_id == task_id, task_results.c.status == "approved")
            .order_by(task_results.c.version.desc())
            .limit(1)
        ).scalar()
    if event is None or not answer:
        return
    task_store.record_event(
        ctx,
        event.task_id,
        Principal(name=task_store.AI_LABEL, role="guest", party=task_store.AI_PARTY),
        "comment",
        answer,
        approved_by=approved_by,
        answer_task=task_id,
    )


# --- The view of the routines -------------------------------------------------------------


def view(template: ObjectTemplate, principal: Principal) -> AiRoutinesView:
    switches = _settings(template)
    with transaction() as conn:
        runs = list(
            conn.execute(select(ai_routine_runs).order_by(ai_routine_runs.c.id.desc())).mappings()
        )
        ids = [r["task_id"] for r in runs if r["task_id"] is not None]
        decided: dict[int, set[str]] = {}
        for r in conn.execute(
            select(task_results.c.task_id, task_results.c.status).where(
                task_results.c.task_id.in_(ids), task_results.c.status.in_(["approved", "returned"])
            )
        ):
            decided.setdefault(r.task_id, set()).add(r.status)
    stage_names = dict(template.stages)
    sections = dict(template.sections)
    items = []
    for routine in template.ai_routines:
        mine = [r for r in runs if r["routine"] == routine.key]
        outcomes = [decided.get(r["task_id"], set()) for r in mine if r["task_id"] is not None]
        if routine.trigger == "model_changed":
            outcomes = []  # draft photos: the designer picks or ignores them, nothing to return
        n_decided = sum(1 for o in outcomes if o)
        n_returned = sum(1 for o in outcomes if "returned" in o)
        last = mine[0] if mine else None
        approver = (
            f"Ведущий раздела «{sections.get(routine.section, routine.section)}»"
            if routine.approver == "section"
            else APPROVER_LABELS[routine.approver]
        )
        items.append(
            AiRoutineView(
                key=routine.key,
                stages=list(routine.stages),
                stage_names=[stage_names.get(s, s) for s in routine.stages],
                stage_label=", ".join(stage_names.get(s, s) for s in routine.stages)
                or "Любая стадия",
                title=routine.title,
                when=routine.when,
                prepares=routine.prepares,
                approver_label=approver,
                auto=routine.approver == "none" or routine.trigger == "model_changed",
                enabled=bool(switches[routine.key]["enabled"]),
                runs=len(mine),
                decided=n_decided,
                returned=n_returned,
                returned_pct=round(100 * n_returned / n_decided) if n_decided else None,
                last=AiRoutineRun(
                    at=last["created_at"].isoformat(),
                    label=last["label"],
                    task_id=last["task_id"],
                    wait=last["wait"],
                )
                if last
                else None,
            )
        )
    return AiRoutinesView(
        items=items, can_edit=principal.role == "gip", digest=latest_digest(template)
    )


def latest_digest(template: ObjectTemplate) -> AiDigest | None:
    keys = [r.key for r in template.ai_routines if r.trigger == "daily"]
    if not keys:
        return None
    with transaction() as conn:
        row = (
            conn.execute(
                select(ai_routine_runs)
                .where(ai_routine_runs.c.routine.in_(keys))
                .order_by(ai_routine_runs.c.id.desc())
                .limit(1)
            )
            .mappings()
            .first()
        )
    if row is None:
        return None
    return AiDigest(
        day=row["ref"], at=row["created_at"].isoformat(), text=row["body"], wait=row["wait"]
    )
