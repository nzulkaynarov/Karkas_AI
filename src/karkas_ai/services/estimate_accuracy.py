"""How accurate the estimate is: its accuracy class, read from the records (plan package 3.6).

The reference process (``docs/PROCESS.md``): the estimate grows more accurate with the stage —
class 5 (−30…+50 %) on the first contact, 4 on the concept, 3 on the project, 2 on the
working documentation, 1 (−5…+10 %) after the contractors' prices. The class stands next to
every sum. Code decides it from what the estimate is made of; nobody types it in:

* no bills of quantities, only the budget in the passport — class 5;
* bills of quantities of draft packages built from the model — class 4;
* every package with a sum admitted for signing — class 3;
* the same once the object is on a stage that asks for class 2 (its project was signed
  from outside, so these are working documents) — class 2;
* contractors' prices — class 1 (they come with Cycle 5).

[ASSUMPTION] The ranges of classes 4–2 are interpolated between the two the process names;
they are to be checked against the firm's practice.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from karkas_ai.services.passport_service import read_passport

RANGES = {5: "−30…+50 %", 4: "−20…+30 %", 3: "−15…+20 %", 2: "−10…+15 %", 1: "−5…+10 %"}


@dataclass(frozen=True)
class Accuracy:
    cls: int | None
    range: str
    basis: str

    @property
    def label(self) -> str:
        return f"класс {self.cls} · {self.range}" if self.cls else "класс не определён"


def _json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def accuracy(repo_root: Path, *, working_documents: bool) -> Accuracy:
    """The class of the current estimate; `working_documents`: the object is on a stage that
    asks for class 2, i.e. its project was signed from outside."""
    summary = _json(repo_root / "04_BUDGET_AND_PROCUREMENT" / "budget_summary.json")
    priced = [
        str(row.get("pkg"))
        for row in summary.get("packages", [])
        if isinstance(row, dict) and float(row.get("total_usd") or 0) > 0
    ]
    if priced:
        admitted = all(
            (meta := _json(repo_root / "03_DELIVERABLES" / pkg / "package_meta.json")).get(
                "current_version"
            )
            and meta.get("admitted_version") == meta.get("current_version")
            for pkg in priced
        )
        if admitted and working_documents:
            return Accuracy(2, RANGES[2], "по ведомостям допущенной рабочей документации")
        if admitted:
            return Accuracy(3, RANGES[3], "по ведомостям допущенных пакетов")
        return Accuracy(4, RANGES[4], "по ведомостям черновиков из модели")
    passport = read_passport(repo_root / "00_MASTER_CONTEXT")
    if passport.budget_cap.strip() and "budget_cap" not in passport.tbd_fields:
        return Accuracy(5, RANGES[5], "оценка по бюджету из паспорта")
    return Accuracy(None, "", "сметы ещё нет")
