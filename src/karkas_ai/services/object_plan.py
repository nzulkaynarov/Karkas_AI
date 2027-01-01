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


GAP = 3000  # between two storeys laid side by side on the plan, mm


def given(repo_root: Path) -> dict[str, list[tuple[str, float, float, int]]]:
    """Object → the names given to its rooms, each with a point inside the room and a storey.

    The point is in the file's own frame; the fifth column (`этаж`) is the storey counted
    from the ground, 1 when it is left out.
    """
    path = repo_root / ROOMS
    if not path.is_file():
        return {}
    out: dict[str, list[tuple[str, float, float, int]]] = {}
    reader = csv.reader(io.StringIO(path.read_text(encoding="utf-8-sig")), delimiter=";")
    for cells in list(reader)[1:]:
        if len(cells) < 4 or not cells[0].strip() or not cells[1].strip():
            continue
        try:
            at = float(cells[2].replace(",", ".")), float(cells[3].replace(",", "."))
            storey = int(cells[4]) if len(cells) > 4 and cells[4].strip() else 1
        except ValueError:
            continue  # a row a person left half written names nothing
        out.setdefault(cells[0].strip(), []).append((cells[1].strip(), *at, storey))
    return out


def _moved(plan: dict[str, Any], dx: int) -> dict[str, Any]:
    """The plan of a storey moved east by `dx`: every place it keeps, in one pass."""
    out: dict[str, Any] = copy.deepcopy(plan)

    def box(r: list[float]) -> list[float]:
        return [r[0] + dx, r[1], r[2] + dx, r[3]]

    def ring(points: list[list[float]]) -> list[list[float]]:
        return [[x + dx, y] for x, y in points]

    for room in out["rooms"]:
        room["rect"] = box(room["rect"])
        room["outline"] = ring(room["outline"])
        room["label"] = [room["label"][0] + dx, room["label"][1]]
    for wall in out["walls"]:
        wall["rect"] = box(wall["rect"])
        for opening in wall["openings"]:
            opening["rect"] = box(opening["rect"])
    for piece in out["wall_section"]:
        piece["outer"] = ring(piece["outer"])
        piece["holes"] = [ring(hole) for hole in piece["holes"]]
    out["outline"] = box(out["outline"])
    return out


def _storeyed(raw: dict[str, Any], upper: list[dict[str, Any]]) -> dict[str, Any]:
    """Every storey of a file on one plan, side by side like plans on one sheet.

    A section ties a point to a room, a wall and a corner, and every drawing is flat: the
    storeys are laid east of one another with `GAP` between them, the rooms numbered on, so
    whatever reads a plan reads this one. `storeys` keeps for each its floor (the file's
    own level and the rise above the first), how far east it was moved and its outline;
    `storey_of` and `apart` give the true distance between two places of the plan.
    """
    plan: dict[str, Any] = copy.deepcopy(raw)
    base = int(plan["floor_level"])
    parts = [plan]
    for storey in upper:
        before = parts[-1]["outline"]
        parts.append(_moved(storey, int(before[2] + GAP - storey["outline"][0])))
    plan["storeys"] = []
    rooms: list[dict[str, Any]] = []
    walls: list[dict[str, Any]] = []
    section: list[dict[str, Any]] = []
    names: dict[str, int] = {}
    for n, part in enumerate(parts, start=1):
        shift = int(part["outline"][0] - (raw if n == 1 else upper[n - 2])["outline"][0])
        plan["storeys"].append(
            {
                "number": n,
                "name": f"{n} этаж",
                "floor_level": int(part["floor_level"]),
                "rise": int(part["floor_level"]) - base,
                "shift": shift,
                "outline": [int(v) for v in part["outline"]],
            }
        )
        for room in sorted(part["rooms"], key=lambda r: int(r["number"])):
            room["number"] = len(rooms) + 1
            room["name"] = f"Помещение {room['number']}"
            room["storey"] = n
            rooms.append(room)
        for wall in part["walls"]:
            wall["name"] = f"Стена {len(walls) + 1}"
            wall["storey"] = n
            for opening in wall["openings"]:  # one name, one opening, on every storey
                bare = str(opening["name"]).split(" · ")[0]
                names[bare] = names.get(bare, 0) + 1
                opening["name"] = bare if names[bare] == 1 else f"{bare} · {names[bare]}"
            walls.append(wall)
        section += part["wall_section"]
    plan["rooms"], plan["walls"], plan["wall_section"] = rooms, walls, section
    plan["outline"] = [
        min(p["outline"][0] for p in parts),
        min(p["outline"][1] for p in parts),
        max(p["outline"][2] for p in parts),
        max(p["outline"][3] for p in parts),
    ]
    return plan


def storey_of(plan: dict[str, Any], x: float, y: float) -> dict[str, Any] | None:
    """The storey whose part of the plan holds the place; none for a plan of one storey."""
    found = plan.get("storeys") or []
    for storey in found:
        x0, y0, x1, y1 = storey["outline"]
        if x0 - GAP / 2 <= x <= x1 + GAP / 2 and y0 - GAP / 2 <= y <= y1 + GAP / 2:
            return dict(storey)
    return dict(found[0]) if found else None


def apart(plan: dict[str, Any], a: tuple[float, float], b: tuple[float, float]) -> float:
    """How far a cable or a pipe goes between two places of the plan, along the two axes.

    On one storey it is the two legs; between storeys each place is taken back to where it
    truly stands and the rise between the two floors is added.
    """
    one, two = storey_of(plan, *a), storey_of(plan, *b)
    if one is None or two is None:
        return abs(a[0] - b[0]) + abs(a[1] - b[1])
    ax, bx = a[0] - one["shift"], b[0] - two["shift"]
    return float(abs(ax - bx) + abs(a[1] - b[1]) + abs(one["rise"] - two["rise"]))


def captions(plan: dict[str, Any]) -> list[tuple[str, float, float]]:
    """What a drawing writes above each storey: its name and floor, over the middle of it."""
    out = []
    for storey in plan.get("storeys") or []:
        x0, _, x1, y1 = storey["outline"]
        rise = int(storey["rise"])
        text = str(storey["name"]) + (f", пол +{rise} мм от пола 1 этажа" if rise else "")
        out.append((text, (x0 + x1) / 2, float(y1)))
    return out


def of(
    data: dict[str, Any], name: str, repo_root: Path | None = None, storeys: bool = False
) -> dict[str, Any] | None:
    """The plan of the object from its measures, the rooms under their names; none: no rooms.

    With `storeys` every storey the file holds is on the plan (`_storeyed`): asked for by a
    house that is an object of its own. A building inside the plot of another object keeps
    the plan of its ground storey, in the frame of the plot.
    """
    raw = data.get("plan") or {}
    if not raw.get("rooms"):
        return None
    upper = [s for s in (data.get("storeys") or []) if s.get("rooms")] if storeys else []
    plan: dict[str, Any] = _storeyed(raw, upper) if upper else copy.deepcopy(raw)
    plan["building"] = name
    plan["sources"] = dict(data.get("sources") or {})
    names = given(repo_root).get(name, []) if repo_root is not None else []
    shifts = {int(s["number"]): int(s["shift"]) for s in plan.get("storeys") or []}
    taken: dict[str, int] = {}
    for room in sorted(plan["rooms"], key=lambda r: int(r["number"])):
        x0, y0, x1, y1 = room["rect"]
        floor = int(room.get("storey", 1))
        dx = shifts.get(floor, 0)
        said = next(
            (
                n
                for n, x, y, storey in names
                if storey == floor and x0 <= x + dx <= x1 and y0 <= y <= y1
            ),
            "",
        )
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
