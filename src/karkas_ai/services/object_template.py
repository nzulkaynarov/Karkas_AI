"""The object template: stages of the object and the assignments each stage issues.

One JSON file per kind of object (``templates/objects/``); the portal's object uses the one
named by ``KARKAS_OBJECT_TEMPLATE``. Stages, sections and transition rules come from here,
not from code.
"""

from __future__ import annotations

import json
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


@dataclass(frozen=True)
class ObjectTemplate:
    name: str
    stages: list[tuple[str, str]]
    tasks: list[TemplateTask]

    def stage_name(self, key: str) -> str:
        return dict(self.stages).get(key, key)

    def stage_keys(self) -> list[str]:
        return [key for key, _ in self.stages]

    def task(self, key: str) -> TemplateTask | None:
        return next((t for t in self.tasks if t.key == key), None)


def _parse(data: dict[str, Any]) -> ObjectTemplate:
    try:
        stages = [(str(s["key"]), str(s["name"])) for s in data["stages"]]
        keys = {k for k, _ in stages}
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
            tasks.append(task)
    except (KeyError, TypeError) as exc:
        raise TemplateError(f"Malformed object template: {exc}") from exc
    if len({t.key for t in tasks}) != len(tasks):
        raise TemplateError("Task keys in the object template must be unique.")
    return ObjectTemplate(name=str(data.get("name", "")), stages=stages, tasks=tasks)


@lru_cache(maxsize=4)
def _load_cached(path: str, mtime_ns: int) -> ObjectTemplate:
    del mtime_ns
    return _parse(json.loads(Path(path).read_text(encoding="utf-8")))


def load_template(path: Path) -> ObjectTemplate:
    """Read the template; edits to the file are picked up without a restart."""
    if not path.is_file():
        raise TemplateError(f"Object template not found: {path}")
    return _load_cached(str(path), path.stat().st_mtime_ns)
