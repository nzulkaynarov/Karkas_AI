"""Where the parts of the package run into each other and into the house.

Every part is checked by itself when it is counted. Here they are laid over one another:
a point in an opening, a socket where a pipe comes out of the wall or behind a radiator, a
socket without splash protection beside water, a point above the ceiling, a ceiling lower
than the top of a window. The distances are data (`templates/sections/checks.json`).

The sections that lie over an object of the plot are laid over one another the same way,
over the object's plan and by its own tables (`find(..., over=<object>)`).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from karkas_ai.services import (
    base_plan,
    ceilings,
    object_library,
    object_plan,
    plumbing,
    section_files,
)
from karkas_ai.services.base_plan import BasePlanError
from karkas_ai.services.ceilings import Ceiling
from karkas_ai.services.section_files import FLAT, OUTSIDE, Row
from karkas_ai.services.sections import CEILINGS, ELECTRICS, WATER, for_object, kept, objects

RULES = Path(__file__).resolve().parents[3] / "templates" / "sections" / "checks.json"


@dataclass(frozen=True)
class Clash:
    parts: tuple[str, ...]  # the names of the parts that meet
    text: str


def rules() -> dict[str, Any]:
    return dict(json.loads(RULES.read_text(encoding="utf-8")))


def _what(row: Row, catalog: dict[str, dict[str, Any]]) -> str:
    return f"№ {row.number} {catalog.get(row.key, {}).get('name', row.key)}"


def _in_openings(
    plan: dict[str, Any],
    rows: list[Row],
    catalog: dict[str, dict[str, Any]],
    part: str,
    base: str = "Дом",
) -> list[Clash]:
    out = []
    for row in rows:
        if row.place in FLAT:
            continue
        opening = section_files.opening_at(plan, row)
        if opening:
            text = f"{part}, {_what(row, catalog)}, {row.room}: попадает в проём {opening}"
            out.append(Clash((part, base), text))
    return out


def _wires_and_water(
    plan: dict[str, Any],
    wires: list[Row],
    water: list[Row],
    both: tuple[str, str] = (ELECTRICS.name, WATER.name),
) -> list[Clash]:
    r = rules()
    devices, fixtures = object_library.library(), plumbing.catalog()
    count = plumbing.of_table(plan, water)
    out = []
    on_walls = [w for w in wires if w.place not in FLAT and w.room != OUTSIDE]
    names = {f.number: str(fixtures[f.key]["name"]) for f in water}
    near = r["same_place_mm"]
    for end in plumbing.outlets(count):
        for w in on_walls:
            same = w.room == end.room and w.place == end.side
            if same and abs(w.along - end.along) < near and abs(w.height - end.height) < near:
                gap = abs(w.along - end.along)
                text = (
                    f"{_what(w, devices)} и вывод {end.label} ({names[end.number]}), {w.room}: "
                    f"на одном месте стены, {gap} мм друг от друга"
                )
                out.append(Clash(both, text))
    for fixture in water:
        if fixture.place in FLAT or fixture.room == OUTSIDE:
            continue
        half = plumbing.length_of(count, fixture) / 2
        name = fixtures[fixture.key]["name"]
        for w in on_walls:
            if w.room != fixture.room or w.place != fixture.place:
                continue
            kind = devices.get(w.key, {}).get("kind", "")
            off = abs(w.along - fixture.along)
            top = r["behind_top_mm"].get(fixture.key, 0)
            low = r["behind_bottom_mm"].get(fixture.key, 0)
            if (
                fixture.key in r["behind"]
                and kind in r["behind_kinds"]
                and off < half
                and low <= w.height < top
            ):
                covered = f"закрыт прибором «{name}» (№ {fixture.number})"
                out.append(Clash(both, f"{_what(w, devices)}, {w.room}: {covered}"))
            elif fixture.key in r["splash_from"] and kind in r["splash_kinds"]:
                gap = round(off - half)
                if gap < r["splash_mm"]:
                    out.append(
                        Clash(
                            both,
                            f"{_what(w, devices)}, {w.room}: {max(gap, 0)} мм от прибора «{name}» "
                            f"(№ {fixture.number}); ближе {r['splash_mm']} мм ставят "
                            "с защитой от брызг",
                        )
                    )
    return out + _at_the_shower(wires, water, both)


def _at_the_shower(wires: list[Row], water: list[Row], both: tuple[str, str]) -> list[Clash]:
    """A socket or a switch over a shower or too near it: no splash protection is enough there."""
    r = rules()
    devices, half = object_library.library(), r["shower_box_mm"] / 2
    out = []
    for trap in (f for f in water if f.key == "shower_trap" and f.room != OUTSIDE):
        for w in wires:
            kind = devices.get(w.key, {}).get("kind", "")
            if w.room != trap.room or w.place in FLAT or kind not in r["shower_kinds"]:
                continue
            aside = (max(abs(w.x - trap.x) - half, 0), max(abs(w.y - trap.y) - half, 0))
            gap = round((aside[0] ** 2 + aside[1] ** 2) ** 0.5)
            if gap < r["splash_mm"] and w.height < r["shower_top_mm"]:
                text = (
                    f"{_what(w, devices)}, {w.room}: {gap} мм от душа (№ {trap.number}); "
                    f"розетки и выключатели ставят не ближе {r['splash_mm']} мм"
                )
                out.append(Clash(both, text))
    return out


#: One more part of points laid over the same plan: its name, its rows, its catalog.
More = tuple[str, list[Row], dict[str, dict[str, Any]]]


def _under_ceilings(
    plan: dict[str, Any],
    rows: list[Ceiling],
    wires: list[Row],
    water: list[Row],
    more: tuple[More, ...] = (),
) -> list[Clash]:
    devices, fixtures = object_library.library(), plumbing.catalog()
    count = ceilings.of_table(plan, rows, wires)
    out = []
    for row in count.rows:
        if not ceilings.drop(count, row):
            continue
        room = count.room(row.room)
        for name, table, catalog in (
            (ELECTRICS.name, wires, devices),
            (WATER.name, water, fixtures),
            *more,
        ):
            for p in table:
                if p.room == row.room and p.place not in FLAT and p.height >= row.level:
                    out.append(
                        Clash(
                            (CEILINGS.name, name),
                            f"{name}, {_what(p, catalog)}, {row.room}: высота {p.height} — "
                            f"выше лица потолка {row.level}",
                        )
                    )
        for o in base_plan.room_openings(plan, room):
            top = round(float(o["sill"]) + float(o["height"]) - float(room.get("floor") or 0))
            if top > row.level:
                text = f"{row.room}: верх проёма {o['name']} на {top}, лицо потолка на {row.level}"
                out.append(Clash((CEILINGS.name, "Дом"), text))
    return out


def of(
    plan: dict[str, Any],
    wires: list[Row],
    water: list[Row],
    rows: list[Ceiling],
    names: tuple[str, str] = (ELECTRICS.name, WATER.name),
    base: str = "Дом",
    more: tuple[More, ...] = (),
) -> list[Clash]:
    """Every place where the parts meet, as they are in these tables.

    `names` are the two sections as their parts are called, `base` is what they lie over;
    `more` are the sections kept as data: a point of theirs in an opening or above the face
    of a ceiling is a clash like any other.
    """
    return [
        *_in_openings(plan, wires, object_library.library(), names[0], base),
        *_in_openings(plan, water, plumbing.catalog(), names[1], base),
        *(
            c
            for name, table, catalog in more
            for c in _in_openings(plan, table, catalog, name, base)
        ),
        *_wires_and_water(plan, wires, water, names),
        *_under_ceilings(plan, rows, wires, water, more),
    ]


def _more(repo_root: Path, given: dict[str, str], over: str = "") -> tuple[More, ...]:
    """The tables of the sections kept as data, over the house or over an object."""
    out = []
    for section in kept():
        part = for_object(section, over) if over else section
        text = _text(repo_root, part.table, given)
        if text:
            out.append((part.name, section_files.parse_csv(text), part.catalog()))
    return tuple(out)


def _text(repo_root: Path, path: Path, given: dict[str, str]) -> str:
    table = repo_root / path
    return given.get(path.as_posix(), table.read_text(encoding="utf-8") if table.is_file() else "")


def find(repo_root: Path, given: dict[str, str] | None = None, over: str = "") -> list[Clash]:
    """The clashes of the object's tables; `given` puts a table's new text in place of the kept.

    `over` names an object of the plot: its sections are laid over its own plan.
    """
    if over:
        wires, water = for_object(ELECTRICS, over), for_object(WATER, over)
        said = {s.key: _text(repo_root, s.table, given or {}) for s in (wires, water)}
        return of(
            object_plan.load(repo_root, over),
            section_files.parse_csv(said[wires.key]) if said[wires.key] else [],
            section_files.parse_csv(said[water.key]) if said[water.key] else [],
            [],
            (wires.name, water.name),
            over,
            _more(repo_root, given or {}, over),
        )
    texts = {
        part.key: _text(repo_root, part.table, given or {}) for part in (ELECTRICS, WATER, CEILINGS)
    }
    return of(
        base_plan.load(repo_root),
        section_files.parse_csv(texts["electrics"]) if texts["electrics"] else [],
        section_files.parse_csv(texts["water"]) if texts["water"] else [],
        ceilings.parse_csv(texts["ceilings"]) if texts["ceilings"] else [],
        more=_more(repo_root, given or {}),
    )


def everywhere(repo_root: Path) -> list[Clash]:
    """The clashes of the house, then of every object of the plot that has sections."""
    out = find(repo_root)
    for name in object_plan.standing(repo_root):
        if objects(repo_root, name):
            out += find(repo_root, over=name)
    return out


def added(repo_root: Path, table: Path, text: str, over: str = "") -> list[str]:
    """The clashes a new text of one table would bring, in words; the standing ones are left out."""
    try:
        before = {c.text for c in find(repo_root, over=over)}
        after = find(repo_root, {table.as_posix(): text}, over)
    except (ValueError, KeyError, StopIteration, object_plan.ObjectPlanError, BasePlanError):
        return []  # a table that does not count is named by its own check
    return [c.text for c in after if c.text not in before]


_MEASURE = re.compile(r"\b\d+(?= мм)|(?<=высота )\d+|(?<=на )\d+")


def _which(text: str) -> str:
    """A clash without its distances: the same two things meeting 50 mm nearer are one clash."""
    return _MEASURE.sub("…", text)


def cleared(repo_root: Path, table: Path, text: str, over: str = "") -> list[str]:
    """The standing clashes a new text of one table would take away, in words.

    A clash that only changes its distance still stands and is not named here.
    """
    try:
        before = find(repo_root, over=over)
        after = {_which(c.text) for c in find(repo_root, {table.as_posix(): text}, over)}
    except (ValueError, KeyError, StopIteration, object_plan.ObjectPlanError, BasePlanError):
        return []
    return [c.text for c in before if _which(c.text) not in after]
