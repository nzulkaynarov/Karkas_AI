"""The plan of an object of the plot: its rooms, walls and openings, read from its file.

`scripts/object_plan_worker.py` measures them from the bodies of the author's file in the
same pass as the quantities; the measures lie in the object's `takeoff.json`. Here they
become the plan a section is drawn over, in the shape of the plan of the house
(`services/base_plan.py`): the same reader of points, drawings and sheets takes either.

A file carries no names of rooms. A room is «Помещение N» until a row of the table
`object_rooms.csv` (`объект;помещение;x;y`, data, read anew) names the room that holds the
point; a new file of the object keeps the names while its rooms stay where they were.
Frame: millimetres, x east, y north, the file's own zero; heights from the object's floor.
"""

from __future__ import annotations

import copy
import csv
import io
import json
from pathlib import Path
from typing import Any

ROOMS = Path("02_WORK_IN_PROGRESS/D01_Architecture_Layout/object_rooms.csv")
OUT = Path("02_WORK_IN_PROGRESS/package_standard")  # every object keeps a folder of its own
RECORD = "object.json"  # the file the object stands by
MEASURES = "takeoff.json"  # what was measured in that file
COLUMNS = ("объект", "помещение", "x", "y")


class ObjectPlanError(RuntimeError):
    """The object has no plan to work over; the text is for the person at the screen."""


def given(repo_root: Path) -> dict[str, list[tuple[str, float, float]]]:
    """Object → the names given to its rooms, each with a point inside the room."""
    path = repo_root / ROOMS
    if not path.is_file():
        return {}
    out: dict[str, list[tuple[str, float, float]]] = {}
    reader = csv.reader(io.StringIO(path.read_text(encoding="utf-8-sig")), delimiter=";")
    for cells in list(reader)[1:]:
        if len(cells) < 4 or not cells[0].strip() or not cells[1].strip():
            continue
        try:
            at = float(cells[2].replace(",", ".")), float(cells[3].replace(",", "."))
        except ValueError:
            continue  # a row a person left half written names nothing
        out.setdefault(cells[0].strip(), []).append((cells[1].strip(), *at))
    return out


def of(data: dict[str, Any], name: str, repo_root: Path | None = None) -> dict[str, Any] | None:
    """The plan of the object from its measures, the rooms under their names; none: no rooms."""
    raw = data.get("plan") or {}
    if not raw.get("rooms"):
        return None
    plan: dict[str, Any] = copy.deepcopy(raw)
    plan["building"] = name
    plan["sources"] = dict(data.get("sources") or {})
    names = given(repo_root).get(name, []) if repo_root is not None else []
    taken: dict[str, int] = {}
    for room in sorted(plan["rooms"], key=lambda r: int(r["number"])):
        x0, y0, x1, y1 = room["rect"]
        said = next((n for n, x, y in names if x0 <= x <= x1 and y0 <= y <= y1), "")
        room["name"] = said or str(room["name"])
        taken[room["name"]] = taken.get(room["name"], 0) + 1
        if taken[room["name"]] > 1:  # a section knows a room by its name: no two alike
            room["name"] = f"{room['name']} {taken[room['name']]}"
    return plan


def slug(name: str) -> str:
    """The object's name as a folder and as the start of its files' names."""
    return name.replace(" ", "_")


def standing(repo_root: Path) -> list[str]:
    """The objects that stand on the plot by files of their own, by name."""
    names = []
    for path in sorted((repo_root / OUT).glob(f"*/{RECORD}")):
        try:
            names.append(str(json.loads(path.read_text(encoding="utf-8"))["name"]))
        except (ValueError, KeyError, OSError):
            continue  # a record that does not read names no object
    return names


def record(repo_root: Path, name: str) -> dict[str, Any]:
    """What is kept of an object that stands by its file: the file, what was made from it."""
    try:
        said = json.loads((repo_root / OUT / slug(name) / RECORD).read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}
    return dict(said) if isinstance(said, dict) else {}


def load(repo_root: Path, name: str) -> dict[str, Any]:
    """The plan of an object that stands by its file; says why when there is none."""
    path = repo_root / OUT / slug(name) / MEASURES
    if not path.is_file():
        raise ObjectPlanError(f"У объекта «{name}» ещё нет своего файла: плана нет.")
    data = json.loads(path.read_text(encoding="utf-8"))
    plan = of(data, name, repo_root)
    if plan is None:
        raise ObjectPlanError(f"{name}: {why_not(data)}")
    return plan


def why_not(data: dict[str, Any]) -> str:
    """Why the file gives no rooms, in a person's words."""
    said = str((data.get("plan") or {}).get("note") or "")
    return said or "В файле нет замкнутых помещений: стены не окружают ни одной комнаты."


def rooms_table(plan: dict[str, Any]) -> list[list[object]]:
    """№, name, clear size west–east × north–south, area, height: the rows of the sheet."""
    out: list[list[object]] = []
    for room in sorted(plan["rooms"], key=lambda r: int(r["number"])):
        x0, y0, x1, y1 = room["rect"]
        high = float(room.get("ceiling") or plan.get("ceiling") or 0) - float(
            room.get("floor") or 0
        )
        out.append(
            [
                room["number"],
                room["name"],
                f"{round(x1 - x0)} × {round(y1 - y0)}",
                f"{float(room['area_m2']):.2f}".replace(".", ","),
                round(high) if high > 0 else "",
            ]
        )
    return out
