"""Instructions to the ИИ-ГИП (plan package 2.10): the same six-step assignment as for people.

A person instructs (free text, or a frequent instruction from the object template); the
instruction becomes an assignment to the ИИ-ГИП, approved by the person who gave it. The
ИИ-ГИП confirms the inputs at their versions, asks the model of the instruction's kind
through the host gateway (system prompt from the object's passport, ``ai_prompt``), and
hands in the answer as a result version with its sources. Calculation checks it like any
result. Nothing in the object's data changes: an answer only becomes a document when the
person approves it. The decision is written to the call's Langfuse trace.
"""

from __future__ import annotations

import asyncio
import logging
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select

from karkas_ai.config import Settings
from karkas_ai.db import transaction
from karkas_ai.db.schema import task_events, task_results, tasks
from karkas_ai.glossary import package_name
from karkas_ai.models import (
    ACTIVE_ISSUE_STATUSES,
    AiClassStat,
    AiDesk,
    AiDeskItem,
    AiQuickInstruction,
    TaskDetail,
    TaskInputSpec,
    TaskInputState,
)
from karkas_ai.services import (
    ai_prompt,
    base_plan,
    issue_store,
    llm_trace,
    section_draft,
    task_store,
)
from karkas_ai.services.ai_assistant import rooms_brief
from karkas_ai.services.auth import Principal
from karkas_ai.services.deliverables_service import get_package_summary
from karkas_ai.services.llm_gateway import LlmGateway, LlmUnavailable
from karkas_ai.services.passport_service import read_passport
from karkas_ai.services.sections import Section

logger = logging.getLogger(__name__)

AI_PRINCIPAL = Principal(name=task_store.AI_LABEL, role="guest", party=task_store.AI_PARTY)
CLASS_LABELS = {
    "reference": "Справка",
    "work": "Работа",
    "heavy": "Большая работа",
    "fast": "Быстрое",
}
DEFAULT_DOMAIN = "D01_Architecture_Layout"
#: An assignment from a frequent instruction keeps its key: «ai:<key>» (plan package 3.8).
AI_KEY_PREFIX = "ai:"
#: The frequent instruction whose admitted result goes into the stage package.
STAGE_REPORT = "stage_report"
DEFAULT_INPUTS = [TaskInputSpec(kind="passport"), TaskInputSpec(kind="house_model")]
# The limit covers the model's own reasoning too: a check of eight rooms spent over 5000 on it
# before the first word of the answer. A person waits for the document, not for a line of chat,
# so the call may also take longer.
MAX_TOKENS = {"reference": 600, "fast": 500, "work": 20000, "heavy": 24000}
TIMEOUT_S = 420
_MAX_CONTEXT = 12000
_DRAFT_CONTEXT = 3000  # of the object's general context, beside the walls of a draft

# Assignments the ИИ-ГИП is preparing right now (in this process) and the running jobs.
_working: set[int] = set()
_jobs: set[asyncio.Task[None]] = set()
# Notified whenever a run ends: anyone may wait for a assignment without polling.
_ended = threading.Condition()


def _finished(task_id: int) -> None:
    with _ended:
        _working.discard(task_id)
        _ended.notify_all()


def wait_until_done(task_id: int, timeout_s: float) -> bool:
    """Block (in a thread other than the server's loop) until the run for this assignment
    ends; False if it still runs after `timeout_s`."""
    with _ended:
        return _ended.wait_for(lambda: task_id not in _working, timeout_s)


def is_working(task_id: int) -> bool:
    return task_id in _working


def with_working(detail: TaskDetail) -> TaskDetail:
    return detail.model_copy(update={"ai_working": is_working(detail.id)})


# --- Instructing ---------------------------------------------------------------------


def current_stage(ctx: task_store.TaskContext) -> str:
    """The object's stage (services/object_stage.py): one answer for every page."""
    from karkas_ai.services import object_stage

    return object_stage.current(ctx)


def _title(text: str) -> str:
    line = " ".join(text.split())
    return line if len(line) <= 90 else line[:89].rstrip() + "…"


def instruct(
    ctx: task_store.TaskContext, principal: Principal, *, text: str, key: str | None
) -> TaskDetail:
    """Turn an instruction into an assignment to the ИИ-ГИП (the caller then starts it)."""
    stage = current_stage(ctx)
    item = ctx.template.ai_instruction(key) if key else None
    if key and item is None:
        raise task_store.TaskError("Такого поручения нет в шаблоне объекта.")
    brief = text.strip() or (item.brief if item else "")
    if not brief:
        raise task_store.TaskError("Напишите, что поручить ИИ-ГИП.")
    return task_store.issue_to_ai(
        ctx,
        principal,
        title=item.title if item else _title(brief),
        brief=brief,
        domain=item.domain if item else DEFAULT_DOMAIN,
        stage=stage,
        inputs=[TaskInputSpec(**i) for i in item.inputs] if item else DEFAULT_INPUTS,
        ai_class=item.ai_class if item else "work",
        template_key=f"{AI_KEY_PREFIX}{item.key}" if item else None,
    )


# --- Doing ---------------------------------------------------------------------------


def _source_line(i: TaskInputState) -> str:
    return f"- {i.label}: версия {i.version}"


def _model_layout(cfg: Settings) -> str:
    """The rooms of the house as the base has them now: clear sizes and openings."""
    title = "## Комнаты дома: размеры в чистоте и проёмы"
    try:
        text = base_plan.rooms_text(base_plan.load(cfg.repo_root))
    except base_plan.BasePlanError:
        # The instruction is still answered; the ИИ-ГИП says what it did not have.
        text = ""
    return f"{title}\n{text or 'нет данных: план дома сейчас не читается'}"


def _release_text(cfg: Settings) -> str:
    """The latest release and what it changed against the one before, by the kept files."""
    from karkas_ai.services import release

    made = release.listing(cfg.repo_root)
    if not made:
        return "выпусков ещё нет"
    now = made[0]
    names = release.PACKAGE_TITLES
    lines = [
        f"Выпуск {now['number']}, допустил {now['by']}"
        + (f", зачем: {now['note']}" if now.get("note") else ""),
        "Версии пакетов: "
        + ", ".join(f"{names.get(k, k)} {v}" for k, v in now["packages"].items()),
        f"Пересечения разделов, записанные в выпуске ({len(now['clashes'])}):",
        *(f"- {c}" for c in now["clashes"]),
    ]
    seen = release.shown(cfg.repo_root) or {}
    if isinstance(seen.get("total_usd"), int | float):
        lines.insert(
            2,
            f"Смета выпуска: {round(seen['total_usd'])} USD"
            + (f" с запасом {seen['contingency_pct']} %" if seen.get("contingency_pct") else "")
            + "; в ней материалы и изделия по ведомостям пакетов.",
        )
    if len(made) > 1:
        was = int(made[1]["number"])
        says = release.compare(cfg.repo_root, was, int(now["number"]))
        lines += [
            f"Что изменилось с выпуска {was}: файлов {len(says['files'])}, "
            f"смета по строкам ведомостей {says['money']:+} USD.",
            *(
                f"- {names.get(x['package'], x['package'])}: {x['name']} — "
                f"{x['was']} → {x['now']}, {x['money']:+} USD"
                for x in says["lines"]
            ),
            "Изменённые файлы: " + ", ".join(Path(f["path"]).name for f in says["files"][:40]),
        ]
    else:
        lines.append("Это первый выпуск: сравнивать не с чем.")
    return "\n".join(lines)


def _returns_text(cfg: Settings) -> str:
    """Every returned file that waits for a decision, with the difference code found."""
    from karkas_ai.services import section_return, sections

    waiting = task_store.waiting_returns(cfg.repo_root)
    if not waiting:
        return "ни один возвращённый файл не ждёт решения"
    out = []
    for r in waiting:
        name = sections.by_key(r["section"]).name
        files = ", ".join(str(f) for f in r.get("files", []))
        says = r["difference"]
        checked = [
            "Портал уже проверил этот файл сам:",
            "- каждая изменённая или новая точка стоит в своём помещении на своей стене"
            if not says.get("refused")
            else "- часть правок портал не принимает, они в части «Не принято»",
            "- новых пересечений с другими разделами, проёмами и потолком правка не приносит"
            if not says.get("clashes")
            else "- правка приносит новые пересечения, они перечислены",
        ]
        out.append(
            f"### Возврат № {r['number']}, раздел «{name}», вернул {r['by']}; файлы: {files}\n"
            + section_return.text(says)
            + "\n"
            + "\n".join(checked)
        )
    return "\n\n".join(out)


def build_context(
    cfg: Settings, detail: TaskDetail, ctx: task_store.TaskContext | None = None
) -> str:
    """What the ИИ-ГИП works from: its inputs, what the stage's gates miss, the object's open
    issues and assignments."""
    from karkas_ai.services import object_stage

    parts: list[str] = []
    if ctx is not None and (gates := object_stage.missing_text(ctx).strip()):
        parts.append(gates)
    for i in detail.inputs:
        if i.kind == "passport":
            raw = read_passport(cfg.master_context_dir).raw_markdown
            parts.append(f"## {i.label} (версия {i.version})\n{raw[:4000]}")
        elif i.kind == "house_model":
            rooms = rooms_brief(cfg.repo_root)
            parts.append(f"## {i.label} (версия {i.version})\nПомещения: {rooms or 'нет данных'}")
            parts.append(_model_layout(cfg))
        elif i.kind == "package" and i.ref:
            s = get_package_summary(
                cfg.deliverables_dir,
                cfg.archive_dir,
                cfg.master_context_dir,
                cfg.status_base_url,
                i.ref,
            )
            missing = [m.label for m in s.mandatory_slots if not m.present]
            parts.append(
                f"## Пакет «{package_name(i.ref)}» (версия {i.version})\n"
                f"Состояние: {s.status_label}; комплект {s.completeness_pct} %"
                + (f"; не хватает: {', '.join(missing)}" if missing else "")
            )
        elif i.kind == "task":
            parts.append(f"## {i.label} (версия {i.version})")
        elif i.kind == "release":
            parts.append(f"## {i.label}\n{_release_text(cfg)}")
        elif i.kind == "returns":
            parts.append(f"## {i.label}\n{_returns_text(cfg)}")
    issues = [x for x in issue_store.list_issues(cfg.wip_dir) if x.status in ACTIVE_ISSUE_STATUSES]
    if issues:
        parts.append(
            "## Открытые замечания\n"
            + "\n".join(
                f"- №{x.id} {x.title} — ход: {x.ball.label if x.ball else 'ничей'}"
                for x in issues[:20]
            )
        )
    with transaction() as conn:
        rows = list(
            conn.execute(
                select(tasks.c.id, tasks.c.title, tasks.c.state, tasks.c.ball_party)
                .where(tasks.c.id != detail.id)
                .order_by(tasks.c.id)
            ).all()
        )
    if rows:
        parts.append(
            "## Задания объекта\n"
            + "\n".join(
                f"- {r.title}: {task_store.STATE_LABELS[r.state]}"
                + (f", ход: {task_store.party_label(r.ball_party)}" if r.ball_party else "")
                for r in rows[:40]
            )
        )
    return "\n\n".join(parts)[:_MAX_CONTEXT]


def _drafts(ctx: task_store.TaskContext, detail: TaskDetail) -> Section | None:
    """The part whose table this assignment edits, when its frequent instruction says so."""
    key = (detail.template_key or "").removeprefix(AI_KEY_PREFIX).split("#")[0]
    item = ctx.template.ai_instruction(key) if key else None
    return section_draft.part(item.draft) if item and item.draft else None


def _messages(system: str, detail: TaskDetail, context: str, how: str = "") -> list[dict[str, str]]:
    returned = next((r for r in detail.results if r.status == "returned"), None)
    redo = (
        f"\n\nПрошлую версию v{returned.version} вернули с замечанием: «{returned.return_note}». "
        "Учти его."
        if returned
        else ""
    )
    sources = "\n".join(_source_line(i) for i in detail.inputs) or "- без исходных"
    return [
        {"role": "system", "content": system},
        {
            "role": "user",
            "content": (
                f"Поручение: {detail.brief}{redo}\n\n"
                + (f"{how}\n\n" if how else "")
                + f"Исходные:\n{sources}\n\nКонтекст объекта:\n{context}"
            ),
        },
    ]


def _answer_file(detail: TaskDetail, text: str, prompt_version: int | None) -> bytes:
    sources = "\n".join(_source_line(i) for i in detail.inputs) or "- без исходных"
    lines = [
        f"# {detail.title}",
        "",
        f"Поручил: {detail.issued_by}.",
        "",
        text,
        "",
        "## Исходные",
        sources,
        "",
        f"Подготовил {task_store.AI_LABEL}"
        + (f" (подсказка версии {prompt_version})" if prompt_version else "")
        + ". Данные объекта меняет человек.",
    ]
    return "\n".join(lines).encode("utf-8")


async def _second_try(
    gateway: LlmGateway,
    ai_class: str,
    messages: list[dict[str, str]],
    answer: str,
    faults: list[str],
    detail: TaskDetail,
    task_id: int,
    prompt_version: int | None,
) -> Any | None:
    """Ask once more with what code found in the edits; None when the model does not answer."""
    found = "\n".join(f"- {f}" for f in faults)
    asked = [
        *messages,
        {"role": "assistant", "content": answer},
        {
            "role": "user",
            "content": (
                f"Портал проверил блок правок и нашёл:\n{found}\n\n"
                "Исправь это и дай ответ заново целиком, в том же виде."
            ),
        },
    ]
    try:
        result = await gateway.complete(
            ai_class,  # type: ignore[arg-type]
            asked,
            task="ai-assignment",
            user=detail.issued_by,
            session_id=f"task-{task_id}",
            max_tokens=MAX_TOKENS.get(ai_class, 1500),
            timeout_s=TIMEOUT_S,
            metadata={
                "task_id": task_id,
                "instructed_by": detail.issued_by,
                "instruction": detail.title,
                "prompt_name": ai_prompt.PROMPT_NAME,
                "prompt_version": prompt_version,
                "second_try": True,
            },
        )
    except Exception as exc:  # the first answer stands
        logger.warning("AI assignment %s second try failed: %s", task_id, type(exc).__name__)
        return None
    return None if result.cut_off or not result.text.strip() else result


async def _wait(ctx: task_store.TaskContext, task_id: int, reason: str) -> None:
    await asyncio.to_thread(
        task_store.record_event, ctx, task_id, AI_PRINCIPAL, "ai_waiting", reason
    )


async def run(
    ctx: task_store.TaskContext, cfg: Settings, gateway: LlmGateway, task_id: int
) -> None:
    """Do one assignment: confirm inputs, ask the model, hand in the answer as a version."""
    _working.add(task_id)
    try:
        detail = await asyncio.to_thread(task_store.get_task, ctx, task_id, AI_PRINCIPAL)
        if detail.assignee.key != task_store.AI_PARTY or detail.state == "approved":
            return
        if detail.state == "inputs" or any(i.changed for i in detail.inputs):
            try:
                detail = await asyncio.to_thread(
                    task_store.confirm_inputs, ctx, task_id, AI_PRINCIPAL
                )
            except task_store.TaskError as exc:
                await _wait(ctx, task_id, f"{exc} Поручение ждёт исходных.")
                return
        context = await asyncio.to_thread(build_context, cfg, detail, ctx)
        part = _drafts(ctx, detail)
        if part is not None:
            # what stands on the walls comes first: the cut of a long context never takes it
            try:
                told = await asyncio.to_thread(section_draft.walls, cfg.repo_root, part)
            except (base_plan.BasePlanError, OSError, ValueError) as exc:
                # no plan of the house or no table of the part yet: nothing to draft from
                await _wait(ctx, task_id, f"Черновик раздела пока не из чего готовить: {exc}")
                return
            context = f"{told}\n\n{context[:_DRAFT_CONTEXT]}"
        prompt = await ai_prompt.system_prompt(cfg)
        ai_class = detail.ai_class or "work"
        messages = _messages(
            prompt.text, detail, context, section_draft.FORMAT if part is not None else ""
        )
        try:
            result = await gateway.complete(
                ai_class,  # type: ignore[arg-type]
                messages,
                task="ai-assignment",
                user=detail.issued_by,
                session_id=f"task-{task_id}",
                max_tokens=MAX_TOKENS.get(ai_class, 1500),
                timeout_s=TIMEOUT_S,
                metadata={
                    "task_id": task_id,
                    "instructed_by": detail.issued_by,
                    "instruction": detail.title,
                    "prompt_name": ai_prompt.PROMPT_NAME,
                    "prompt_version": prompt.version,
                },
            )
        except LlmUnavailable as exc:
            await _wait(ctx, task_id, f"{exc} Поручение ждёт: повторите, когда шлюз ответит.")
            return
        except Exception as exc:  # the model's error: the assignment waits, nothing changes
            logger.warning("AI assignment %s failed: %s", task_id, type(exc).__name__)
            await _wait(
                ctx,
                task_id,
                f"Шлюз моделей не ответил ({type(exc).__name__}). Поручение ждёт: повторите позже.",
            )
            return
        if not result.text.strip():
            await _wait(ctx, task_id, "Модель вернула пустой ответ. Поручение ждёт: повторите.")
            return
        if result.cut_off:
            # Half a document is not a result: a person could admit it without noticing.
            await _wait(
                ctx,
                task_id,
                "Ответ не поместился и оборван, поэтому не сдан. "
                "Разделите поручение на части или повторите.",
            )
            return
        text, files = result.text.strip(), []
        if part is not None and section_draft.nothing_to_edit(text):
            part = None  # the answer says why; there is no draft to keep
        if part is not None:
            try:
                trial = await asyncio.to_thread(section_draft.try_out, cfg.repo_root, part, text)
                faults = trial.faults
            except section_draft.SectionDraftError as exc:
                trial, faults = None, [str(exc)]
            if faults:
                # one more try with what code found; what it cannot mend goes to the person
                again = await _second_try(
                    gateway, ai_class, messages, text, faults, detail, task_id, prompt.version
                )
                if again is not None:
                    try:
                        better = await asyncio.to_thread(
                            section_draft.try_out, cfg.repo_root, part, again.text.strip()
                        )
                    except section_draft.SectionDraftError:
                        better = None
                    if better is not None and (
                        trial is None or len(better.faults) <= len(trial.faults)
                    ):
                        trial, result = better, again
            if trial is None:
                await _wait(
                    ctx,
                    task_id,
                    f"Правки не приняты порталом, черновик не сдан: {faults[0]} Повторите.",
                )
                return
            record = await asyncio.to_thread(
                section_draft.keep, cfg.repo_root, part, trial, task_id
            )
            said = await asyncio.to_thread(section_draft.outcome, cfg.repo_root, part, record)
            text = f"{trial.words}\n\n{said}"
            files = [(record["files"][0], trial.table.encode("utf-8"))]
        await asyncio.to_thread(
            task_store.submit_result,
            ctx,
            task_id,
            AI_PRINCIPAL,
            files=[("answer.md", _answer_file(detail, text, prompt.version)), *files],
            note=text,
            trace_id=result.trace_id,
        )
    except Exception:
        logger.exception("AI assignment %s crashed", task_id)
        await _wait(ctx, task_id, "Поручение не выполнено из-за ошибки портала. Повторите.")
    finally:
        _finished(task_id)


def start(ctx: task_store.TaskContext, cfg: Settings, gateway: LlmGateway, task_id: int) -> None:
    """Run the assignment in the background on the server's loop (gateway limits apply)."""
    if task_id in _working:
        return
    _working.add(task_id)  # visible as working from the first poll
    job = asyncio.get_running_loop().create_task(run(ctx, cfg, gateway, task_id))
    _jobs.add(job)
    job.add_done_callback(_jobs.discard)


def retry_allowed(detail: TaskDetail, principal: Principal) -> None:
    if detail.assignee.key != task_store.AI_PARTY:
        raise task_store.TaskError("Это задание человеку: повторять его ИИ-ГИП не может.")
    if detail.state not in {"inputs", "work", "check_failed"}:
        raise task_store.TaskError("Повторить можно поручение, которое ещё в работе.")
    if principal.role != "gip" and detail.approver.key not in issue_store.principal_parties(
        principal
    ):
        raise task_store.TaskForbiddenError("Повторить может тот, кто поручил.")


def record_decision(cfg: Settings, task_id: int, approved: bool, note: str = "") -> None:
    """Write the person's decision on the ИИ-ГИП's latest version to its trace."""
    trace_id, ai_class = task_store.latest_trace(task_id)
    if trace_id:
        llm_trace.schedule_score(
            cfg,
            trace_id=trace_id,
            name="approved",
            value=1.0 if approved else 0.0,
            comment=note or ("допущено" if approved else "возвращено"),
        )
    logger.info(
        "AI assignment %s (%s) %s", task_id, ai_class, "approved" if approved else "returned"
    )


# --- The desk ------------------------------------------------------------------------


def admitted_answer(key: str, input_kind: str, version: str) -> dict[str, Any] | None:
    """The latest admitted answer to a frequent instruction made from this version of an input.

    «Текст к альбому» written over release 2 and admitted by a person is the text of the
    album of release 2 and of no other; an answer nobody admitted is not taken.
    """
    want = task_store.input_key({"kind": input_kind})
    with transaction() as conn:
        rows = conn.execute(
            select(task_results)
            .join(tasks, tasks.c.id == task_results.c.task_id)
            .where(
                tasks.c.assignee == task_store.AI_PARTY,
                tasks.c.template_key.like(f"ai:{key}%"),
                task_results.c.status == "approved",
            )
            .order_by(task_results.c.id.desc())
        ).mappings()
        for r in rows:
            if (r["inputs"] or {}).get(want) == version:
                return {
                    "task": int(r["task_id"]),
                    "version": int(r["version"]),
                    "text": str(r["note"]),
                    "by": str(r["approved_by"] or ""),
                }
    return None


def desk(ctx: task_store.TaskContext, principal: Principal, gateway_ready: bool) -> AiDesk:
    mine = issue_store.principal_parties(principal)
    week_ago = datetime.now(UTC) - timedelta(days=7)
    with transaction() as conn:
        rows = list(
            conn.execute(
                select(tasks)
                .where(tasks.c.assignee == task_store.AI_PARTY)
                .order_by(tasks.c.updated_at.desc())
            ).mappings()
        )
        ids = [r["id"] for r in rows]
        results: dict[int, list[Any]] = {}
        for r in conn.execute(
            select(task_results)
            .where(task_results.c.task_id.in_(ids))
            .order_by(task_results.c.version.desc())
        ).mappings():
            results.setdefault(r["task_id"], []).append(r)
        last_wait: dict[int, Any] = {}
        for e in conn.execute(
            select(task_events).where(task_events.c.task_id.in_(ids)).order_by(task_events.c.id)
        ).mappings():
            if e["kind"] == "ai_waiting":
                last_wait[e["task_id"]] = e
            elif e["kind"] in {"result", "returned"}:
                last_wait.pop(e["task_id"], None)

    def item(r: Any) -> AiDeskItem:
        latest = (results.get(r["id"]) or [None])[0]
        decided = next(
            (x for x in results.get(r["id"], []) if x["status"] in {"approved", "returned"}),
            None,
        )
        wait = last_wait.get(r["id"])
        return AiDeskItem(
            id=r["id"],
            title=r["title"],
            issued_by=r["issued_by_name"],
            state=r["state"],
            state_label=task_store.STATE_LABELS[r["state"]],
            class_label=CLASS_LABELS.get(r["ai_class"] or "work", ""),
            excerpt=" ".join((latest["note"] if latest else "").split())[:220],
            checks_ok=all(c["ok"] for c in latest["checks"]) if latest else None,
            decided_by=(
                decided["approved_by"] if decided and decided["status"] == "approved" else None
            ),
            decision=decided["status"] if decided else None,
            waiting_reason=wait["body"] if wait and not is_working(r["id"]) else "",
            working=is_working(r["id"]),
            my_turn=r["ball_party"] in mine,
            updated_at=r["updated_at"].isoformat(),
        )

    waiting = [item(r) for r in rows if r["state"] == "approval"]
    working = [item(r) for r in rows if r["state"] in {"inputs", "work", "check_failed"}]
    done = [
        item(r)
        for r in rows
        if r["state"] == "approved"
        or any(x["status"] == "returned" for x in results.get(r["id"], []))
    ][:20]
    stats: dict[str, AiClassStat] = {
        c: AiClassStat(ai_class=c, label=label) for c, label in CLASS_LABELS.items()
    }
    for r in rows:
        stat = stats.get(r["ai_class"] or "work")
        for x in results.get(r["id"], []):
            if stat and x["status"] in {"approved", "returned"}:
                stat.decided += 1
                stat.returned += x["status"] == "returned"
    oldest = min((r["updated_at"] for r in rows if r["state"] == "approval"), default=None)
    stage = current_stage(ctx)
    return AiDesk(
        stage_label=ctx.template.stage_name(stage),
        waiting=sorted(waiting, key=lambda x: not x.my_turn),
        working=working,
        done=done,
        waiting_oldest_at=oldest.isoformat() if oldest else None,
        done_week=sum(
            1
            for r in rows
            for x in results.get(r["id"], [])
            if x["status"] == "approved" and x["approved_at"] and x["approved_at"] >= week_ago
        ),
        decided=sum(s.decided for s in stats.values()),
        returned=sum(s.returned for s in stats.values()),
        classes=list(stats.values()),
        quick=[
            AiQuickInstruction(key=a.key, title=a.title, class_label=CLASS_LABELS[a.ai_class])
            for a in ctx.template.ai_instructions_for(stage)
        ],
        gateway_ready=gateway_ready,
    )
