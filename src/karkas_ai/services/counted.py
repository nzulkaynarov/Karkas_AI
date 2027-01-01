"""A section counted from its own record of data, with no code written for it.

The record (`templates/sections/parts/<key>.json`) says everything that makes a section:
its letters and layers, the devices of its catalog with their signs and what each takes,
its lines with the cable or duct of each and the box a line starts at, what to check. The
table of points and the drawing are the standard's (`services/section_files.py`), the files
are taken and returned like any section's (`services/section_return.py`).

A line's length is counted the way the house's electrics count a cable of its own to every
point (`electrical._reach`): from the box up to the level the lines run at, along the two
axes of the house to the point, down to it, with the reserve. It is a quantity to buy,
never a route.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from ezdxf.document import Drawing

from karkas_ai.services import object_plan, section_files
from karkas_ai.services.section_files import FLAT, OUTSIDE, Row, Standard

PARTS = Path("templates/sections/parts")
CEILING_MM = 2700  # a plan that names no ceiling
#: What a record may hold; anything else is a slip of the hand and is refused.
KEYS = {
    "key", "name", "code", "order", "table", "prices", "about", "plural", "led_by", "layers",
    "signs", "devices", "lines", "default", "line_title", "height_note", "how", "reserve",
    "route", "packs", "notes", "sheets", "purchase", "package", "$comment",
}  # fmt: skip


class CountedError(ValueError):
    """The record or the table cannot be counted; the message says what is wrong."""


@dataclass(frozen=True)
class Run:
    """One point's own length of its line's cable, pipe or duct."""

    number: int
    room: str
    name: str
    line: str
    cable: str
    metres: int
    note: str = ""


@dataclass(frozen=True)
class Counted:
    plan: dict[str, Any]
    rows: tuple[Row, ...]
    spec: dict[str, Any]

    def item(self, row: Row) -> dict[str, Any]:
        return dict(self.spec["devices"][row.key])


def read(path: Path) -> dict[str, Any]:
    """A section's record, checked: what is missing or misspelt is said by name."""
    try:
        record = dict(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError) as exc:
        raise CountedError(f"Запись раздела «{path.name}» не читается: {exc}.") from exc
    wrong = [f"нет «{k}»" for k in ("key", "name", "code", "table", "devices") if not record.get(k)]
    wrong += [f"лишнее «{k}»" for k in record if k not in KEYS]
    signs = record.get("signs") or {}
    for key, device in (record.get("devices") or {}).items():
        if not device.get("name"):
            wrong.append(f"у прибора «{key}» нет названия")
        if device.get("sign") not in signs:
            wrong.append(f"у прибора «{key}» знак «{device.get('sign')}», такого нет в signs")
    names = [d.get("name") for d in (record.get("devices") or {}).values()]
    wrong += [f"название «{n}» у двух приборов" for n in {n for n in names if names.count(n) > 1}]
    layers = {str(name) for name, _ in record.get("layers") or []}
    wrong += [
        f"знак «{k}» на слое «{s.get('layer')}», такого нет в layers"
        for k, s in signs.items()
        if s.get("layer") not in layers
    ]
    for key, line in (record.get("lines") or {}).items():
        if not line.get("name") or not line.get("cable"):
            wrong.append(f"у линии «{key}» нет названия или материала")
        if line.get("from") and line["from"] not in record["devices"]:
            wrong.append(f"линия «{key}» начинается у «{line['from']}», такого прибора нет")
    if wrong:
        raise CountedError(f"Запись раздела «{path.name}»: " + "; ".join(wrong) + ".")
    return record


def spec_of(record: dict[str, Any], said: dict[str, Any] | None = None) -> dict[str, Any]:
    """The record with what an object of the plot has of its own laid over it."""
    own = said or {}
    return {
        **record,
        **{k: v for k, v in own.items() if k in ("reserve", "route", "notes", "purchase", "words")},
        "lines": {**(record.get("lines") or {}), **(own.get("lines") or {})},
    }


def catalog(record: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The devices as every section's catalog gives them: the sign is the device's kind."""
    return {key: {**device, "kind": device["sign"]} for key, device in record["devices"].items()}


def _draw(record: dict[str, Any]) -> Any:
    def draw(doc: Drawing, code: str) -> None:
        """The record's signs, drawn from the wall towards +y; everything on layer 0."""
        for name, sign in record["signs"].items():
            block = doc.blocks.new(f"{code}_{name}")
            for what, *v in sign.get("shape") or [["circle", 0, 0, 80]]:
                if what == "line":
                    block.add_line((v[0], v[1]), (v[2], v[3]))
                elif what == "circle":
                    block.add_circle((v[0], v[1]), v[2])
                elif what == "arc":
                    block.add_arc((v[0], v[1]), v[2], v[3], v[4])
                elif what == "rect":
                    corners = [(v[0], v[1]), (v[2], v[1]), (v[2], v[3]), (v[0], v[3])]
                    block.add_lwpolyline(corners, close=True)
                elif what == "poly":
                    block.add_lwpolyline([(x, y) for x, y in v[0]], close=True)
                else:
                    raise CountedError(f"Знак «{name}»: нет фигуры «{what}».")

    return draw


def standard(record: dict[str, Any]) -> Standard:
    """The drawing standard the record describes: letters, layers, signs."""
    signs = {key: (str(s["layer"]), key) for key, s in record["signs"].items()}
    base = Standard(
        code=str(record["code"]),
        signs=signs,
        layers=tuple((str(name), int(colour)) for name, colour in record["layers"]),
        draw=_draw(record),
        default=str(record.get("default") or next(iter(signs))),
        line_title=str(record.get("line_title") or "Линия"),
    )
    if record.get("height_note"):
        base = replace(base, height_note=str(record["height_note"]))
    return replace(base, how=tuple(str(x) for x in record.get("how") or ()))


def of_table(
    plan: dict[str, Any],
    rows: list[Row],
    record: dict[str, Any],
    said: dict[str, Any] | None = None,
) -> Counted:
    """The points of the table over the plan, under the table's own numbers."""
    spec = spec_of(record, said)
    known = {str(room["name"]) for room in plan["rooms"]} | {OUTSIDE}
    wrong = [f"№ {r.number}: нет помещения «{r.room}»" for r in rows if r.room not in known]
    wrong += [f"№ {r.number}: нет прибора «{r.key}»" for r in rows if r.key not in spec["devices"]]
    wrong += [
        f"№ {r.number}: нет линии «{r.line}»"
        for r in rows
        if r.line and r.line not in spec["lines"]
    ]
    if wrong:
        raise CountedError("; ".join(wrong) + ".")
    return Counted(plan, tuple(sorted(rows, key=lambda r: r.number)), spec)


def _drop(c: Counted, row: Row, route: str) -> float:
    """Millimetres from the level the lines run at to the point: its height is counted from
    the floor of its own room, and one floor may lie lower."""
    if row.place in FLAT:
        return 0.0
    if route == "floor":
        return float(row.height)
    floors = {str(room["name"]): float(room.get("floor") or 0) for room in c.plan["rooms"]}
    return float(c.plan.get("ceiling") or CEILING_MM) - floors.get(row.room, 0.0) - row.height


def _reach(c: Counted, line: dict[str, Any], box: Row, row: Row) -> float:
    """Millimetres from the box to the point by the line's way: under the ceiling (the usual
    one), in the floor, or `straight` — through the wall, each at its own height."""
    route = str(line.get("route") or c.spec.get("route") or "ceiling")
    flat = object_plan.apart(c.plan, (box.x, box.y), (row.x, row.y))
    if route == "straight":
        return flat + abs(box.height - row.height)
    return _drop(c, box, route) + flat + _drop(c, row, route)


def _box(c: Counted, line: dict[str, Any], row: Row) -> Row | None:
    """The box the line starts at: the nearest point of the device the line names."""
    boxes = [r for r in c.rows if r.key == line.get("from")]
    return min(
        boxes, key=lambda b: object_plan.apart(c.plan, (b.x, b.y), (row.x, row.y)), default=None
    )


def starts(c: Counted) -> set[int]:
    """The points lines start at: they take no length of their own."""
    named = {line.get("from") for line in c.spec["lines"].values()}
    return {r.number for r in c.rows if r.key in named}


def runs(c: Counted) -> list[Run]:
    """Each point's own length of its line; a line whose box is not in the table has none."""
    out = []
    reserve = 1 + float(c.spec.get("reserve", 0.15))
    for row in c.rows:
        line = c.spec["lines"].get(row.line)
        if line is None or row.number in starts(c):
            continue
        box = _box(c, line, row)
        if box is None:
            continue
        device = c.item(row)
        metres = math.ceil(_reach(c, line, box, row) / 1000 * reserve) * int(
            device.get("cables") or 1
        )
        out.append(
            Run(row.number, row.room, str(device["name"]), row.line, str(line["cable"]), metres,
                row.note)
        )  # fmt: skip
    return out


def lines(c: Counted) -> list[dict[str, Any]]:
    """The lines the table uses, in the record's order: name, material, points, metres."""
    made = runs(c)
    out = []
    for key, line in c.spec["lines"].items():
        own = [r for r in c.rows if r.line == key and r.number not in starts(c)]
        if not own:
            continue
        out.append(
            {
                "key": key,
                "name": str(line["name"]),
                "cable": str(line["cable"]),
                "points": [r.number for r in own],
                "metres": sum(run.metres for run in made if run.line == key),
            }
        )
    return out


def materials(c: Counted) -> list[tuple[str, str, float]]:
    """What to buy by the table: the lines' material, then what every device takes."""
    need: dict[tuple[str, str], float] = {}
    for line in lines(c):
        pack = (c.spec.get("packs") or {}).get(line["cable"])
        if pack:  # sold by whole coils or lengths
            key = (str(pack["name"]), str(pack.get("unit", "шт")))
            need[key] = need.get(key, 0.0) + line["metres"] / float(pack["metres"])
        else:
            key = (line["cable"], "м")
            need[key] = need.get(key, 0.0) + line["metres"]
    packed = {str(p["name"]) for p in (c.spec.get("packs") or {}).values()}
    for row in c.rows:
        for taken in c.item(row).get("takes") or []:
            n = float(taken.get("each") or 0) + float(taken.get("per_m") or 0) * row.length / 1000
            key = (str(taken["name"]), str(taken.get("unit", "шт")))
            need[key] = need.get(key, 0.0) + n
    return [
        (name, unit, float(math.ceil(n)) if name in packed or unit == "шт" else round(n, 1))
        for (name, unit), n in need.items()
        if n > 0
    ]


def remarks(c: Counted) -> list[str]:
    """What a person should check: what the table lacks, what is longer than allowed."""
    out = []
    for key, line in c.spec["lines"].items():
        own = [r for r in c.rows if r.line == key]
        if own and line.get("from") and not any(r.key == line["from"] for r in c.rows):
            box = c.spec["devices"][line["from"]]["name"]
            out.append(f"Линия «{line['name']}»: в таблице нет прибора «{box}», длины не посчитаны")
    longest = {key: line.get("max_m") for key, line in c.spec["lines"].items()}
    for run in runs(c):
        if longest.get(run.line) and run.metres > float(longest[run.line]):
            out.append(
                f"№ {run.number} {run.name}, {run.room}: {run.metres} м, "
                f"больше {longest[run.line]:g} м для «{run.cable}»"
            )
    for row in c.rows:
        if c.item(row).get("needs_line") and not row.line:
            out.append(f"№ {row.number} {c.item(row)['name']}, {row.room}: не названа линия")
    return out + [str(note) for note in c.spec.get("notes") or []]


def records(repo_root: Path) -> list[dict[str, Any]]:
    """The records of the sections kept as data, in their order; a record that does not read
    stops the list with its reason."""
    found = [read(path) for path in sorted((repo_root / PARTS).glob("*.json"))]
    return sorted(found, key=lambda r: (int(r.get("order") or 100), str(r["key"])))


def parse(repo_root: Path, record: dict[str, Any]) -> list[Row]:
    table = repo_root / str(record["table"])
    return section_files.parse_csv(table.read_text(encoding="utf-8")) if table.is_file() else []


__all__ = [
    "KEYS", "PARTS", "Counted", "CountedError", "Run", "catalog", "lines", "materials",
    "of_table", "parse", "read", "records", "remarks", "runs", "spec_of", "standard", "starts",
]  # fmt: skip
