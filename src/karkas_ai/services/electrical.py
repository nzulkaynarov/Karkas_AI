"""Electrics of the house: points, groups, cable, for the fitter's sheets.

The points (sockets, switches, lamps, cable outlets, the panels) are the rows of the section's
table over the plan of the house (`of_table`; the table is `eo_points.csv`, the plan comes from
the table of sizes): change a row and every number here follows. The by-hand scripts of the 3D
editor hand in its scene instead (`of_scene`). A first draft is proposed by rules
(``pascal_objects/electrical_rules.json``) from the furniture, the doors and the sizes of the
rooms: light in layers, each layer on its own key; nothing else about the house is written in
code. The electrical engineer checks the powers, sections and protection: they are typical
values.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field, replace
from typing import Any

from karkas_ai.services import object_library
from karkas_ai.services.pascal_house import inside
from karkas_ai.services.pascal_mcp import PascalMcp
from karkas_ai.services.room_layout import clear_rect
from karkas_ai.services.section_files import Row

TRADE = "electrical"
#: The side of a room a piece stands with its back to, by its turn.
_BACK = {0: "север", 90: "запад", 180: "юг", 270: "восток"}
#: Which way along the wall (east or south positive) the piece's own right-to-left axis runs.
_AXIS = {0: 1, 90: -1, 180: -1, 270: 1}
#: Free wall kept between a point and the edge of a door or a window, m.
EDGE_M = 0.1
#: How finely a wall is looked over for openings, m.
STEP_M = 0.01
#: Boxes on the wall that are not points of a line: the house panel and other cabinets.
BOXES = {"panel", "cabinet"}
#: Two proposed devices of one kind closer than this on one wall are one device, m.
SAME_M = 0.25
#: The facades of the house as a place of points: lights at the doors, sockets, cameras.
OUTSIDE = "Снаружи"
CEILING = "потолок"
_OPPOSITE = {"север": "юг", "юг": "север", "запад": "восток", "восток": "запад"}
#: Sockets above this are for one fixed consumer (an air conditioner), not for the room, mm.
REACH_MM = 1500
#: Two frames of switches side by side, m between their middles.
FRAME_M = 0.09


class ElectricalError(ValueError):
    """The point cannot stand there; the text is for the person who asked."""


@dataclass(frozen=True)
class Point:
    """A point as the fitter measures it: room, wall, distance from its corner, height."""

    room: str
    key: str
    side: str  # север / юг / запад / восток, «потолок» for what hangs from the ceiling
    along: int  # mm from the room's west (north) corner along the wall
    height: int  # mm from the clean floor to the bottom of the device
    group: str
    note: str = ""
    node_id: str = ""
    x: float = 0.0  # plan position in the model, m
    z: float = 0.0
    number: int = 0
    switch: str = ""  # a light: the key that turns it on
    across: int = 0  # on the ceiling: mm from the room's north wall
    length: int = 0  # a track or a strip: mm, `along` and `across` are its middle
    turn: int = 0  # on the ceiling: 0 runs west to east, 90 north to south

    @property
    def kind(self) -> str:
        item = object_library.library().get(self.key)
        if item is None:
            return "light" if self.side == CEILING else "outlet"
        return str(item.get("kind", "outlet"))


def rules() -> dict[str, Any]:
    path = object_library.LIBRARY_DIR / "electrical_rules.json"
    return dict(json.loads(path.read_text(encoding="utf-8")))


def output(p: Point) -> tuple[int, int]:
    """Lumens and watts of a lamp: by the piece, or by the metre for a track or a strip."""
    item = object_library.library().get(p.key, {})
    metres = p.length / 1000
    return (
        round(item.get("lm", item.get("lm_m", 0) * metres)),
        round(item.get("watts", item.get("watts_m", 0) * metres)),
    )


def _line(r: dict[str, Any], room: str, group: str) -> str:
    """The panel's line of a light: the rules split the rooms between the light lines."""
    if group != "light":
        return group
    return str((r.get("light") or {}).get("room_line", {}).get(room, "light"))


def controls(p: Point) -> tuple[str, list[str]]:
    """The room a switch lights and its keys in order («Свет: Кухня: общий, столешница»)."""
    if not p.note.startswith("Свет: "):
        return "", []
    room, _, keys = p.note[6:].partition(": ")
    return room, [k.strip() for k in keys.split(",") if k.strip()]


class House:
    """The rooms, walls and openings of the scene, asked the way a fitter would."""

    def __init__(self, scene: dict[str, Any]) -> None:
        self.nodes: dict[str, dict[str, Any]] = scene["nodes"]
        self.walls = [n for n in self.nodes.values() if n.get("type") == "wall"]
        self.zones = {
            str(n["name"]): n
            for n in self.nodes.values()
            if n.get("type") == "zone" and n.get("name") and len(n.get("polygon") or []) >= 3
        }
        self.rects = {name: clear_rect(z, self.walls) for name, z in self.zones.items()}
        #: A room's own floor against the floor of the house, m; none named: the same floor.
        self.floors: dict[str, float] = {}
        #: The plan the house was read from, where it has storeys laid side by side.
        self.storeyed: dict[str, Any] | None = None
        #: What is written above each storey on a drawing: text, x, z (m).
        self.captions: list[tuple[str, float, float]] = []
        xs, zs = [], []
        for w in self.walls:
            half = float(w.get("thickness") or 0) / 2
            for x, z in (w["start"], w["end"]):
                xs += [x - half, x + half]
                zs += [z - half, z + half]
        #: The outer faces of the house: west, east, north, south.
        self.outer = (min(xs), max(xs), min(zs), max(zs)) if xs else (0.0, 0.0, 0.0, 0.0)

    def rect(self, room: str) -> tuple[float, float, float, float]:
        if room == OUTSIDE:
            return self.outer
        if room not in self.rects:
            raise ElectricalError(f"Нет такой комнаты: «{room}».")
        return self.rects[room]

    def apart(self, ax: float, az: float, bx: float, bz: float) -> float:
        """Metres of cable between two places along the two axes of the house; between two
        storeys the places are taken where they truly stand and the rise is added."""
        if self.storeyed is None:
            return abs(ax - bx) + abs(az - bz)
        from karkas_ai.services import object_plan

        a, b = (ax * 1000, -az * 1000), (bx * 1000, -bz * 1000)
        return object_plan.apart(self.storeyed, a, b) / 1000

    def drop(self, p: Point, ceiling: float) -> float:
        """Metres of cable from the ceiling down to the point: its height is counted from
        the floor of its own room, and one floor may lie lower."""
        if p.side == CEILING:
            return 0.0
        return ceiling - self.floors.get(p.room, 0.0) - p.height / 1000

    def room_at(self, x: float, z: float) -> str | None:
        return next((n for n, zn in self.zones.items() if inside((x, z), zn["polygon"])), None)

    def ceiling(self, room: str) -> str:
        zone = self.zones[room]["id"]
        for i, n in self.nodes.items():
            if n.get("type") == "ceiling" and n.get("zoneId") == zone:
                return i
        raise ElectricalError(f"У помещения «{room}» в модели нет потолка.")

    def face(self, room: str, side: str, along: float) -> tuple[float, float]:
        """The point of the wall's face at `along` metres from the room's corner."""
        west, east, north, south = self.rect(room)
        if side in {"восток", "запад"}:
            return (east if side == "восток" else west), north + along
        if side in {"север", "юг"}:
            return west + along, (north if side == "север" else south)
        raise ElectricalError(f"Нет такой стены: «{side}».")

    def wall_at(self, x: float, z: float) -> tuple[dict[str, Any], float]:
        """The wall whose face passes this point, and the distance along it from its start."""
        best: tuple[float, dict[str, Any], float] | None = None
        for w in self.walls:
            (x0, z0), (x1, z1) = w["start"], w["end"]
            length = math.dist((x0, z0), (x1, z1)) or 1.0
            t = ((x - x0) * (x1 - x0) + (z - z0) * (z1 - z0)) / length
            if not -0.01 <= t <= length + 0.01:
                continue
            off = abs((x - x0) * (z1 - z0) - (z - z0) * (x1 - x0)) / length
            miss = abs(off - float(w.get("thickness") or 0) / 2)
            if miss < 0.06 and (best is None or miss < best[0]):
                best = (miss, w, t)
        if best is None:
            raise ElectricalError("Здесь нет стены: проём или соседняя комната.")
        return best[1], best[2]

    def openings(self, wall_id: str) -> list[dict[str, Any]]:
        return [
            n
            for n in self.nodes.values()
            if n.get("parentId") == wall_id and n.get("type") in {"door", "window"}
        ]

    def through(
        self, room: str, kind: str = "door"
    ) -> list[tuple[float, float, float, bool, str | None]]:
        """The doors (or windows) of the room: width, middle (x, z), whether the wall runs
        north-south, and the room behind it (none: the street). For the facades: every
        opening to the street, with the room inside."""
        mine = None if room == OUTSIDE else room
        out = []
        for w in self.walls:
            (x0, z0), (x1, z1) = w["start"], w["end"]
            length = math.dist((x0, z0), (x1, z1)) or 1.0
            for o in self.openings(w["id"]):
                if o["type"] != kind:
                    continue
                t = o["position"][0] / length
                x, z = x0 + (x1 - x0) * t, z0 + (z1 - z0) * t
                nx, nz = -(z1 - z0) / length, (x1 - x0) / length
                reach = float(w.get("thickness") or 0) / 2 + 0.15
                sides = [self.room_at(x + nx * k * reach, z + nz * k * reach) for k in (1, -1)]
                if mine in sides and sides[0] != sides[1]:
                    other = sides[1] if sides[0] == mine else sides[0]
                    out.append((float(o["width"]), x, z, abs(nx) > 0.5, other))
        return out

    def doors(self, room: str) -> list[tuple[float, float, float, bool, str | None]]:
        return self.through(room, "door")

    def beside(self, room: str, x: float, z: float, runs_north_south: bool) -> tuple[str, float]:
        """The wall of the room an opening at (x, z) is in, and its place along that wall."""
        west, east, north, south = self.rect(room)
        if runs_north_south:
            return ("запад" if abs(x - west) < abs(x - east) else "восток"), z - north
        return ("север" if abs(z - north) < abs(z - south) else "юг"), x - west

    def free(self, room: str, side: str, along: float, height: float, half: float) -> float:
        """The nearest place along the wall where the point does not sit in an opening."""
        west, east, north, south = self.rect(room)
        span = (south - north) if side in {"восток", "запад"} else (east - west)
        blocked: list[tuple[float, float]] = []
        for other in range(1, int(span / STEP_M)):
            try:
                wall, t = self.wall_at(*self.face(room, side, other * STEP_M))
            except ElectricalError:
                blocked.append(((other - 0.5) * STEP_M, (other + 0.5) * STEP_M))
                continue
            for o in self.openings(wall["id"]):
                low = o["position"][1] - o["height"] / 2
                if abs(t - o["position"][0]) < o["width"] / 2 and (
                    low - EDGE_M < height < low + o["height"] + EDGE_M
                ):
                    blocked.append(((other - 0.5) * STEP_M, (other + 0.5) * STEP_M))
        margin = half + EDGE_M

        def ok(a: float) -> bool:
            return half + 0.05 <= a <= span - half - 0.05 and all(
                a + margin <= lo or a - margin >= hi for lo, hi in blocked
            )

        for step in range(0, int(span / 0.01)):
            for a in (along - step * 0.01, along + step * 0.01):
                if ok(a):
                    return round(a, 3)
        raise ElectricalError(f"На этой стене в помещении «{room}» нет места.")


@dataclass(frozen=True)
class Electrics:
    """The section as one: the house and the points in it."""

    house: House
    points: tuple[Point, ...]
    #: Power of a line set by a person instead of the typical one: its number → W.
    power: dict[str, int] = field(default_factory=dict)
    #: An object of the plot: its own rules (lines, input, checks) instead of the house's.
    said: dict[str, Any] = field(default_factory=dict)


#: What the house's rules say of the house alone: an object of the plot does not take it over.
OWN = ("wiring", "purchase", "lots", "works")


def rules_of(eo: Electrics) -> dict[str, Any]:
    """The rules a section is counted by: the house's, an object's own laid over them."""
    if not eo.said:
        return rules()
    return {**{k: v for k, v in rules().items() if k not in OWN}, **eo.said}


def of_scene(scene: dict[str, Any]) -> Electrics:
    return Electrics(House(scene), tuple(points(scene)))


def of_table(
    plan: dict[str, Any],
    rows: list[Row],
    power: dict[str, int] | None = None,
    said: dict[str, Any] | None = None,
) -> Electrics:
    """The points of the table over the plan of the house, under the table's own numbers.

    `said` is what an object of the plot has of its own: the lines of its panel, its input,
    what to check; the plan is then the object's.
    """
    items = object_library.library()
    known = {str(room["name"]) for room in plan["rooms"]} | {OUTSIDE}
    wrong = [f"№ {r.number}: нет помещения «{r.room}»" for r in rows if r.room not in known]
    wrong += [f"№ {r.number}: нет прибора «{r.key}» в каталоге" for r in rows if r.key not in items]
    if wrong:
        raise ElectricalError("; ".join(wrong) + ".")
    return Electrics(
        _house_of(plan),
        tuple(
            Point(
                r.room, r.key, r.place, r.along, r.height, r.line, r.note, str(r.number),
                r.x / 1000, -r.y / 1000, r.number, r.control, r.across, r.length, r.turn,
            )
            for r in sorted(rows, key=lambda r: r.number)
        ),
        power or {},
        said or {},
    )  # fmt: skip


def _house_of(plan: dict[str, Any]) -> House:
    """The plan of the house (mm, y north) asked the way the scene is (m, z south)."""
    nodes: dict[str, dict[str, Any]] = {}
    for wall in plan["walls"]:
        x0, y0, x1, y1 = (v / 1000 for v in wall["rect"])
        k = 0 if wall["axis"] == "x" else 1
        middle = (y0 + y1) / 2 if k == 0 else (x0 + x1) / 2
        ends = [[x0, -middle], [x1, -middle]] if k == 0 else [[middle, -y0], [middle, -y1]]
        nodes[wall["name"]] = {
            "id": wall["name"], "type": "wall", "start": ends[0], "end": ends[1],
            "thickness": wall["thickness"] / 1000,
        }  # fmt: skip
        for o in wall["openings"]:
            at = (o["rect"][k] + o["rect"][k + 2]) / 2 - wall["rect"][k]
            nodes[o["name"]] = {
                "id": o["name"], "parentId": wall["name"], "kind": o["kind"],
                "type": "window" if o["kind"] == "window" else "door",
                "position": [at / 1000, (o["sill"] + o["height"] / 2) / 1000, 0],
                "width": o["width"] / 1000, "height": o["height"] / 1000,
            }  # fmt: skip
    rooms = sorted(plan["rooms"], key=lambda room: int(room["number"]))
    for room in rooms:
        nodes[f"room-{room['number']}"] = {
            "id": f"room-{room['number']}", "type": "zone", "name": str(room["name"]),
            "polygon": [[x / 1000, -y / 1000] for x, y in room["outline"]],
            "ceilingHeight": float(plan.get("ceiling") or 2700) / 1000,
        }  # fmt: skip
    house = House({"nodes": nodes})
    if plan.get("storeys"):
        from karkas_ai.services import object_plan

        house.storeyed = plan
        house.captions = [(t, x / 1000, -y / 1000) for t, x, y in object_plan.captions(plan)]
    for room in rooms:
        x0, y0, x1, y1 = (v / 1000 for v in room["rect"])
        house.rects[str(room["name"])] = (x0, x1, -y1, -y0)  # the clear size, as surveyed
        house.floors[str(room["name"])] = float(room.get("floor") or 0) / 1000
    faces = [[v / 1000 for v in wall["rect"]] for wall in plan["walls"]]
    house.outer = (
        min(f[0] for f in faces), max(f[2] for f in faces),
        -max(f[3] for f in faces), -min(f[1] for f in faces),
    )  # fmt: skip
    return house


def _half_width(key: str) -> float:
    params = object_library.library()[key]["params"]
    width = params.get("length", 0.071 * params.get("gangs", 1) + 0.01)
    return float(params.get("width", width)) / 2


def _overhead(
    house: House,
    r: dict[str, Any],
    room: str,
    rule: dict[str, Any],
    x: float,
    z: float,
    length: float = 0,
    turn: int = 0,
) -> Point:
    west, _, north, _ = house.rect(room)
    return Point(
        room,
        rule["key"],
        CEILING,
        round((x - west) * 1000),
        0,
        _line(r, room, rule.get("group") or "light"),
        rule.get("note", ""),
        x=round(x, 3),
        z=round(z, 3),
        switch=rule.get("switch", ""),
        across=round((z - north) * 1000),
        length=round(length * 1000),
        turn=turn,
    )


def draft(scene: dict[str, Any]) -> tuple[list[Point], list[str]]:
    """Points proposed by the rules, and what the rules could not place."""
    house, r = House(scene), rules()
    names = {v["name"]: k for k, v in object_library.library().items()}
    out: list[Point] = []
    missed: list[str] = []

    def add(room: str, rule: dict[str, Any], side: str, along: float, length: float = 0) -> None:
        key, height = rule["key"], rule["height"] / 1000
        try:
            place = house.free(room, side, along, height, length / 2 or _half_width(key))
        except ElectricalError as exc:
            missed.append(f"{object_library.library()[key]['name']}: {exc}")
            return
        group = _line(r, room, rule.get("group") or r["room_group"].get(room, "living"))
        new = Point(
            room,
            key,
            side,
            round(place * 1000),
            rule["height"],
            group,
            rule.get("note", "").replace("{room}", room),
            switch=rule.get("switch", ""),
            length=round(length * 1000),
        )
        # An opening can push two wanted places to the same free one.
        if not any(
            (p.room, p.side, p.key, p.height) == (room, side, key, new.height)
            and abs(p.along - new.along) < SAME_M * 1000
            for p in out
        ):
            out.append(new)

    for rule in r["fixed"]:
        room = rule["room"]
        if room not in house.zones and room != OUTSIDE:
            continue
        if "ceiling" in rule:
            west, east, north, south = house.rect(room)
            fx, fz = rule["ceiling"]
            out.append(
                _overhead(
                    house, r, room, rule, west + (east - west) * fx, north + (south - north) * fz
                )
            )
        else:
            add(room, rule, rule["side"], rule["along"] / 1000)
    for node in house.nodes.values():
        key = names.get(str(node.get("name")))
        if node.get("type") != "item" or key not in r["by_piece"]:
            continue
        x, _, z = node["position"]
        room = house.room_at(x, z)
        if room is None:
            continue
        turn = round(math.degrees(float((node.get("rotation") or [0, 0, 0])[1]))) % 360
        if turn not in _BACK:
            continue
        west, _, north, _ = house.rect(room)
        middle = (z - north) if turn in {90, 270} else (x - west)
        width = float(node["asset"]["dimensions"][0])
        for rule in r["by_piece"][key]:
            if rule.get("ceiling"):
                out.append(_overhead(house, r, room, rule, x, z))
                continue
            shift = rule.get("along", 0) * width + rule.get("offset", 0) / 1000
            # A strip as long as the piece it lights.
            length = width if rule.get("length") == "piece" else 0
            add(room, rule, _BACK[turn], middle + _AXIS[turn] * shift, length)
    for room in (r.get("checks") or {}).get("perimeter_rooms", []) if "by_perimeter" in r else []:
        if room not in house.zones:
            continue
        more = _fill(house, r, room, [p for p in out if p.room == room])
        out += more
        low = r["by_perimeter"].get("low")
        if low and more:
            add(room, low, more[0].side, more[0].along / 1000 + low["offset"] / 1000)
    window = r.get("by_window") or {}
    for room in window.get("rooms", []):
        for width, x, z, runs, _other in (
            house.through(room, "window") if room in house.zones else []
        ):
            side, middle = house.beside(room, x, z, runs)
            add(room, window, side, middle + width / 2 + window["from_edge"] / 1000)
    general = _lights(house, r)
    # The keys of a room in the order a person thinks of them: general light first.
    out += _switches(house, r, [*general, *out])
    return [*out, *general], missed


def _fill(house: House, r: dict[str, Any], room: str, there: list[Point]) -> list[Point]:
    """Sockets that bring a living room up to «one per so many metres of its walls»: each
    stands where the free wall is farthest from the sockets already proposed."""
    rule = r["by_perimeter"]
    west, east, north, south = house.rect(room)
    need = math.ceil(2 * ((east - west) + (south - north)) / float(rule["per_m"]) - 1e-9)
    height, half = rule["height"] / 1000, _half_width(rule["key"])
    corner = rule["from_corner"] / 1000
    pieces = [
        object_library.footprint(n)
        for n in house.nodes.values()
        if n.get("type") == "item"
        and house.nodes.get(n.get("parentId") or "", {}).get("type") == "level"
    ]
    spots: list[tuple[str, float, float, float]] = []
    for side, span in (
        ("север", east - west),
        ("юг", east - west),
        ("запад", south - north),
        ("восток", south - north),
    ):
        for k in range(int(corner / 0.1), int((span - corner) / 0.1) + 1):
            a = k * 0.1
            try:
                if abs(house.free(room, side, a, height, half) - a) > 0.005:
                    continue
            except ElectricalError:
                continue
            x, z = house.face(room, side, a)
            # A socket behind a wardrobe or a bed is of no use: 150 mm into the room is free.
            ix = x + (0.15 if side == "запад" else -0.15 if side == "восток" else 0)
            iz = z + (0.15 if side == "север" else -0.15 if side == "юг" else 0)
            if not any(
                w - 0.1 < ix < e + 0.1 and n - 0.1 < iz < s_ + 0.1 for w, e, n, s_ in pieces
            ):
                spots.append((side, a, x, z))
    taken = [house.face(room, p.side, p.along / 1000) for p in there if _for_the_room(p)]
    group = r["room_group"].get(room, "living")
    out: list[Point] = []
    while len(taken) < need and spots:
        side, a, x, z = max(
            spots, key=lambda s: min((math.dist((s[2], s[3]), t) for t in taken), default=99.0)
        )
        taken.append((x, z))
        out.append(Point(room, rule["key"], side, round(a * 1000), rule["height"], group))
        spots = [s for s in spots if math.dist((s[2], s[3]), (x, z)) > 1.0]
    return out


def _for_the_room(p: Point) -> bool:
    """A socket anyone in the room can use: not the one under the ceiling for a conditioner."""
    return p.kind in {"socket", "socket_wet"} and p.height <= REACH_MM


def _lights(house: House, r: dict[str, Any]) -> list[Point]:
    """The light of every room in layers, each layer a key of its own: tracks and strips
    along the lines the rules give, spots in a grid over the layer's part of the room (by
    the count given, or by the lumens a square metre asks)."""
    spec = r.get("light")
    if not spec:
        return []
    items = object_library.library()
    out: list[Point] = []
    for room in house.zones:
        mine = spec["rooms"].get(room, {})
        west, east, north, south = house.rect(room)
        wide, deep = east - west, south - north
        layers = mine.get("layers") or [{"name": spec["name"]}]
        for layer in layers:
            key = layer.get("key") or mine.get("key") or spec["key"]
            rule = {"key": key, "switch": layer["name"], "note": layer.get("note", "")}
            for fx0, fz0, fx1, fz1 in layer.get("lines", []):
                ax, az = west + wide * fx0, north + deep * fz0
                bx, bz = west + wide * fx1, north + deep * fz1
                turn = 90 if abs(bz - az) > abs(bx - ax) else 0
                run = math.dist((ax, az), (bx, bz))
                out.append(_overhead(house, r, room, rule, (ax + bx) / 2, (az + bz) / 2, run, turn))
            if "lines" in layer:
                continue
            fx0, fz0, fx1, fz1 = layer.get("box", [0, 0, 1, 1])
            x0, dx = west + wide * fx0, wide * (fx1 - fx0)
            z0, dz = north + deep * fz0, deep * (fz1 - fz0)
            if "grid" in layer:
                cols, rows = layer["grid"]
            else:
                per = float(layer.get("lm_per_m2", mine.get("lm_per_m2", spec["lm_per_m2"])))
                count = max(1, math.ceil(dx * dz * per / float(items[key]["lm"]) - 1e-9))
                cols = min(count, max(1, round(dx / float(spec["step_m"]))))
                rows = math.ceil(count / cols)
            out += [
                _overhead(
                    house, r, room, rule, x0 + dx * (i + 0.5) / cols, z0 + dz * (j + 0.5) / rows
                )
                for j in range(rows)
                for i in range(cols)
            ]
        if mine.get("sensor"):
            eye = {"key": "motion_sensor", "switch": layers[0]["name"], "note": "Включает свет сам"}
            out.append(
                _overhead(house, r, room, eye, (west + east) / 2, north + (south - north) * 0.2)
            )
    return out


def _switches(house: House, r: dict[str, Any], lights: list[Point]) -> list[Point]:
    """Keys for the light: every group of a room at its way in, the walk-through group at each
    other door, the street light at a street door; for wet rooms and the boiler room on the
    outer side of the wall. A light at every street door."""
    by, spec = r["by_door"], r.get("light") or {}
    own = set(spec.get("own_switch", []))
    street = by.get("street_light")
    height = by["switch_height"]
    groups: dict[str, list[str]] = {}
    for p in lights:
        if p.switch and p.switch not in own and p.room != OUTSIDE and p.kind != "switch":
            keys = groups.setdefault(p.room, [])
            if p.switch not in keys:
                keys.append(p.switch)
    out: list[Point] = []

    def frames(at: str, side: str, start: float, room: str, keys: list[str]) -> None:
        wet = "switch_wet" if at == OUTSIDE else "switch"
        most = 2 if at == OUTSIDE else 3
        count = math.ceil(len(keys) / most)
        size = math.ceil(len(keys) / count)
        try:
            first = house.free(at, side, start, height / 1000, 0.041)
        except ElectricalError:
            return
        for k in range(count):
            mine = keys[k * size : (k + 1) * size]
            out.append(
                Point(
                    at,
                    f"{wet}_{len(mine)}",
                    side,
                    round((first + k * FRAME_M) * 1000),
                    height,
                    _line(r, room, "light"),
                    f"Свет: {room}: {', '.join(mine)}",
                )
            )

    for room, keys in groups.items():
        mine = spec.get("rooms", {}).get(room, {})
        doors = house.doors(room)
        if mine.get("sensor") or not doors:
            continue
        from_street = mine.get("entry") == "street"
        # The way in: a door from another room before one to the street or to a wet room.
        doors.sort(key=lambda d: ((d[4] is None) != from_street, d[4] in by["outside_for"], d[0]))
        way = mine.get("way") or keys[0]
        for k, (width, x, z, runs, other) in enumerate(doors):
            apart = room in by["outside_for"]
            if k and (apart or other in by["outside_for"] or not by.get("street_too")):
                continue
            wanted = list(keys) if k == 0 else [way]
            if other is None and street:
                wanted.append(street["switch"])
            at = (other or OUTSIDE) if apart else room
            side, middle = house.beside(at, x, z, runs)
            frames(at, side, middle + width / 2 + by["from_edge"] / 1000 + 0.04, room, wanted)
    for width, x, z, runs, _inside in house.doors(OUTSIDE) if street else []:
        side, middle = house.beside(OUTSIDE, x, z, runs)
        try:
            place = house.free(
                OUTSIDE,
                side,
                middle + width / 2 + 0.3,
                street["height"] / 1000,
                _half_width(street["key"]),
            )
        except ElectricalError:
            continue
        out.append(
            Point(
                OUTSIDE,
                street["key"],
                side,
                round(place * 1000),
                street["height"],
                street["group"],
                street.get("note", ""),
                switch=street["switch"],
            )
        )
    return out


def _length(node: dict[str, Any]) -> float:
    """Metres of a track or a strip as it stands in the model: a person may stretch it."""
    return float(((node.get("source") or {}).get("params") or {}).get("length") or 0)


def _wall_side(nx: float, nz: float) -> str:
    """The wall of a room a device is on, by the way it looks."""
    if abs(nx) > 0.5:
        return "запад" if nx > 0 else "восток"
    return "север" if nz > 0 else "юг"


def points(scene: dict[str, Any]) -> list[Point]:
    """The points standing in the model now, numbered room by room, the facades last."""
    house, r = House(scene), rules()
    names = {v["name"]: k for k, v in object_library.library().items() if v.get("trade") == TRADE}
    found: list[Point] = []
    for i, n in house.nodes.items():
        if n.get("type") != "item":
            continue
        parent = house.nodes.get(n.get("parentId") or "", {})
        mark = (n.get("metadata") or {}).get("karkas") or {}
        key = mark.get("key") or names.get(str(n.get("name")))
        if parent.get("type") == "ceiling":
            if key is None and (n.get("asset") or {}).get("category") != "light":
                continue
            x, _, z = n["position"]
            room = house.room_at(x, z)
            if room is None:
                continue
            rule = {"key": key or "light", "group": mark.get("group"), "note": mark.get("note", "")}
            turn = round(math.degrees(float((n.get("rotation") or [0, 0, 0])[1]))) % 180
            found.append(
                replace(
                    _overhead(
                        house,
                        r,
                        room,
                        {**rule, "switch": mark.get("switch", "")},
                        x,
                        z,
                        _length(n),
                        90 if 45 <= turn < 135 else 0,
                    ),
                    node_id=i,
                )
            )
            continue
        if key is None or parent.get("type") != "wall":
            continue
        (x0, z0), (x1, z1) = parent["start"], parent["end"]
        length = math.dist((x0, z0), (x1, z1)) or 1.0
        t = n["position"][0] / length
        sign = -1 if n.get("side") == "back" else 1
        nx, nz = -(z1 - z0) / length * sign, (x1 - x0) / length * sign
        half = float(parent.get("thickness") or 0) / 2
        x, z = x0 + (x1 - x0) * t + nx * half, z0 + (z1 - z0) * t + nz * half
        room = house.room_at(x + nx * 0.1, z + nz * 0.1)
        side = _wall_side(nx, nz)
        if room is None:
            west, east, north, south = house.outer
            edge = {"запад": east - x, "восток": x - west, "север": south - z, "юг": z - north}
            if abs(edge[side]) > 0.07:
                continue  # in a doorway or on a wall no room looks at
            room, side = OUTSIDE, _OPPOSITE[side]
        west, _, north, _ = house.rect(room)
        along = (z - north) if side in {"запад", "восток"} else (x - west)
        found.append(
            Point(
                room,
                key,
                side,
                round(along * 1000),
                round(n["position"][1] * 1000),
                mark.get("group") or _line(r, room, r["room_group"].get(room, "living")),
                mark.get("note", ""),
                i,
                x,
                z,
                switch=mark.get("switch", ""),
                length=round(_length(n) * 1000),
            )
        )
    order = {name: k for k, name in enumerate([*house.zones, OUTSIDE])}
    sides = ["север", "восток", "юг", "запад", CEILING]
    found.sort(key=lambda p: (order[p.room], sides.index(p.side), p.across, p.along, p.height))
    return [replace(p, number=k) for k, p in enumerate(found, 1)]


def place(pascal: PascalMcp, scene_id: str, new: list[Point]) -> int:
    """Stand the points on their walls and ceilings; every place is found before the first
    is placed."""
    pascal.call("load_scene", {"id": scene_id})
    house = House(pascal.call("get_scene", {}))
    items = object_library.library()
    calls: list[tuple[Point, str, list[float], str | None]] = []
    for p in new:
        if p.side == CEILING:
            calls.append((p, house.ceiling(p.room), [p.x, 0.0, p.z], None))
            continue
        x, z = house.face(p.room, p.side, p.along / 1000)
        wall, t = house.wall_at(x, z)
        (x0, z0), (x1, z1) = wall["start"], wall["end"]
        length = math.dist((x0, z0), (x1, z1))
        west, east, north, south = house.rect(p.room)
        to_room = ((west + east) / 2 - x, (north + south) / 2 - z)
        front = -(z1 - z0) / length * to_room[0] + (x1 - x0) / length * to_room[1] > 0
        if p.room == OUTSIDE:
            front = not front  # it looks away from the house
        position = [round(t, 4), p.height / 1000, 0.0]
        calls.append((p, wall["id"], position, "front" if front else "back"))
    object_library.brief(pascal, [items[p.key]["name"] for p in new])
    marks = []
    for p, parent, position, side in calls:
        item = items[p.key]
        size = {**item["params"], "length": p.length / 1000} if p.length else item["params"]
        node_id = object_library.add(
            pascal, p.key, parent, position, side=side, size=size, turn=p.turn or None
        )
        mark = {"trade": TRADE, "key": p.key, "group": p.group, "note": p.note}
        if p.switch:
            mark["switch"] = p.switch
        marks.append({"op": "update", "id": node_id, "data": {"metadata": {"karkas": mark}}})
    if marks:
        pascal.call("apply_patch", {"patches": marks})
    return len(marks)


@dataclass(frozen=True)
class Group:
    """A line of the panel, counted from the points it feeds."""

    key: str
    name: str
    points: tuple[Point, ...]
    watts: int
    breaker: str
    rcd: str
    cable: str
    cable_m: int
    phase: str
    red_zone: bool
    #: The line's number in the panel's schedule: 2.01, 2.02 (2 is this house).
    number: str = ""
    demand: float = 1.0  # the share of its power that works at once, typical
    start: str = "panel"  # the box the line starts at


def _ceiling_m(house: House) -> float:
    zones = house.zones.values()
    return max((float(z.get("ceilingHeight") or 2.7) for z in zones), default=2.7)


@dataclass(frozen=True)
class Run:
    """One cable from its box to what it feeds: a group of light, or a point of its own."""

    room: str
    name: str
    points: tuple[int, ...]
    cable: str
    metres: int
    line: str = ""  # the panel's line it is a part of: a key of the rules' groups
    start: str = "panel"  # the box it starts at
    watts: int = 0
    volts: int = 230


def _box(eo: Electrics, key: str) -> Point | None:
    """The box a cable starts at: the house panel, or the cabinet of that key."""
    found = eo.points
    if key == "panel":
        return next((p for p in found if p.kind == "panel"), None)
    return next((p for p in found if p.key == key), None)


def _chain(eo: Electrics, feed: Point, points: list[Point]) -> int:
    """Metres of one cable from the box by the ceiling, down to a point and on to the next."""
    house, ceiling = eo.house, _ceiling_m(eo.house)
    at, here, length, left = (feed.x, feed.z), house.drop(feed, ceiling), 0.0, list(points)
    while left:
        nxt = min(left, key=lambda p: house.apart(p.x, p.z, at[0], at[1]))
        drop = house.drop(nxt, ceiling)
        length += here + house.apart(nxt.x, nxt.z, at[0], at[1]) + drop
        at, here = (nxt.x, nxt.z), drop
        left.remove(nxt)
    return math.ceil(length * (1 + float(rules_of(eo)["cable_reserve"])))


def _reach(eo: Electrics, feed: Point, p: Point) -> int:
    """Metres of a point's own cable from the box, by the ceiling and down."""
    return _chain(eo, feed, [p])


def light_runs(eo: Electrics) -> list[Run]:
    """A cable of its own from the house panel to every group of light.

    The rules' `wiring.light` asks for it: a relay or a dimmer in the panel then turns the
    group, and the key on the wall is a button. `each` names the lamps that take a cable
    apiece; a lamp the catalog gives a low voltage (`volts`) is fed from a supply in the
    panel by `low_cable`.
    """
    r = rules_of(eo)
    spec = (r.get("wiring") or {}).get("light")
    panel = _box(eo, "panel")
    if not spec or panel is None:
        return []
    items = object_library.library()
    found: dict[tuple[str, str, int], list[Point]] = {}
    for p in eo.points:
        if not p.switch or p.kind in {"switch", "sensor"}:
            continue
        alone = any(
            all(getattr(p, k) == v for k, v in rule.items()) for rule in spec.get("each", [])
        )
        found.setdefault((p.room, p.switch, p.number if alone else 0), []).append(p)
    out = []
    for (room, key, number), lamps in found.items():
        volts = max(int(items.get(p.key, {}).get("volts", 0)) for p in lamps) or 230
        line = lamps[0].group
        low = volts < 50 and spec.get("low_cable")
        out.append(
            Run(
                room,
                key + (f" № {number}" if number else ""),
                tuple(p.number for p in lamps),
                str(spec["low_cable"] if low else r["groups"][line]["cable"]),
                _chain(eo, panel, lamps),
                line,
                watts=sum(output(p)[1] for p in lamps),
                volts=volts,
            )
        )
    return out


def _asked(eo: Electrics, ask: dict[str, Any]) -> list[Point]:
    """The points of the table a rule names: by `kind`, `key`, `line`, the start of the note."""
    want = {"group" if k == "line" else k: v for k, v in ask.items() if k != "note"}
    note = str(ask.get("note", ""))
    return [
        p
        for p in eo.points
        if p.note.startswith(note) and all(getattr(p, k) == v for k, v in want.items())
    ]


def own_runs(eo: Electrics) -> list[Run]:
    """The cables the rules' `wiring` adds beside the panel's lines: a twisted pair from the
    house panel to every key (`buttons`), and what `more` names (a second cable to a point,
    pairs between the cabinets)."""
    w = rules_of(eo).get("wiring") or {}
    out: list[Run] = []
    panel = _box(eo, "panel")
    if w.get("buttons") and panel is not None:
        spec = w["buttons"]
        out += [
            Run(p.room, str(spec.get("name", "Кнопка")), (p.number,), str(spec["cable"]),
                _reach(eo, panel, p))
            for p in eo.points
            if p.kind == "switch"
        ]  # fmt: skip
    for rule in w.get("more", []):
        start = str(rule.get("from", "panel"))
        feed = _box(eo, start)
        for p in _asked(eo, rule["to"]) if "to" in rule else []:
            if feed is not None:
                out.append(
                    Run(p.room, str(rule["what"]), (p.number,), str(rule["cable"]),
                        _reach(eo, feed, p), start=start)
                )  # fmt: skip
        if rule.get("feeder"):
            metres = int(rule["feeder"]) * (feeder_m(eo) or 0)
            out.append(Run("", str(rule["what"]), (), str(rule["cable"]), metres, start=start))
    return out


def point_runs(eo: Electrics) -> list[Run]:
    """Every cable that goes to one point alone: the points of the lines that are a star,
    then the cables of `own_runs`. What the fitter cuts and marks one by one."""
    out = [
        Run(p.room, p.note, (p.number,), g.cable, _reach(eo, feed, p), g.key, g.start)
        for g in groups(eo)
        if rules_of(eo)["groups"][g.key].get("star")
        for feed in [_box(eo, g.start)]
        if feed is not None
        for p in g.points
    ]
    return [*out, *own_runs(eo)]


def controller(eo: Electrics) -> dict[str, Any] | None:
    """How much of the light controller the table takes: relays and inputs, used and had.

    A group of light takes a relay, except the dimmed ones and those fed at a voltage a
    dimmer of its own regulates; every key of a button takes an input.
    """
    spec = (rules_of(eo).get("wiring") or {}).get("controller")
    if not spec:
        return None
    dimmed, apart = set(spec.get("dimmed", [])), set(spec.get("no_relay_volts", []))
    switched = [x for x in light_runs(eo) if x.name not in dimmed and x.volts not in apart]
    keys = sum(len(controls(p)[1]) or 1 for p in eo.points if p.kind == "switch")
    return {
        "groups": len(switched),
        "relays": len(switched) + int(spec.get("other_relays", 0)),
        "relays_of": int(spec["relays"]),
        "inputs": keys,
        "inputs_of": int(spec["inputs"]),
        "other": str(spec.get("other", "")),
    }


def groups(eo: Electrics) -> list[Group]:
    """The panel's lines: what each feeds, its cable by the walls and ceiling, its phase."""
    r = rules_of(eo)
    panel = int(r.get("number", 2))  # the panel's number on the plot: 2 is the old house
    all_points = eo.points
    runs = light_runs(eo)
    buttons = bool((r.get("wiring") or {}).get("buttons"))
    out: list[Group] = []
    load = {f"L{k}": 0 for k in range(1, int(r.get("input", {}).get("phases", 3)) + 1)}
    rows: list[tuple[str, dict[str, Any], list[Point], int, str]] = []
    for key, spec in r["groups"].items():
        mine = [p for p in all_points if p.group == key and p.kind not in BOXES]
        if not mine:
            continue
        number = f"{panel}.{len(rows) + 1:02d}"
        each = int(spec.get("watts_each", 0))
        lit = sum(output(p)[1] or each for p in mine if p.kind in {"light", "outlet"})
        rows.append((key, spec, mine, eo.power.get(number, int(spec.get("watts", lit))), number))
    for key, spec, mine, watts, number in sorted(rows, key=lambda x: -x[3]):
        # A line starts at the house panel, or at the cabinet its rule names.
        feed = next(
            (p for p in all_points if p.key == spec["from"])
            if "from" in spec
            else (p for p in all_points if p.kind == "panel"),
            None,
        )
        metres = 0
        if feed is not None and spec.get("star"):  # a cable of its own to every point
            metres = sum(_reach(eo, feed, p) for p in mine)
        elif feed is not None:
            # A group of light with a cable of its own, a key that is a button on a twisted
            # pair: the rest of the line is one cable from point to point.
            own = [run for run in runs if run.line == key and run.cable == spec["cable"]]
            apart = {n for run in runs if run.line == key for n in run.points}
            rest = [
                p for p in mine if p.number not in apart and not (buttons and p.kind == "switch")
            ]
            metres = sum(run.metres for run in own) + _chain(eo, feed, rest)
        phase = min(load, key=lambda k: load[k]) if watts else "—"
        if watts:
            load[phase] += watts
        out.append(
            Group(
                key,
                spec["name"],
                tuple(mine),
                watts,
                spec["breaker"],
                spec["rcd"],
                spec["cable"],
                metres,
                phase,
                bool(spec.get("red_zone")),
                number,
                float(spec.get("demand", 1)),
                str(spec.get("from", "panel")),
            )
        )
    keys = list(r["groups"])
    return sorted(out, key=lambda g: keys.index(g.key))


def load(eo: Electrics) -> dict[str, float]:
    """The power the section's lines ask of its input: installed, with each line's share
    that works at once, and all together by the input's own share; the current by its volts."""
    inp = rules_of(eo).get("input") or {}
    found = groups(eo)
    installed = sum(g.watts for g in found) / 1000
    design = sum(g.watts * g.demand for g in found) / 1000
    at_once = round(design, 2) * float(inp.get("together", 1))
    volts, phases = float(inp.get("volts", 230)), int(inp.get("phases", 1))
    per_phase = at_once * 1000 / volts / (phases if phases > 1 else 1)
    return {
        "installed_kw": round(installed, 2),
        "design_kw": round(design, 2),
        "at_once_kw": round(at_once, 2),
        "amps": float(round(per_phase)),
        "phases": float(phases),
        "volts": volts,
    }


def feeder_m(eo: Electrics) -> int | None:
    """Metres of the line from the plot's main cabinet to the house panel, by the ceiling."""
    found = eo.points
    panel = next((p for p in found if p.kind == "panel"), None)
    start = next((p for p in found if p.key == "panel_input"), None)
    if panel is None or start is None:
        return None
    run = eo.house.apart(panel.x, panel.z, start.x, start.z)
    ceiling = _ceiling_m(eo.house)
    drops = eo.house.drop(panel, ceiling) + eo.house.drop(start, ceiling)
    return math.ceil((run + drops) * (1 + float(rules_of(eo)["cable_reserve"])))


def clear(pascal: PascalMcp, scene_id: str) -> int:
    """Take every point out of the model: sockets, switches, outlets, panels and lamps.

    For a draft nobody has worked with yet: a point a person moved goes too.
    """
    pascal.call("load_scene", {"id": scene_id})
    old = [p.node_id for p in points(pascal.call("get_scene", {}))]
    if old:
        pascal.call("apply_patch", {"patches": [{"op": "delete", "id": i} for i in old]})
    return len(old)


def light_keys(eo: Electrics) -> list[tuple[str, str, list[Point], list[Point]]]:
    """The light as a person turns it on: room, key, its lamps, the switches that have it.

    Room by room, general light first. A light on a facade is on the key of that name of
    any room: the switch stands inside, at the door.
    """
    found = eo.points
    switches = [(p, *controls(p)) for p in found if p.kind == "switch"]
    out: dict[tuple[str, str], list[Point]] = {}
    for p in sorted(found, key=lambda p: p.side != CEILING):
        if p.switch and p.kind != "switch":
            out.setdefault((p.room, p.switch), []).append(p)
    order = [*eo.house.zones, OUTSIDE]
    return [
        (
            room,
            key,
            lamps,
            [s for s, lit, keys in switches if key in keys and room in {lit, OUTSIDE}],
        )
        for (room, key), lamps in sorted(out.items(), key=lambda kv: order.index(kv[0][0]))
    ]


def materials(eo: Electrics, whole: bool = False) -> list[tuple[str, str, float]]:
    """What to buy for the points and lines: name, unit, quantity.

    `whole` keeps what the rules' purchase rows buy in another form (`wiring.apart`).
    """
    items = object_library.library()
    count: dict[tuple[str, str], float] = {}

    def add(name: str, unit: str, n: float) -> None:
        count[(name, unit)] = count.get((name, unit), 0) + n

    for p in eo.points:
        if p.key not in items:
            add("Светильник потолочный", "шт", 1)
            continue
        item = items[p.key]
        metres = math.ceil(p.length / 100) / 10
        add(item["name"], "м" if p.length else "шт", metres if p.length else 1)
        for more in item.get("extra", []):
            add(more["name"], more["unit"], more.get("each") or math.ceil(more["per_m"] * metres))
        if p.room == OUTSIDE:
            continue  # on a facade the devices are surface-mounted
        if p.kind in {"socket", "socket_wet"}:
            add("Подрозетник Ø68", "шт", int(item["params"].get("gangs", 1)))
        elif p.kind == "switch":
            # Deep, so that a relay fits behind the keys.
            add("Подрозетник Ø68 глубокий 60 мм", "шт", 1)
    lines = groups(eo)
    r = rules_of(eo)
    for run in light_runs(eo):
        if run.cable != r["groups"][run.line]["cable"]:  # not the line's own: counted apart
            add(f"Кабель {run.cable}", "м", run.metres)
    for run in own_runs(eo):
        add(f"Кабель {run.cable}", "м", run.metres)
    for g in lines:
        add(f"Кабель {g.cable}", "м", g.cable_m)
        if g.rcd.startswith("Дифавтомат"):
            add(g.rcd, "шт", 1)
        elif g.breaker != "—":
            add(f"Автомат {g.breaker} 1P", "шт", 1)
    # One two-pole residual-current device feeds the lines of its kind on one phase.
    for rcd, _phase in {(g.rcd, g.phase) for g in lines if g.rcd.startswith("УЗО")}:
        add(rcd, "шт", 1)
    if not whole:
        # What the purchase rows of the rules buy instead: the panels, the keys, the supplies.
        apart = tuple((r.get("wiring") or {}).get("apart", []))
        count = {k: n for k, n in count.items() if not (apart and k[0].startswith(apart))}
    return [(name, unit, n) for (name, unit), n in sorted(count.items())]


def remarks(eo: Electrics) -> list[str]:
    """What a person should look at in the points before the fitters start: rooms short of
    sockets by the norm, light nobody can turn on, a street door without a switch beside
    it, consumers that have no point yet."""
    house, r = eo.house, rules_of(eo)
    c = r.get("checks") or {}
    own = set((r.get("light") or {}).get("own_switch", []))
    found = eo.points
    switches = [p for p in found if p.kind == "switch"]
    lit_by = [controls(p) for p in switches]
    out: list[str] = []
    for room in house.zones:
        mine = [p for p in found if p.room == room]
        places = sum(_for_the_room(p) for p in mine)
        west, east, north, south = house.rect(room)
        need = 0
        if room in c.get("perimeter_rooms", []):
            per = float(c["socket_per_m2"])
            need = math.ceil((east - west) * (south - north) / per - 1e-9)
            rule = f"по норме «одна на каждые {per:g} м²»"
        elif room in c.get("kitchens", []):
            need, rule = int(c["kitchen_min"]), "на кухне не меньше"
        if places < need:
            out.append(f"{room}: мест с розетками {places}, {rule} нужно {need}.")
        lamps = [p for p in mine if p.kind == "light"]
        eye = any(p.kind == "sensor" for p in mine)
        if not lamps:
            out.append(f"{room}: нет светильника.")
        elif not eye and not any(
            lit == room or (p.room == room and not p.note)
            for p, (lit, _keys) in zip(switches, lit_by, strict=True)
        ):
            out.append(f"{room}: у света нет выключателя.")
        for name in dict.fromkeys(p.switch for p in mine if p.switch and p.kind != "switch"):
            keyed = any(lit == room and name in keys for lit, keys in lit_by)
            if name not in own and not eye and not keyed and any(keys for _lit, keys in lit_by):
                out.append(f"{room}: у группы света «{name}» нет клавиши.")
        reach = float(c.get("street_switch_within_m", 0))
        for _width, x, z, _runs, other in house.doors(room) if lamps and reach else []:
            near = any(
                p.room in {room, OUTSIDE} and math.dist((p.x, p.z), (x, z)) <= reach
                for p in switches
            )
            if other is None and not near:
                out.append(f"{room}: у двери с улицы нет выключателя.")
    for want in c.get("expected", []):
        text = str(want["note"]).lower()
        if want["room"] in house.zones and not any(
            p.room == want["room"] and text in p.note.lower() for p in found
        ):
            out.append(f"{want['room']}: нет точки «{want['note']}».")
    had = controller(eo)
    if had and had["relays"] > had["relays_of"]:
        out.append(f"Контроллер света: реле нужно {had['relays']}, есть {had['relays_of']}.")
    if had and had["inputs"] > had["inputs_of"]:
        out.append(f"Контроллер света: клавиш {had['inputs']}, входов {had['inputs_of']}.")
    return out


@dataclass(frozen=True)
class Buy:
    """A line of the purchase: a material of the table, or a row of the rules' `purchase`."""

    lot: str  # when it is bought: the name of a lot of the rules; none named: empty
    name: str
    unit: str
    quantity: float
    price: float | None  # nobody named a price
    note: str = ""
    later: bool = False  # of a lot that is named and not counted into the sum


def _amount(eo: Electrics, want: Any, listed: dict[str, float]) -> float:
    """The quantity of a purchase row: a number, or what the table gives.

    `{"of": material, "per": 305, "reserve": 0.05}`: whole packs for that much of the
    material; `{"feeder": 1}`: metres of the line between the cabinets; `{"count": {…}}`:
    the points whose `kind`, `key`, `line` are those and whose note starts with `note`.
    """
    if not isinstance(want, dict):
        return float(want)
    if "of" in want:
        n = listed.get(str(want["of"]), 0) * (1 + float(want.get("reserve", 0)))
        return float(math.ceil(n / float(want.get("per", 1)) - 1e-9))
    if "feeder" in want:
        return float(want["feeder"]) * (feeder_m(eo) or 0)
    return float(len(_asked(eo, dict(want.get("count") or {}))))


def purchase(eo: Electrics, prices: dict[str, Any]) -> list[Buy]:
    """What to buy for the section, priced and by lots: the materials of the table, then
    the rows of the rules' `purchase` (what a table cannot count, or buys in another form).

    The rules' `lots` say when a thing is bought: a material goes to the first lot one of
    whose `starts` begins its name, else to the lot marked `rest`; a row names its lot by
    number. A lot marked `later` is listed and never summed. A material a row buys by the
    pack (`of`) is left to that row.
    """
    r = rules_of(eo)
    lots = r.get("lots") or []
    rest = next((str(x["name"]) for x in lots if x.get("rest")), "")

    def lot_of(name: str) -> str:
        return next(
            (str(x["name"]) for x in lots if name.startswith(tuple(x.get("starts", ())))), rest
        )

    def price(name: str) -> float | None:
        return float(prices[name]) if name in prices else None

    rows = r.get("purchase", [])
    # A material a row buys by the pack is that row's: it is not priced by the metre too.
    packed = {
        str(q["of"]) for row in rows if isinstance(q := row.get("quantity"), dict) and "of" in q
    }
    out = [
        Buy(lot_of(name), name, unit, n, price(name), "Ведомость ЭО-5")
        for name, unit, n in materials(eo)
        if n and name not in packed
    ]
    listed = {name: n for name, _unit, n in materials(eo, whole=True)}
    for row in rows:
        lot = lots[int(row["lot"]) - 1] if row.get("lot") and lots else {}
        cost = row.get("price")
        out.append(
            Buy(
                str(lot.get("name", "")),
                str(row["name"]),
                str(row.get("unit", "шт")),
                _amount(eo, row.get("quantity", 1), listed),
                None if cost is None else float(cost),
                str(row.get("note", "")),
                bool(lot.get("later")),
            )
        )
    order = {str(x["name"]): k for k, x in enumerate(lots)}
    return sorted(out, key=lambda b: order.get(b.lot, len(order)))
