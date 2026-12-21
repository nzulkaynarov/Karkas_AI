"""The object template: stages, the assignments each stage issues, the ИИ-ГИП's instructions.

One JSON file per kind of object (``templates/objects/``); the portal's object uses the one
named by ``KARKAS_OBJECT_TEMPLATE``. Stages, sections and transition rules come from here,
not from code.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any


class TemplateError(ValueError):
    """The template file is missing or malformed."""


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


#: What starts a standing instruction; each is detected by code in services/ai_routines.py.
ROUTINE_TRIGGERS = (
    "issue_proposal",  # a proposal to change a size was made on an issue
    "task_question",  # the assignee asked a question on their assignment
    "design_task_issued",  # an assignment whose result is room views was issued
    "model_changed",  # the house in the model was rebuilt while room views are being made
    "daily",  # every day at `at` (the server's local time)
)
#: Who approves what a standing instruction prepares; "none" — it changes nothing.
ROUTINE_APPROVERS = ("role:gip", "task_approver", "section", "none")


@dataclass(frozen=True)
class AiRoutine:
    """A standing instruction: the ИИ-ГИП does it by itself on an event or on a schedule."""

    key: str
    stage: str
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

    def stage_gates(self, key: str) -> list[str]:
        return self.gates.get(key, [])

    def stage_name(self, key: str) -> str:
        return dict(self.stages).get(key, key)

    def stage_keys(self) -> list[str]:
        return [key for key, _ in self.stages]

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
        gates = {str(s["key"]): [str(g) for g in s.get("gates", [])] for s in data["stages"]}
        for stage, kinds in gates.items():
            unknown = [g for g in kinds if g not in GATE_KINDS]
            if unknown:
                raise TemplateError(f"Stage '{stage}' has unknown gates: {', '.join(unknown)}.")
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
            )
            if task.stage not in keys:
                raise TemplateError(f"Task '{task.key}' names an unknown stage '{task.stage}'.")
            section = task.assignee.removeprefix("domain:")
            if sections and task.assignee.startswith("domain:") and section not in dict(sections):
                raise TemplateError(f"Task '{task.key}' names an unknown section '{section}'.")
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
            )
            if item.stage != "*" and item.stage not in keys:
                raise TemplateError(f"Instruction '{item.key}' names an unknown stage.")
            if item.ai_class not in AI_CLASSES:
                raise TemplateError(f"Instruction '{item.key}' has an unknown class.")
            instructions.append(item)
        routines = []
        for raw in data.get("ai_routines", []):
            routine = AiRoutine(
                key=str(raw["key"]),
                stage=str(raw["stage"]),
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
            if routine.stage != "*" and routine.stage not in keys:
                raise TemplateError(f"Routine '{routine.key}' names an unknown stage.")
            if routine.trigger not in ROUTINE_TRIGGERS:
                raise TemplateError(f"Routine '{routine.key}' has an unknown trigger.")
            if routine.approver not in ROUTINE_APPROVERS:
                raise TemplateError(f"Routine '{routine.key}' has an unknown approver.")
            if routine.ai_class not in AI_CLASSES:
                raise TemplateError(f"Routine '{routine.key}' has an unknown class.")
            if routine.trigger == "daily" and not re.fullmatch(r"\d{2}:\d{2}", routine.at):
                raise TemplateError(f"Routine '{routine.key}' needs 'at' as HH:MM.")
            if routine.approver == "section" and routine.section not in dict(sections):
                raise TemplateError(f"Routine '{routine.key}' names an unknown section.")
            routines.append(routine)
    except (KeyError, TypeError) as exc:
        raise TemplateError(f"Malformed object template: {exc}") from exc
    if len({t.key for t in tasks}) != len(tasks):
        raise TemplateError("Task keys in the object template must be unique.")
    if len({a.key for a in instructions}) != len(instructions):
        raise TemplateError("Instruction keys in the object template must be unique.")
    if len({r.key for r in routines}) != len(routines):
        raise TemplateError("Routine keys in the object template must be unique.")
    if len(dict(sections)) != len(sections):
        raise TemplateError("Section keys in the object template must be unique.")
    return ObjectTemplate(
        name=str(data.get("name", "")),
        stages=stages,
        tasks=tasks,
        ai_instructions=instructions,
        ai_routines=routines,
        gates=gates,
        sections=sections,
        model_sections=model_sections,
    )


@lru_cache(maxsize=4)
def _load_cached(path: str, mtime_ns: int) -> ObjectTemplate:
    del mtime_ns
    return _parse(json.loads(Path(path).read_text(encoding="utf-8")))


def load_template(path: Path) -> ObjectTemplate:
    """Read the template; edits to the file are picked up without a restart."""
    if not path.is_file():
        raise TemplateError(f"Object template not found: {path}")
    return _load_cached(str(path), path.stat().st_mtime_ns)
