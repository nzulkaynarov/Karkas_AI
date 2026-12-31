"""A new object: its folders, its passport, the plan of its house and its empty tables.

An object is a root of its own with the same folders as any other and a portal of its own
(`scripts/object_desk.py`). Nothing of it is written into code: its name and code are the
first fields of its passport, the plan of its house is read from the file its author drew,
and every section starts as an empty table the person who leads it takes, fills and returns.
"""

from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

from karkas_ai.services import (
    base_plan,
    ceilings,
    passport_service,
    section_files,
    section_return,
    sections,
)
from karkas_ai.services.room_views import FINISHES

DIRS = (
    "00_MASTER_CONTEXT/inputs_measurements",
    "00_MASTER_CONTEXT/site_photos",
    "00_MASTER_CONTEXT/equipment_datasheets",
    "01_BASE_GEOMETRY",
    "02_WORK_IN_PROGRESS/D01_Architecture_Layout",
    "02_WORK_IN_PROGRESS/D02_Electrical_Automation",
    "02_WORK_IN_PROGRESS/D03_MEP_HVAC_Plumbing",
    "02_WORK_IN_PROGRESS/D04_Custom_Fabrication",
    "02_WORK_IN_PROGRESS/D05_Visuals_Landscape",
    "03_DELIVERABLES",
    "04_BUDGET_AND_PROCUREMENT",
    "99_ARCHIVE",
)
#: The house's model under the name every reader of the base knows.
BASE = Path("01_BASE_GEOMETRY") / "dream_home.ifc"
_HEADS = {
    ceilings.TABLE: "помещение;тип;отметка;карниз;ниша;люки;решётки;примечание\n",
    FINISHES: "помещение;пол;стены;потолок\n",
}


class SetupError(RuntimeError):
    """The object cannot be set up; the text is for the person who creates it."""


def folders(root: Path) -> None:
    for name in DIRS:
        (root / name).mkdir(parents=True, exist_ok=True)


def passport(root: Path, name: str, code: str, by: str) -> None:
    """The first fields of the passport; the rest is filled in on «Исходные» → «Паспорт»."""
    passport_service.write(
        root / "00_MASTER_CONTEXT",
        {"object_name": {"value": name}, "project_code": {"value": code}},
        by,
    )


def tables(root: Path) -> list[str]:
    """An empty table for every section that has none yet: what a person takes first."""
    made = []
    for section in sections.points():
        path = root / section.table
        if not path.is_file():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(section_files.rows_csv([]), encoding="utf-8")
            made.append(section.name)
    for table, head in _HEADS.items():
        path = root / table
        if not path.is_file():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(head, encoding="utf-8")
    return made


def base(root: Path, ifc: Path, cad_python: Path, house: str) -> dict[str, Any]:
    """Take the author's file as the base of the house and read the plan from it.

    A file given again takes the place of the one before: the earlier one goes to the
    archive, the points of every section follow the walls of the new plan.
    """
    if not ifc.is_file():
        raise SetupError(f"Файла основы нет: {ifc}")
    target = root / BASE
    try:
        before = base_plan.load(root)
    except base_plan.BasePlanError:
        before = None
    kept: Path | None = None
    if target.is_file():
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        kept = root / "99_ARCHIVE" / "base" / f"{stamp}_{target.name}"
        kept.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(target, kept)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ifc, target)
    try:
        plan = base_plan.from_file(root, target, cad_python, house)
    except base_plan.BasePlanError as exc:
        if kept is not None:
            shutil.copy2(kept, target)  # the house keeps the file its plan was read from
        else:
            target.unlink()
        raise SetupError(str(exc)) from exc
    moved: list[str] = []
    if before is not None:
        for section in sections.points():
            path = root / section.table
            if not path.is_file():
                continue
            rows = section_files.parse_csv(path.read_text(encoding="utf-8"))
            now, said = section_files.reseat(rows, before, plan)
            if now != rows:
                path.write_text(section_files.rows_csv(now), encoding="utf-8")
            moved += [f"{section.name}: {line}" for line in said]
    return {"plan": plan, "archived": str(kept) if kept else "", "moved": moved}


def files(root: Path) -> list[str]:
    """The files for work of every part, made from the plan and the tables as they are."""
    out = [section_return.issue_plan(root).name]
    own = base_plan.given_file(base_plan.load(root))
    if own:  # the house as its author drew it, for whoever works over it in 3D
        shutil.copy2(root / BASE, root / section_return.OUT / own)
        out.append(own)
    for part in sections.parts(root):
        if isinstance(part, sections.Section) and not part.object:
            section = part
            section_return.issue(root, section)
            out += list(section.files)
    if (root / ceilings.TABLE).is_file():
        try:
            ceilings.issue(root)
            out += list(ceilings.FILES)
        except (ValueError, KeyError) as exc:
            out.append(f"потолки: {exc}")
    return out
