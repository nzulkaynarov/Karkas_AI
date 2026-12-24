"""The object template: stages, the assignments each stage issues, the ИИ-ГИП's instructions.

One JSON file per kind of object (``templates/objects/``); the portal's object uses the one
named by ``KARKAS_OBJECT_TEMPLATE``. Stages, sections and transition rules come from here,
not from code. The stages are those of the reference process (``docs/PROCESS.md``): each
names what it must produce, the gates to leave it, the outside parties who sign its result
(the firm never signs its own) and the package the portal hands them.
"""

from __future__ import annotations

import contextlib
import json
import logging
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any


class TemplateError(ValueError):
    """The template file is missing or malformed.

    ``ru`` is the reason in words for the one who leads the object (plan К2): it is shown on
    the portal when an edit of the file is refused; the message itself goes to the log.
    """

    def __init__(self, message: str, ru: str = "") -> None:
        super().__init__(message)
        self.ru = ru


@dataclass(frozen=True)
class TemplateTask:
    key: str
    stage: str
    title: str
    domain: str
    assignee: str
    approver: str
    brief: str = ""
    work_hint: str = ""
    work_link: str = ""
    inputs: list[dict[str, str]] = field(default_factory=list)
    checks: list[str] = field(default_factory=list)
    #: Who signs step 8 from outside: a signer key, "stage" (signed with the stage result)
    #: or "none" (internal work: it ends at step 6, nothing is signed).
    signed_by: str = "stage"
    #: The norm that requires this work (a key of the template's `norms`, plan package 3.9).
    norm: str = ""


#: A norm's status until a lawyer or the building authority confirmed its reference (Р17).
NORM_UNVERIFIED = "Нужно проверить по нормам"
NORM_VERIFIED = "Проверено"


@dataclass(frozen=True)
class Norm:
    """What the law asks for this class of object, kept as data with its reference (3.9)."""

    key: str
    stage: str
    text: str
    ref: str = ""
    status: str = NORM_UNVERIFIED

    @property
    def verified(self) -> bool:
        return self.status == NORM_VERIFIED and bool(self.ref)


#: Step 8 of an assignment that is not signed on its own.
SIGNED_WITH_STAGE = "stage"
INTERNAL = "none"

AI_CLASSES = ("reference", "work", "heavy", "fast")
#: Conditions to leave a stage; each is checked by code in services/object_stage.py.
GATE_KINDS = (
    "passport_filled",
    "tasks_approved",
    "openings_measured",
    "packages_fresh",
    "no_open_issues",
    "engineer_signatures",
    "model_fresh",
    # The estimate is at least as accurate as the stage asks (`estimate_class`, 3.6).
    "estimate_class",
    # Every norm the stage's conditions rest on has a checked reference (3.9, Р17).
    "norms_verified",
    # The stage result is signed from outside on the package the portal assembles (3.3).
    "outcome_signed",
)


@dataclass(frozen=True)
class AiInstruction:
    """A frequent instruction to the ИИ-ГИП; ``stage`` ``*`` means every stage."""

    key: str
    stage: str
    title: str
    ai_class: str
    domain: str
    brief: str
    inputs: list[dict[str, str]] = field(default_factory=list)
    draft: str = ""  # the part whose table the answer edits, taken as a return (section_draft)


#: What starts a standing instruction; each is detected by code in services/ai_routines.py.
ROUTINE_TRIGGERS = (
    "issue_proposal",  # a proposal to change a size was made on an issue
    "task_question",  # the assignee asked a question on their assignment
    "design_task_issued",  # an assignment whose result is room views was issued
    "daily",  # every day at `at` (the server's local time)
)
#: Who approves what a standing instruction prepares; "none" — it changes nothing.
ROUTINE_APPROVERS = ("role:gip", "task_approver", "section", "none")


@dataclass(frozen=True)
class AiRoutine:
    """A standing instruction: the ИИ-ГИП does it by itself on an event or on a schedule."""

    key: str
    title: str
    trigger: str
    when: str
    prepares: str
    approver: str
    ai_class: str
    domain: str
    brief: str = ""
    at: str = ""
    section: str = ""
    enabled: bool = True
    inputs: list[dict[str, str]] = field(default_factory=list)
    #: The stages it works on (plan package 3.8); empty means every stage.
    stages: tuple[str, ...] = ()

    def works_on(self, stage: str) -> bool:
        return not self.stages or stage in self.stages


@dataclass(frozen=True)
class StageInfo:
    """What a stage must produce, who signs its result from outside, what they are handed."""

    outcome: str
    signed_by: list[str]
    package: list[str]
    #: The estimate accuracy class the stage needs to be left (5 rough … 1 firm), if any.
    estimate_class: int | None = None


@dataclass(frozen=True)
class ObjectTemplate:
    name: str
    stages: list[tuple[str, str]]
    tasks: list[TemplateTask]
    ai_instructions: list[AiInstruction] = field(default_factory=list)
    ai_routines: list[AiRoutine] = field(default_factory=list)
    gates: dict[str, list[str]] = field(default_factory=dict)
    #: The object's sections (disciplines): key and people's name.
    sections: list[tuple[str, str]] = field(default_factory=list)
    #: Sections whose leads arrange furniture, light and finishes in the model editor.
    model_sections: frozenset[str] = frozenset()
    #: Outside parties who sign stage results: key and people's name.
    signers: list[tuple[str, str]] = field(default_factory=list)
    stage_info: dict[str, StageInfo] = field(default_factory=dict)
    #: A stage key used before the reference process -> (the stage it is now, its name then).
    former: dict[str, tuple[str, str]] = field(default_factory=dict)
    #: The class of object this template is for (key and people's name), see classes.json.
    object_class: tuple[str, str] = ("", "")
    #: What the law asks, with references or «Нужно проверить по нормам» (3.9).
    norms: list[Norm] = field(default_factory=list)

    def norm(self, key: str) -> Norm | None:
        return next((n for n in self.norms if n.key == key), None)

    def stage_norms(self, stage: str) -> list[Norm]:
        """The norms a stage's conditions rest on: its own and those of its assignments."""
        stage = self.resolve_stage(stage)
        keys = [n.key for n in self.norms if n.stage == stage]
        keys += [t.norm for t in self.tasks if t.stage == stage and t.norm]
        return [n for k in dict.fromkeys(keys) if (n := self.norm(k))]

    def stage_gates(self, key: str) -> list[str]:
        return self.gates.get(key, [])

    def stage_name(self, key: str) -> str:
        """The stage's name; a former key reads with the name it had when it was recorded."""
        names = dict(self.stages)
        if key in names:
            return names[key]
        return self.former[key][1] if key in self.former else key

    def stage_keys(self) -> list[str]:
        return [key for key, _ in self.stages]

    def resolve_stage(self, key: str) -> str:
        """The current stage for a key, a former one included; unknown keys pass through."""
        return self.former[key][0] if key in self.former else key

    def stage_aliases(self, key: str) -> list[str]:
        """The key and every former key that now means it (to find older records)."""
        return [key, *(old for old, (new, _) in self.former.items() if new == key)]

    def stage_number(self, key: str) -> int:
        """Stages are numbered from 0, as in the reference process."""
        return self.stage_keys().index(self.resolve_stage(key))

    def signed_by_ok(self, value: str) -> bool:
        return value in {SIGNED_WITH_STAGE, INTERNAL} or value in dict(self.signers)

    def signed_by_label(self, value: str) -> str:
        """People's words for who signs an assignment's result."""
        if value == SIGNED_WITH_STAGE:
            return "В составе итога стадии"
        if value == INTERNAL:
            return "Не подписывается: внутренняя работа"
        return dict(self.signers).get(value, value)

    def signer_names(self, stage: str) -> list[str]:
        info = self.stage_info.get(self.resolve_stage(stage))
        names = dict(self.signers)
        return [names[k] for k in info.signed_by] if info else []

    def task(self, key: str) -> TemplateTask | None:
        return next((t for t in self.tasks if t.key == key), None)

    def ai_instruction(self, key: str) -> AiInstruction | None:
        return next((a for a in self.ai_instructions if a.key == key), None)

    def ai_routine(self, key: str) -> AiRoutine | None:
        return next((r for r in self.ai_routines if r.key == key), None)

    def ai_instructions_for(self, stage: str | None) -> list[AiInstruction]:
        return [a for a in self.ai_instructions if a.stage in {"*", stage}]


def _parse(data: dict[str, Any]) -> ObjectTemplate:
    try:
        stages = [(str(s["key"]), str(s["name"])) for s in data["stages"]]
        keys = {k for k, _ in stages}
        named = dict(stages)
        signers = [(str(p["key"]), str(p["name"])) for p in data.get("signers", [])]
        stage_info: dict[str, StageInfo] = {}
        former: dict[str, tuple[str, str]] = {}
        for raw_stage in data["stages"]:
            key = str(raw_stage["key"])
            signed_by = [str(k) for k in raw_stage.get("signed_by", [])]
            unknown_signers = [k for k in signed_by if k not in dict(signers)]
            if unknown_signers:
                raise TemplateError(
                    f"Stage '{key}' names unknown signers: {', '.join(unknown_signers)}.",
                    f"Стадия «{named[key]}» называет подписантов, которых нет среди сторон "
                    f"шаблона: {_quoted(unknown_signers)}.",
                )
            estimate = raw_stage.get("estimate_class")
            if estimate is not None and int(estimate) not in range(1, 6):
                raise TemplateError(
                    f"Stage '{key}' asks for an estimate class outside 1–5.",
                    f"Стадия «{named[key]}» требует класс точности сметы вне 1–5.",
                )
            stage_info[key] = StageInfo(
                outcome=str(raw_stage.get("outcome", "")),
                signed_by=signed_by,
                package=[str(item["label"]) for item in raw_stage.get("package", [])],
                estimate_class=int(estimate) if estimate is not None else None,
            )
            if "estimate_class" in raw_stage.get("gates", []) and estimate is None:
                raise TemplateError(
                    f"Stage '{key}' checks the estimate but names no class.",
                    f"Стадия «{named[key]}» проверяет смету, но не называет нужный класс точности.",
                )
            for old in raw_stage.get("former", []):
                old_key = str(old["key"])
                if old_key in keys or old_key in former:
                    raise TemplateError(
                        f"Former stage key '{old_key}' is used twice.",
                        f"Прежний ключ стадии «{old_key}» указан дважды.",
                    )
                former[old_key] = (key, str(old["name"]))
        gates = {str(s["key"]): [str(g) for g in s.get("gates", [])] for s in data["stages"]}
        for stage, kinds in gates.items():
            unknown = [g for g in kinds if g not in GATE_KINDS]
            if unknown:
                which = (
                    f"условие ворот {_quoted(unknown)}, которого"
                    if len(unknown) == 1
                    else f"условия ворот {_quoted(unknown)}, которых"
                )
                raise TemplateError(
                    f"Stage '{stage}' has unknown gates: {', '.join(unknown)}.",
                    f"Стадия «{named[stage]}» называет {which} портал не знает. Если условие "
                    "новое, портал нужно обновить.",
                )
        sections = [(str(s["key"]), str(s["name"])) for s in data.get("sections", [])]
        model_sections = frozenset(
            str(s["key"]) for s in data.get("sections", []) if s.get("edits_model")
        )
        tasks = []
        for raw in data.get("tasks", []):
            task = TemplateTask(
                key=str(raw["key"]),
                stage=str(raw["stage"]),
                title=str(raw["title"]),
                domain=str(raw["domain"]),
                assignee=str(raw["assignee"]),
                approver=str(raw.get("approver", "role:gip")),
                brief=str(raw.get("brief", "")),
                work_hint=str(raw.get("work_hint", "")),
                work_link=str(raw.get("work_link", "")),
                inputs=[dict(i) for i in raw.get("inputs", [])],
                checks=[str(c) for c in raw.get("checks", [])],
                signed_by=str(raw.get("signed_by", SIGNED_WITH_STAGE)),
                norm=str(raw.get("norm") or ""),
            )
            if task.signed_by not in {SIGNED_WITH_STAGE, INTERNAL} | set(dict(signers)):
                raise TemplateError(
                    f"Task '{task.key}' names an unknown signer.",
                    f"Задание «{task.title}» называет подписанта «{task.signed_by}», которого "
                    "нет среди сторон шаблона.",
                )
            if task.assignee == task.approver:
                # The reference process: the author never admits their own result.
                raise TemplateError(
                    f"Task '{task.key}' is admitted by its own assignee.",
                    f"Задание «{task.title}» допускает тот же, кто его выполняет: свой "
                    "результат не допускают.",
                )
            if task.stage not in keys:
                raise TemplateError(
                    f"Task '{task.key}' names an unknown stage '{task.stage}'.",
                    f"Задание «{task.title}» относится к стадии «{task.stage}», которой нет "
                    "в шаблоне.",
                )
            section = task.assignee.removeprefix("domain:")
            if sections and task.assignee.startswith("domain:") and section not in dict(sections):
                raise TemplateError(
                    f"Task '{task.key}' names an unknown section '{section}'.",
                    f"Задание «{task.title}» назначено разделу «{section}», которого нет "
                    "в шаблоне.",
                )
            tasks.append(task)
        instructions = []
        for raw in data.get("ai_instructions", []):
            item = AiInstruction(
                key=str(raw["key"]),
                stage=str(raw["stage"]),
                title=str(raw["title"]),
                ai_class=str(raw["class"]),
                domain=str(raw["domain"]),
                brief=str(raw["brief"]),
                inputs=[dict(i) for i in raw.get("inputs", [])],
                draft=str(raw.get("draft", "")),
            )
            if item.stage != "*" and item.stage not in keys:
                raise TemplateError(
                    f"Instruction '{item.key}' names an unknown stage.",
                    f"Поручение ИИ-ГИП «{item.title}» относится к стадии «{item.stage}», "
                    "которой нет в шаблоне.",
                )
            if item.ai_class not in AI_CLASSES:
                raise TemplateError(
                    f"Instruction '{item.key}' has an unknown class.",
                    f"Поручение ИИ-ГИП «{item.title}» называет неизвестный вид работы "
                    f"«{item.ai_class}».",
                )
            instructions.append(item)
        routines = []
        for raw in data.get("ai_routines", []):
            if "stage" in raw or not isinstance(raw.get("stages", []), list):
                # One form only (plan К9): a list of stages, or none for every stage.
                raise TemplateError(
                    f"Routine '{raw.get('key')}' names its stages as a list.",
                    f"Постоянное поручение «{raw.get('title') or raw.get('key')}»: стадии "
                    "записываются списком.",
                )
            routine = AiRoutine(
                key=str(raw["key"]),
                stages=tuple(str(s) for s in raw.get("stages", [])),
                title=str(raw["title"]),
                trigger=str(raw["trigger"]),
                when=str(raw["when"]),
                prepares=str(raw["prepares"]),
                approver=str(raw["approver"]),
                ai_class=str(raw.get("class", "work")),
                domain=str(raw.get("domain", "D01_Architecture_Layout")),
                brief=str(raw.get("brief", "")),
                at=str(raw.get("at", "")),
                section=str(raw.get("section", "")),
                enabled=bool(raw.get("enabled", True)),
                inputs=[dict(i) for i in raw.get("inputs", [])],
            )
            said = f"Постоянное поручение «{routine.title}»"
            if any(s not in keys for s in routine.stages):
                raise TemplateError(
                    f"Routine '{routine.key}' names an unknown stage.",
                    f"{said} относится к стадии, которой нет в шаблоне.",
                )
            if routine.trigger not in ROUTINE_TRIGGERS:
                raise TemplateError(
                    f"Routine '{routine.key}' has an unknown trigger.",
                    f"{said} называет неизвестный повод запуска «{routine.trigger}».",
                )
            if routine.approver not in ROUTINE_APPROVERS:
                raise TemplateError(
                    f"Routine '{routine.key}' has an unknown approver.",
                    f"{said} называет неизвестного допускающего «{routine.approver}».",
                )
            if routine.ai_class not in AI_CLASSES:
                raise TemplateError(
                    f"Routine '{routine.key}' has an unknown class.",
                    f"{said} называет неизвестный вид работы «{routine.ai_class}».",
                )
            if routine.trigger == "daily" and not re.fullmatch(r"\d{2}:\d{2}", routine.at):
                raise TemplateError(
                    f"Routine '{routine.key}' needs 'at' as HH:MM.",
                    f"{said} запускается каждый день, но время записано не как ЧЧ:ММ.",
                )
            if routine.approver == "section" and routine.section not in dict(sections):
                raise TemplateError(
                    f"Routine '{routine.key}' names an unknown section.",
                    f"{said} называет раздел «{routine.section}», которого нет в шаблоне.",
                )
            routines.append(routine)
    except (KeyError, TypeError) as exc:
        raise TemplateError(f"Malformed object template: {exc}", describe(exc)) from exc
    for what, said, items in (
        ("Task", "задания", [t.key for t in tasks]),
        ("Instruction", "поручения ИИ-ГИП", [a.key for a in instructions]),
        ("Routine", "постоянного поручения", [r.key for r in routines]),
        ("Section", "раздела", [k for k, _ in sections]),
        ("Stage", "стадии", [k for k, _ in stages]),
        ("Signer", "стороны", [k for k, _ in signers]),
    ):
        twice = _twice(items)
        if twice:
            raise TemplateError(
                f"{what} keys in the object template must be unique.",
                f"Ключ {said} {_quoted(twice)} встречается в шаблоне дважды.",
            )
    try:
        norms = _norms(data)
    except (KeyError, TypeError) as exc:
        raise TemplateError(f"Malformed object template: {exc}", describe(exc)) from exc
    for n in norms:
        said = f"Норма «{_short(n.text)}»"
        if n.stage not in keys:
            raise TemplateError(
                f"Norm '{n.key}' names an unknown stage.",
                f"{said} относится к стадии «{n.stage}», которой нет в шаблоне.",
            )
        if n.status not in {NORM_UNVERIFIED, NORM_VERIFIED}:
            raise TemplateError(
                f"Norm '{n.key}' has an unknown status.",
                f"{said} отмечена неизвестной отметкой «{n.status}».",
            )
        if n.status == NORM_VERIFIED and not n.ref:
            raise TemplateError(
                f"Norm '{n.key}' is marked checked without a reference.",
                f"{said} отмечена «{NORM_VERIFIED}» без ссылки на документ.",
            )
    twice = _twice([n.key for n in norms])
    if twice:
        raise TemplateError(
            "Norm keys in the object template must be unique.",
            f"Ключ нормы {_quoted(twice)} встречается в шаблоне дважды.",
        )
    unknown_norms = [t for t in tasks if t.norm and t.norm not in {n.key for n in norms}]
    if unknown_norms:
        raise TemplateError(
            f"Tasks name unknown norms: {', '.join(t.key for t in unknown_norms)}.",
            "Задания ссылаются на нормы, которых нет в шаблоне: "
            f"{_quoted([t.title for t in unknown_norms])}.",
        )
    return ObjectTemplate(
        name=str(data.get("name", "")),
        norms=norms,
        stages=stages,
        tasks=tasks,
        ai_instructions=instructions,
        ai_routines=routines,
        gates=gates,
        sections=sections,
        model_sections=model_sections,
        signers=signers,
        stage_info=stage_info,
        former=former,
        object_class=(
            str(data.get("object_class", {}).get("key", "")),
            str(data.get("object_class", {}).get("name", "")),
        ),
    )


def _norms(data: dict[str, Any]) -> list[Norm]:
    return [
        Norm(
            key=str(n["key"]),
            stage=str(n["stage"]),
            text=str(n["text"]),
            ref=str(n.get("ref") or ""),
            status=str(n.get("status") or NORM_UNVERIFIED),
        )
        for n in data.get("norms", [])
    ]


def _quoted(items: list[str]) -> str:
    return ", ".join(f"«{i}»" for i in items)


def _twice(items: list[str]) -> list[str]:
    return sorted({i for i in items if items.count(i) > 1})


def _short(text: str, limit: int = 80) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


# What the JSON reader's message means, in words (the reader names the place it stopped at).
_JSON_SAYS = (
    ("Expecting ',' delimiter", "пропущена запятая"),
    ("Expecting ':' delimiter", "пропущено двоеточие после названия поля"),
    ("Expecting property name", "лишняя запятая перед скобкой или название поля без кавычек"),
    ("Expecting value", "пропущено значение или стоит лишняя запятая"),
    ("Unterminated string", "не закрыта кавычка"),
    ("Invalid control character", "перенос строки внутри текста в кавычках"),
    ("Invalid \\escape", "неверная обратная косая черта в тексте"),
    ("Extra data", "лишний текст после конца шаблона"),
)


def describe(exc: BaseException) -> str:
    """Why the template does not read, in words for the one who leads the object."""
    if isinstance(exc, TemplateError) and exc.ru:
        return exc.ru
    if isinstance(exc, json.JSONDecodeError):
        what = next(
            (said for start, said in _JSON_SAYS if exc.msg.startswith(start)),
            "нарушена запись: проверьте запятые, кавычки и скобки",
        )
        return f"В файле ошибка около строки {exc.lineno}: {what}."
    if isinstance(exc, KeyError) and exc.args:
        return f"В шаблоне не хватает обязательного поля «{exc.args[0]}»."
    if isinstance(exc, UnicodeDecodeError):
        return "Файл сохранён не в кодировке UTF-8."
    if isinstance(exc, TypeError | ValueError | KeyError):
        return "Значение в шаблоне записано не в том виде: например, текст вместо списка."
    return "Шаблон не прошёл проверку: подробности в журнале портала."


@lru_cache(maxsize=4)
def _load_cached(path: str, mtime_ns: int) -> ObjectTemplate:
    del mtime_ns
    return _parse(json.loads(Path(path).read_text(encoding="utf-8")))


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Refusal:
    """An edit of the template file the portal could not read (plan К2)."""

    path: Path
    #: the file is gone (deleted or renamed), not unreadable
    missing: bool
    #: why, in words, for the one who leads the object
    reason: str
    #: the refused edit: the file's time, or when the file was found gone
    changed_at: datetime
    #: the time of the file version still in use; None when the process has none to use
    good_since: datetime | None


# The last version of each template file that read cleanly, with that file's time.
_last_good: dict[str, tuple[ObjectTemplate, int]] = {}
# The refused edit of each file (one log line per edit, not one per request).
_refused: dict[str, tuple[int, Refusal]] = {}


def _file_time(mtime_ns: int) -> datetime:
    return datetime.fromtimestamp(mtime_ns / 1e9, UTC)


def _refuse(path: Path, mtime_ns: int, exc: BaseException | None) -> None:
    """Record the refused edit once; the time of a missing file is when it was found gone."""
    known = _refused.get(str(path))
    if known is not None and known[0] == mtime_ns:
        return
    good = _last_good.get(str(path))
    refusal = Refusal(
        path=path,
        missing=exc is None,
        reason="Файл удалён или переименован." if exc is None else describe(exc),
        changed_at=datetime.now(UTC) if exc is None else _file_time(mtime_ns),
        good_since=_file_time(good[1]) if good else None,
    )
    _refused[str(path)] = (mtime_ns, refusal)
    why = "is gone" if exc is None else f"does not read ({exc})"
    if good:
        logger.error("Object template %s %s: the last good version stays in use", path, why)
    else:
        logger.error("Object template %s %s: there is no good version to use", path, why)


def load_template(path: Path) -> ObjectTemplate:
    """Read the template; edits to the file are picked up without a restart.

    An edit this process cannot read (a typo, or a gate kind newer than its code) never breaks
    a page: the last version that read cleanly stays in use, the error goes to the log and the
    one who leads the object sees why (``refusal``).
    """
    good = _last_good.get(str(path))
    if not path.is_file():
        _refuse(path, 0, None)
        if good:
            return good[0]
        raise TemplateError(f"Object template not found: {path}", "Файл удалён или переименован.")
    mtime_ns = path.stat().st_mtime_ns
    try:
        template = _load_cached(str(path), mtime_ns)
    except (TemplateError, ValueError, KeyError, TypeError) as exc:
        _refuse(path, mtime_ns, exc)
        if good is None:
            raise
        return good[0]
    _last_good[str(path)] = (template, mtime_ns)
    _refused.pop(str(path), None)
    return template


def refusal(path: Path) -> Refusal | None:
    """The edit of this template file the portal refused, while the file does not read."""
    # No good version either: the refusal says so (good_since is None).
    with contextlib.suppress(TemplateError, ValueError, KeyError, TypeError):
        load_template(path)
    known = _refused.get(str(path))
    return known[1] if known else None
