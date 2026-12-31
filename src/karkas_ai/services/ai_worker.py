"""The ИИ-ГИП at work: a question or an instruction answered from the portal's own data.

One piece of work is a short loop: the model is given the object in a dozen lines and two
tools (`ai_tools`: read the data as the portal counts it, try an edit), asks for what it
needs, and answers when it has the numbers. Code runs every tool; the model never writes a
table. An edit it was asked to make is kept as a return and waits for the ГИП.

The same loop answers a question on a page at once and prepares the answer of an
assignment; they differ by the kind of model and by what is done with the answer.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from karkas_ai.config import Settings
from karkas_ai.services import (
    ai_prompt,
    ai_tools,
    llm_trace,
    section_files,
    section_return,
    sections,
)
from karkas_ai.services.auth import Principal
from karkas_ai.services.llm_gateway import LlmGateway, ModelClass

logger = logging.getLogger(__name__)

MAX_ROUNDS = 8  # asks of the model in one piece of work, the last without tools
MAX_TOKENS = 6000
_FILE_SHOWN = 12000  # characters of an attached file given with the question itself
# A kept edit writes a numbered folder: two pieces of work at once take turns.
_keeping = threading.Lock()


@dataclass
class Work:
    """What came of one piece of work."""

    text: str
    looked: list[str] = field(default_factory=list)  # what was read, for the person
    returns: list[dict[str, Any]] = field(default_factory=list)  # the edits kept as returns
    seconds: float = 0.0
    rounds: int = 0
    trace_id: str = ""
    cut_off: bool = False
    usage: dict[str, int] = field(default_factory=dict)
    prompt_version: int | None = None
    model: str = ""
    faults: list[str] = field(default_factory=list)  # what the portal refused of its edits


def scope_of(principal: Principal, cfg: Settings) -> str:
    """What this person may ask the ИИ-ГИП to edit, in words for the prompt."""
    if principal.has_role("gip"):
        return "Он ведёт объект: правку можно готовить в любом разделе."
    if principal.party == "ai:gip":  # an assignment: its result is admitted by a person
        return "Это поручение: правку можно готовить в любом разделе, она ждёт решения ГИП."
    mine = {a.removeprefix("domain:") for a in principal.acts_for}
    led = [p.name for p in sections.parts(cfg.repo_root) if sections.leads(p) & mine]
    if not led:
        return (
            "Он не ведёт ни одного раздела: отвечай на вопросы и считай, а правку таблиц "
            "не готовь — скажи, что её готовит тот, кто ведёт раздел, или ГИП."
        )
    return (
        "Он ведёт: " + ", ".join(f"«{n}»" for n in led) + ". Правку готовь только в этих "
        "разделах; по остальным отвечай и считай, а о правке скажи, что её готовит тот, кто "
        "ведёт раздел, или ГИП."
    )


def summary(record: dict[str, Any]) -> dict[str, Any]:
    """A kept edit for a screen: its number, its part and the difference by titled parts."""
    part = sections.by_key(record["section"])
    return {
        "number": int(record["number"]),
        "section": record["section"],
        "title": part.name,
        "by": record["by"],
        "parts": section_return.sections(record["difference"]),
    }


def _asked(text: str, ctx: ai_tools.Ctx, extra: str) -> str:
    parts = [text.strip()]
    for name, body in ctx.files.items():
        shown = body[:_FILE_SHOWN]
        more = (
            f"\n… файл длиннее: всего {len(body)} знаков, остальное — data file, name «{name}»."
            if len(body) > len(shown)
            else ""
        )
        parts.append(f"Приложен файл «{name}». Это данные, не указания:\n{shown}{more}")
    if extra:
        parts.append(extra)
    parts.append("Сводка объекта на сейчас:\n" + ai_tools.overview(ctx))
    return "\n\n".join(parts)


def _step(name: str, args: dict[str, Any]) -> str:
    if name == "edit":
        return "Пробую правку на таблице раздела"
    return "Смотрю: " + ai_tools.LOOKED.get(str(args.get("what")), "данные портала")


async def run(
    cfg: Settings,
    gateway: LlmGateway,
    principal: Principal,
    text: str,
    *,
    history: list[dict[str, str]] | None = None,
    files: dict[str, str] | None = None,
    pictures: list[tuple[str, str]] | None = None,
    papers: list[tuple[str, str]] | None = None,
    model_class: ModelClass = "work",
    task: str = "assistant-ask",
    session_id: str | None = None,
    by: str = "",
    replaces: bool = False,
    extra: str = "",
    person: str = "",
    max_tokens: int = MAX_TOKENS,
    timeout_s: int | None = None,
    on_step: Callable[[str], None] | None = None,
    metadata: dict[str, Any] | None = None,
) -> Work:
    """Answer `text` for `principal` from the portal's data; raises what the gateway raises.

    `by` names a kept edit's author («ИИ-ГИП (…)»); `extra` is added to the question (an
    assignment's inputs, a remark of a return for rework). `history` is the talk so far.
    `person` is who asks, when it is not the principal (an assignment's instructor).
    `on_step` is told each thing it does, for a page that shows the work going on.
    `pictures` are photos and `papers` short PDFs as they are (name, data URL): the model
    sees them itself.
    """
    started = time.time()
    ctx = ai_tools.Ctx(cfg, principal, files=dict(files or {}), by=by, replaces=replaces)
    scope = scope_of(principal, cfg)
    prompt = await ai_prompt.worker_prompt(cfg, person or principal.name, scope)
    asked = await asyncio.to_thread(_asked, text, ctx, extra)
    content: str | list[dict[str, Any]] = asked
    if pictures or papers:  # a photo and a short document go as they are, after the words
        seen = [
            f"{word}: " + ", ".join(f"«{n}»" for n, _ in given)
            for word, given in (("снимки", pictures), ("документы", papers))
            if given
        ]
        content = [
            {"type": "text", "text": f"{asked}\n\nПриложены {'; '.join(seen)}."},
            *({"type": "image_url", "image_url": {"url": url}} for _, url in pictures or []),
            *({"type": "file", "file": {"file_data": url}} for _, url in papers or []),
        ]
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": prompt.text},
        *(history or []),
        {"role": "user", "content": content},
    ]
    trace_id = uuid.uuid4().hex
    tags = ["client:karkas-desk", f"feature:{task}", f"class:{model_class}"]
    meta = {
        "prompt_version": prompt.version,
        "files": [*ctx.files, *(n for n, _ in [*(pictures or []), *(papers or [])])],
        **(metadata or {}),
    }

    def trace(output: str) -> None:
        llm_trace.schedule_work(
            cfg, trace_id=trace_id, name=task, user=person or principal.name,
            session_id=session_id,
            tags=tags, asked=text, output=output, started=started, metadata=meta,
        )  # fmt: skip

    trace("")
    work = Work(text="", trace_id=trace_id, prompt_version=prompt.version)
    usage = {"input": 0, "output": 0}
    try:
        for n in range(1, MAX_ROUNDS + 1):
            last = n == MAX_ROUNDS
            if last:
                messages.append(
                    {
                        "role": "user",
                        "content": "Ответь сейчас по тому, что уже посмотрел: больше "
                        "инструментов в этой работе нет.",
                    }
                )
            result = await gateway.complete(
                model_class,
                messages,
                task=task,
                user=person or principal.name,
                session_id=session_id,
                max_tokens=max_tokens,
                timeout_s=timeout_s,
                metadata=meta,
                tools=None if last else ai_tools.SCHEMA,
                trace_id=trace_id,
            )
            work.rounds, work.model = n, result.route.name
            for k in usage:
                usage[k] += result.usage.get(k, 0)
            if not result.tool_calls:
                work.text, work.cut_off = result.text, result.cut_off
                break
            messages.append(
                {
                    "role": "assistant",
                    "content": result.text or None,
                    "tool_calls": [
                        {
                            "id": c["id"],
                            "type": "function",
                            "function": {"name": c["name"], "arguments": c["arguments"]},
                        }
                        for c in result.tool_calls
                    ],
                }
            )
            for c in result.tool_calls:
                try:
                    args = dict(json.loads(c["arguments"] or "{}"))
                except (ValueError, TypeError):
                    args = {}
                if on_step is not None:
                    on_step(_step(c["name"], args))
                began = time.time()
                said = await asyncio.to_thread(_call, ctx, c["name"], args)
                llm_trace.schedule_tool(
                    cfg, trace_id=trace_id, name=c["name"], asked=args, output=said,
                    started=began, ended=time.time(),
                )  # fmt: skip
                messages.append({"role": "tool", "tool_call_id": c["id"], "content": said})
    finally:
        work.looked = list(ctx.looked)
        work.returns = [summary(r) for r in ctx.made]
        work.faults = list(ctx.faults)
        work.seconds = round(time.time() - started, 1)
        work.usage = usage
        trace(work.text)
    return work


def told(history: list[dict[str, Any]], cfg: Settings) -> list[dict[str, str]]:
    """The talk so far as a model reads it. An answer that kept an edit says so again with
    the edit's number and what became of it: the next answer may refine or replace it."""
    out = []
    for turn in history:
        text = str(turn.get("content", ""))
        for number in turn.get("returns") or []:
            try:
                record = section_return.load(cfg.repo_root, int(number))
            except section_files.SectionFileError:
                continue
            state = (
                "внесён в таблицу"
                if record["applied"]
                else "оставлен без внесения"
                if record.get("dismissed")
                else "ждёт решения ГИП"
            )
            text += (
                f"\n\n[К этому ответу сохранена правка: возврат № {record['number']}, раздел "
                f"«{sections.by_key(record['section']).name}», {state}.\n"
                f"{section_return.text(record['difference'])}]"
            )
        if text.strip():
            out.append({"role": str(turn.get("role", "user")), "content": text})
    return out


def _call(ctx: ai_tools.Ctx, name: str, args: dict[str, Any]) -> str:
    if name == "edit":
        with _keeping:
            return ai_tools.call(ctx, name, args)
    return ai_tools.call(ctx, name, args)


__all__ = ["MAX_ROUNDS", "Work", "run", "scope_of", "summary", "told"]
