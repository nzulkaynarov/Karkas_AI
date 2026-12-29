"""The finishes of the rooms: their table, and what the floors and the walls take.

The table is `помещение;пол;стены;потолок`, a room a line; the areas come from the plan of
the house, what a square metre takes and its assumed price from
`templates/sections/finishes.json` (data, read anew). The ceilings' materials are counted
from the ceilings' own table (`services/ceilings.py`) and never here.
"""

from __future__ import annotations

import csv
import io
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from karkas_ai.services import base_plan

TABLE = Path("02_WORK_IN_PROGRESS/D05_Visuals_Landscape/room_finishes.csv")
RULES = Path(__file__).resolve().parents[3] / "templates" / "sections" / "finishes.json"
#: An opening whose sill is no higher than this above the room's floor has no skirting, mm.
_AT_FLOOR = 150


@dataclass(frozen=True)
class Taken:
    name: str
    unit: str
    qty: float
    price: float | None  # USD a unit, an assumption; None: nobody priced it
    note: str = ""


def read(repo_root: Path) -> dict[str, dict[str, str]]:
    """Room → {«Пол», «Стены», «Потолок»: finish} from the table; no table, no finishes."""
    path = repo_root / TABLE
    if not path.is_file():
        return {}
    out: dict[str, dict[str, str]] = {}
    rows = csv.reader(io.StringIO(path.read_text(encoding="utf-8-sig")), delimiter=";")
    for cells in list(rows)[1:]:
        cells = [c.strip() for c in cells] + ["", "", "", ""]
        if cells[0]:
            out[cells[0]] = {"Пол": cells[1], "Стены": cells[2], "Потолок": cells[3]}
    return out


def rules() -> dict[str, Any]:
    return dict(json.loads(RULES.read_text(encoding="utf-8")))


def _perimeter_m(room: dict[str, Any]) -> float:
    o = room["outline"]
    turns = zip(o, [*o[1:], o[0]], strict=True)
    return float(sum(abs(a[0] - b[0]) + abs(a[1] - b[1]) for a, b in turns)) / 1000


def walls_m2(plan: dict[str, Any], room: dict[str, Any]) -> float:
    """The walls from the room's floor to the slab, less the windows and doors, m²."""
    height = base_plan.room_height(plan, room) / 1000
    return max(_perimeter_m(room) * height - base_plan.room_openings_m2(plan, room), 0.0)


def _foot_m(plan: dict[str, Any], room: dict[str, Any]) -> float:
    """The foot of the walls without the doors and passages, m."""
    low = float(room.get("floor") or 0) + _AT_FLOOR
    doors = sum(
        float(o["width"]) for o in base_plan.room_openings(plan, room) if float(o["sill"]) <= low
    )
    return max(_perimeter_m(room) - doors / 1000, 0.0)


def materials(plan: dict[str, Any], chosen: dict[str, dict[str, str]]) -> list[Taken]:
    """What the floors and the walls of the table take; a finish nobody described stays named."""
    r = rules()
    sums: dict[str, float] = {}

    def add(name: str, qty: float) -> None:
        sums[name] = sums.get(name, 0.0) + qty

    for room in base_plan.rooms(plan):
        of_room = chosen.get(str(room["name"]), {})
        floor, wall = of_room.get("Пол", ""), of_room.get("Стены", "")
        for finish, area in ((floor, float(room["area_m2"])), (wall, walls_m2(plan, room))):
            if finish:
                for name, per in r["takes"].get(finish, {finish: 1}).items():
                    add(name, area * per)
        if wall in r["tiled"]:
            foot = _foot_m(plan, room) * r["waterproofing_per_m"]
            add(r["waterproofing"], float(room["area_m2"]) * r["waterproofing_floor"] + foot)
        elif floor:
            add(r["skirting"], _foot_m(plan, room) * r["skirting_reserve"])
    known: dict[str, dict[str, Any]] = r["materials"]
    out = []
    for name in [*(n for n in known if n in sums), *(n for n in sums if n not in known)]:
        m = known.get(name, {"unit": "м²"})
        qty = round(sums[name], 1) if m["unit"] == "м²" else float(math.ceil(sums[name] - 1e-9))
        price = m.get("price")
        out.append(
            Taken(name, m["unit"], qty, None if price is None else float(price), m.get("note", ""))
        )
    return out
