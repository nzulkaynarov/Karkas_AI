"""Water, sewer and heating counted from the section's table and the plan of the house.

A row of the table is a fixture at its wall. The reference table
(`templates/sections/water.json`, data) says where the fixture's outlets stand against its
axis. From the two come what a plumber sets and buys: every outlet with its distance from
the room's corner and its height, the pipes to them, the sewer with its falls, the loops of
the heated floor, the list of materials. Changing a row and asking again is the whole way to
change any of it.

Lengths are the way along the walls (east–west plus north–south) with the rise to the
outlet and the reserve of the reference table: a sum to buy by, not a route.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

from karkas_ai.services import object_plan
from karkas_ai.services.section_files import FLAT, OUTSIDE, Row

REFERENCE = Path(__file__).resolve().parents[3] / "templates" / "sections" / "water.json"
#: Stepping to your left as you face the wall moves you this way along its measure.
_LEFT = {"север": -1, "восток": -1, "юг": 1, "запад": 1}
_LETTERS = "абвгде"
WATER = ("hot", "cold")
HEAT = ("supply", "return")


class PlumbingError(ValueError):
    """The table cannot be counted; the text is for the person at the screen."""


@cache
def _reference(stamp: float) -> dict[str, Any]:
    return dict(json.loads(REFERENCE.read_text(encoding="utf-8")))


def reference() -> dict[str, Any]:
    """The reference table as it is on the disk now: an edit needs no restart."""
    return _reference(REFERENCE.stat().st_mtime)


def catalog() -> dict[str, dict[str, Any]]:
    return dict(reference()["devices"])


@dataclass(frozen=True)
class Outlet:
    """One pipe end the plumber leaves in the wall or the floor for a fixture."""

    number: int  # of its fixture
    letter: str  # within the fixture, empty when it has one outlet
    what: str  # hot, cold, drain, supply, return
    room: str
    side: str
    along: int  # mm from the corner the wall is measured from
    across: int  # on the floor: mm from the north wall
    height: int  # mm from the clean floor of its room
    d: int
    x: float
    y: float
    note: str = ""

    @property
    def label(self) -> str:
        return f"{self.number}{self.letter}"


@dataclass(frozen=True)
class Plumbing:
    plan: dict[str, Any]
    rows: tuple[Row, ...]
    #: An object of the plot: what it has of its own (`heating`: false — nothing of the
    #: heat is counted or asked for; `words` for the sheets).
    said: dict[str, Any] = field(default_factory=dict)

    @property
    def whose(self) -> str:
        """«дома», or what an object of the plot is called in its sheets."""
        return str((self.said.get("words") or {}).get("of_building", "дома"))

    @property
    def heated(self) -> bool:
        return bool(self.said.get("heating", True))

    def of(self, key: str) -> list[Row]:
        return [r for r in self.rows if r.key == key]

    def item(self, row: Row) -> dict[str, Any]:
        return catalog()[row.key]

    def name(self, row: Row) -> str:
        return str(self.item(row)["name"])


def of_table(plan: dict[str, Any], rows: list[Row], said: dict[str, Any] | None = None) -> Plumbing:
    """The fixtures of the table over the plan of the house, or of an object of the plot."""
    items = catalog()
    known = {str(room["name"]) for room in plan["rooms"]} | {OUTSIDE}
    wrong = [f"№ {r.number}: нет помещения «{r.room}»" for r in rows if r.room not in known]
    wrong += [f"№ {r.number}: нет прибора «{r.key}» в каталоге" for r in rows if r.key not in items]
    if wrong:
        raise PlumbingError("; ".join(wrong) + ".")
    return Plumbing(plan, tuple(sorted(rows, key=lambda r: r.number)), said or {})


def length_of(p: Plumbing, row: Row) -> int:
    return row.length or int(p.item(row).get("width", 0))


def outlets(p: Plumbing) -> list[Outlet]:
    out = []
    for row in p.rows:
        ends = p.item(row).get("outlets", [])
        for i, end in enumerate(ends):
            left = float(end.get("left", 0))
            if "from_end" in end:  # counted from the right end of a long device
                left = -(length_of(p, row) / 2 - float(end["from_end"]))
            along, x, y = row.along, float(row.x), float(row.y)
            if row.place not in FLAT:
                step = _LEFT[row.place] * (-1 if row.room == OUTSIDE else 1) * left
                along = round(row.along + step)
                if row.place in ("север", "юг"):
                    x += step
                else:
                    y -= step
            height = int(end["height"])
            if row.height and end["what"] != "drain":
                height = row.height
            out.append(
                Outlet(
                    row.number, _LETTERS[i] if len(ends) > 1 else "", str(end["what"]),
                    row.room, row.place, along, row.across, height, int(end["d"]), x, y,
                    str(end.get("note", "")),
                )
            )  # fmt: skip
    return out


def _way(plan: dict[str, Any], ax: float, ay: float, bx: float, by: float) -> float:
    """Along the two axes of the house; between storeys with the rise (`object_plan.apart`)."""
    return object_plan.apart(plan, (ax, ay), (bx, by))


@dataclass(frozen=True)
class Run:
    """A pipe from where it starts to an outlet or a device."""

    to: str
    source: str
    what: str
    d: int
    length_m: float


def _first(p: Plumbing, *keys: str) -> Row | None:
    for key in keys:
        rows = p.of(key)
        if rows:
            return rows[0]
    return None


def runs(p: Plumbing) -> list[Run]:
    """Every pressure pipe: water from its manifold, radiators from the boiler."""
    reserve = float(reference()["rules"]["reserve"])
    sources = {
        "water": _first(p, "water_manifold", "water_input"),
        "dhw": _first(p, "tank", "water_heater", "water_manifold"),
        "heating": _first(p, "boiler"),
    }
    systems = {r.number: str(p.item(r).get("system", "water")) for r in p.rows}
    out = []
    for o in outlets(p):
        if o.what == "drain":
            continue
        src = sources[systems[o.number]]
        if src is None:
            continue
        mm = _way(p.plan, o.x, o.y, src.x, src.y) + o.height + (src.height or 600)
        out.append(Run(o.label, f"№ {src.number}", o.what, o.d, round(mm / 1000 * reserve, 1)))
    for name, a, b, count in (
        ("ввод воды → коллектор воды", "water_input", "water_manifold", 1),
        ("бойлер ↔ коллектор воды", "tank", "water_manifold", 2),
        ("водонагреватель ↔ коллектор воды", "water_heater", "water_manifold", 2),
        ("котёл ↔ бойлер", "boiler", "tank", 2),
        ("котёл ↔ коллектор тёплого пола", "boiler", "ufh_manifold", 2),
    ):
        ra, rb = _first(p, a), _first(p, b)
        if ra is None or rb is None:
            continue
        mm = _way(p.plan, ra.x, ra.y, rb.x, rb.y) + (ra.height or 600) + (rb.height or 600)
        for _ in range(count):
            out.append(Run(name, f"№ {ra.number}", "main", 20, round(mm / 1000 * reserve, 1)))
    return out


@dataclass(frozen=True)
class Drain:
    """A stretch of the sewer from one drain towards the pipe that leaves the house."""

    start: str  # the outlet it begins at
    end: str  # the outlet it joins, or the number of the pipe that leaves the house
    d: int
    length_m: float
    fall_mm: int  # along this stretch
    total_fall_mm: int  # from this drain to where the pipe leaves the house


def sewer(p: Plumbing) -> list[Drain]:
    """The sewer as a tree: every drain joins the nearest pipe already laid."""
    rules = reference()["rules"]
    slopes = {int(d): float(v) for d, v in rules["slope_mm_per_m"].items()}
    roots = p.of("sewer_outlet")
    drains = [o for o in outlets(p) if o.what == "drain"]
    if not roots or not drains:
        return []
    laid: list[tuple[str, float, float]] = [(f"выпуск № {r.number}", r.x, r.y) for r in roots]
    parent: dict[str, tuple[str, float]] = {}
    left = list(drains)
    while left:

        def nearest(o: Outlet) -> tuple[str, float]:
            return min(((n, _way(p.plan, o.x, o.y, x, y)) for n, x, y in laid), key=lambda t: t[1])

        o = min(left, key=lambda o: nearest(o)[1])
        name, mm = nearest(o)
        parent[o.label] = (name, mm + o.height)
        laid.append((o.label, o.x, o.y))
        left.remove(o)
    wide: set[str] = set()  # stretches that carry a toilet
    for o in drains:
        if o.d < 110:
            continue
        at = o.label
        while at in parent:
            wide.add(at)
            at = parent[at][0]
    reserve = float(rules["reserve"])
    stretch = {}
    for o in drains:
        end, mm = parent[o.label]
        d = 110 if o.label in wide else max(50, o.d)
        length = round(mm / 1000 * reserve, 1)
        stretch[o.label] = (end, d, length, round(mm / 1000 * slopes.get(d, 30.0)))
    out = []
    for o in drains:
        total, at = 0, o.label
        while at in stretch:
            total += stretch[at][3]
            at = stretch[at][0]
        end, d, length, fall = stretch[o.label]
        out.append(Drain(o.label, end, d, length, fall, total))
    return out


@dataclass(frozen=True)
class Loop:
    name: str
    room: str
    area_m2: float
    pitch_mm: int
    length_m: float
    power_w: int
    flow_l_min: float


def _wet(p: Plumbing) -> set[str]:
    return {r.room for r in p.rows if p.item(r).get("wet")}


def _heated(p: Plumbing) -> list[dict[str, Any]]:
    """Rooms the heated floor is laid in: the ones on the floor of the house."""
    rooms = sorted(p.plan["rooms"], key=lambda r: int(r["number"]))
    return [r for r in rooms if float(r.get("floor") or 0) >= 0]


def loops(p: Plumbing) -> list[Loop]:
    """The loops of the heated floor, each no longer than the reference table allows."""
    fh = reference()["rules"]["floor_heating"]
    manifold = _first(p, "ufh_manifold")
    if manifold is None:
        return []
    wet = _wet(p)
    pitch, longest = int(fh["pitch_mm"]), float(fh["loop_max_m"])
    dt = float(fh["supply_c"]) - float(fh["return_c"])
    out: list[Loop] = []
    for room in _heated(p):
        x0, y0, x1, y1 = room["rect"]
        nearest = (min(max(manifold.x, x0), x1), min(max(manifold.y, y0), y1))
        there = _way(p.plan, manifold.x, manifold.y, *nearest) / 1000
        area = float(room["area_m2"])
        pipe = area / (pitch / 1000)
        room_for = longest - 2 * there
        count = max(1, math.ceil(pipe / room_for)) if room_for > 5 else 0
        if not count:
            continue
        w = float(fh["w_per_m2_wet" if str(room["name"]) in wet else "w_per_m2"])
        power = area * w / count
        for _ in range(count):
            out.append(
                Loop(
                    f"ТП-{len(out) + 1}", str(room["name"]), round(area / count, 1), pitch,
                    round(pipe / count + 2 * there, 1), round(power),
                    round(power / (1.163 * dt * 60), 2),
                )
            )  # fmt: skip
    return out


@dataclass(frozen=True)
class Heat:
    room: str
    loss_w: int
    floor_w: int
    radiators_w: int

    @property
    def short_w(self) -> int:
        return max(0, self.loss_w - self.floor_w - self.radiators_w)


def heat(p: Plumbing) -> list[Heat]:
    """What every room loses against what its floor and radiators give."""
    rules = reference()["rules"]
    floor: dict[str, int] = {}
    for loop in loops(p):
        floor[loop.room] = floor.get(loop.room, 0) + loop.power_w
    out = []
    for room in sorted(p.plan["rooms"], key=lambda r: int(r["number"])):
        name = str(room["name"])
        rads = sum(
            length_of(p, r) / 1000 * float(p.item(r).get("w_per_m", 0))
            for r in p.rows
            if r.room == name
        )
        loss = float(room["area_m2"]) * float(rules["heat_loss_w_per_m2"])
        out.append(Heat(name, round(loss), floor.get(name, 0), round(rads)))
    return out


def materials(p: Plumbing) -> list[tuple[str, str, float]]:
    """What to buy: name, unit, how much."""
    names = reference()["materials"]
    out: dict[tuple[str, str], float] = {}

    def add(name: str, unit: str, n: float) -> None:
        if n:
            out[(name, unit)] = out.get((name, unit), 0) + n

    for row in p.rows:
        long = f" {row.length} мм" if row.length else ""
        add(p.name(row) + long, "шт", 1)
    pipes: dict[int, float] = {}
    for run in runs(p):
        pipes[run.d] = pipes.get(run.d, 0) + run.length_m
    for d, m in sorted(pipes.items()):
        add(str(names.get(f"pipe_{d}", f"Труба {d}")), "м", math.ceil(m))
    drains: dict[int, float] = {}
    for stretch in sewer(p):
        drains[stretch.d] = drains.get(stretch.d, 0) + stretch.length_m
    for d, m in sorted(drains.items()):
        add(str(names.get(f"sewer_{d}", f"Труба канализации {d}")), "м", math.ceil(m))
    ends = outlets(p)
    add(str(names["wall_plate"]), "шт", sum(o.what in WATER and o.d <= 16 for o in ends))
    laid = loops(p)
    add(str(names["pipe_floor"]), "м", math.ceil(sum(loop.length_m for loop in laid)))
    add(str(names["manifold_outlet"]), "шт", len(laid))
    return [(name, unit, n) for (name, unit), n in out.items()]


def remarks(p: Plumbing) -> list[str]:
    """What the count itself shows a person should look at."""
    rules = reference()["rules"]
    out = []
    ends = outlets(p)
    if any(o.what in WATER for o in ends) and _first(p, "water_manifold", "water_input") is None:
        out.append("Нет ни коллектора воды, ни ввода: длины труб воды не посчитаны")
    if any(o.what == "drain" for o in ends) and not p.of("sewer_outlet"):
        out.append(f"Нет выпуска канализации из {p.whose}: канализация не посчитана")
    if p.heated and not p.of("ufh_manifold"):
        out.append("Нет коллектора тёплого пола: контуры не посчитаны")
    if any(o.what in HEAT for o in ends) and _first(p, "boiler") is None:
        out.append("Нет котла: трубы к радиаторам не посчитаны")
    longest = float(rules["floor_heating"]["loop_max_m"])
    heated = {loop.room for loop in loops(p)}
    if p.of("ufh_manifold"):
        out += [
            f"{room['name']}: коллектор тёплого пола слишком далеко, контур длиннее {longest:g} м"
            for room in _heated(p)
            if str(room["name"]) not in heated
        ]
    laid = loops(p)
    most = int(rules["floor_heating"]["manifold_max"])
    if len(laid) > most:
        out.append(
            f"Контуров тёплого пола {len(laid)}, на один коллектор ставят не больше {most}: "
            "нужен второй коллектор или шаг шире"
        )
    far = float(rules["hot_run_max_m"])
    long = max((r.length_m for r in runs(p) if r.what == "hot"), default=0.0)
    if long > far:
        out.append(
            f"Горячая вода идёт до дальнего прибора {long:g} м: нужна рециркуляция "
            "или второй коллектор ближе к приборам"
        )
    rooms = heat(p) if p.heated else []
    lived = {str(room["name"]) for room in _heated(p)}
    out += [
        f"{h.room}: потери {h.loss_w} Вт, тёплый пол {h.floor_w} Вт, радиаторы "
        f"{h.radiators_w} Вт — не хватает {h.short_w} Вт"
        for h in rooms
        if h.room in lived and h.short_w > float(rules["heat_short_ignored_w"])
    ]
    need, have = sum(h.loss_w for h in rooms) / 1000, float(rules["boiler_kw"])
    if p.of("boiler") and need > have:
        out.append(f"Потери {p.whose} {need:.1f} кВт больше мощности котла {have:g} кВт")
    deep = max((s.total_fall_mm for s in sewer(p)), default=0)
    if deep:
        out.append(
            f"Канализация: труба у выхода из {p.whose} ниже самого дальнего прибора на {deep} мм; "
            "проверить, что это выше дна септика"
        )
    if any(p.item(r).get("red_zone") for r in p.rows) or p.of("boiler"):
        out.append(
            "Газ (ввод, счётчик, подводка к котлу и плите) проектирует и подписывает "
            "организация с лицензией"
        )
    return out + [str(x) for x in p.said.get("notes", [])]  # what the object's own rules add
