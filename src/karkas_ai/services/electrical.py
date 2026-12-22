"""Electrics of the house from its 3D model: points, groups, cable, for the fitter's sheets.

The points (sockets, switches, lamps, cable outlets, the panel) are objects on the walls and
ceilings of the model: a person moves one in the editor and every number here follows. A
first draft is proposed by rules (``pascal_objects/electrical_rules.json``) from the
furniture and the doors; nothing else about the house is written in code. The electrical
engineer checks the powers, sections and protection: they are typical values.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, replace
from typing import Any

from karkas_ai.services import object_library
from karkas_ai.services.pascal_house import inside
from karkas_ai.services.pascal_mcp import PascalMcp
from karkas_ai.services.room_layout import clear_rect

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


class ElectricalError(ValueError):
    """The point cannot stand there; the text is for the person who asked."""


@dataclass(frozen=True)
class Point:
    """A point as the fitter measures it: room, wall, distance from its corner, height."""

    room: str
    key: str
    side: str  # север / юг / запад / восток, «потолок» for a lamp
    along: int  # mm from the room's west (north) corner along the wall
    height: int  # mm from the clean floor to the bottom of the device
    group: str
    note: str = ""
    node_id: str = ""
    x: float = 0.0  # plan position in the model, m
    z: float = 0.0
    number: int = 0

    @property
    def kind(self) -> str:
        if self.side == "потолок":
            return "light"
        return str(object_library.library().get(self.key, {}).get("kind", "outlet"))


def rules() -> dict[str, Any]:
    path = object_library.LIBRARY_DIR / "electrical_rules.json"
    return dict(json.loads(path.read_text(encoding="utf-8")))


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

    def rect(self, room: str) -> tuple[float, float, float, float]:
        if room not in self.rects:
            raise ElectricalError(f"Нет такой комнаты: «{room}».")
        return self.rects[room]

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

    def doors(self, room: str) -> list[tuple[float, float, float, bool, str | None]]:
        """The doors of the room: width, middle (x, z), whether its wall runs north-south,
        and the room behind it (none: the street)."""
        out = []
        for w in self.walls:
            (x0, z0), (x1, z1) = w["start"], w["end"]
            length = math.dist((x0, z0), (x1, z1)) or 1.0
            for o in self.openings(w["id"]):
                if o["type"] != "door":
                    continue
                t = o["position"][0] / length
                x, z = x0 + (x1 - x0) * t, z0 + (z1 - z0) * t
                nx, nz = -(z1 - z0) / length, (x1 - x0) / length
                reach = float(w.get("thickness") or 0) / 2 + 0.15
                sides = [
                    next(
                        (n for n, zn in self.zones.items() if inside((px, pz), zn["polygon"])),
                        None,
                    )
                    for px, pz in (
                        (x + nx * reach, z + nz * reach),
                        (x - nx * reach, z - nz * reach),
                    )
                ]
                if room in sides:
                    other = sides[1] if sides[0] == room else sides[0]
                    out.append((float(o["width"]), x, z, abs(nx) > 0.5, other))
        return out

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


def _half_width(key: str) -> float:
    params = object_library.library()[key]["params"]
    return float(params.get("width", 0.071 * params.get("gangs", 1) + 0.01)) / 2


def draft(scene: dict[str, Any]) -> tuple[list[Point], list[str]]:
    """Points proposed by the rules, and what the rules could not place."""
    house, r = House(scene), rules()
    names = {v["name"]: k for k, v in object_library.library().items()}
    out: list[Point] = []
    missed: list[str] = []

    def add(room: str, rule: dict[str, Any], side: str, along: float) -> None:
        key, height = rule["key"], rule["height"] / 1000
        try:
            place = house.free(room, side, along, height, _half_width(key))
        except ElectricalError as exc:
            missed.append(f"{object_library.library()[key]['name']}: {exc}")
            return
        group = rule.get("group") or r["room_group"].get(room, "living")
        new = Point(
            room, key, side, round(place * 1000), rule["height"], group, rule.get("note", "")
        )
        # An opening can push two wanted places to the same free one.
        if not any(
            (p.room, p.side, p.key, p.height) == (room, side, key, new.height)
            and abs(p.along - new.along) < SAME_M * 1000
            for p in out
        ):
            out.append(new)

    for rule in r["fixed"]:
        if rule["room"] in house.zones:
            add(rule["room"], rule, rule["side"], rule["along"] / 1000)
    for node in house.nodes.values():
        key = names.get(str(node.get("name")))
        if node.get("type") != "item" or key not in r["by_piece"]:
            continue
        x, _, z = node["position"]
        room = next((n for n, zn in house.zones.items() if inside((x, z), zn["polygon"])), None)
        if room is None:
            continue
        turn = round(math.degrees(float((node.get("rotation") or [0, 0, 0])[1]))) % 360
        if turn not in _BACK:
            continue
        west, _, north, _ = house.rect(room)
        middle = (z - north) if turn in {90, 270} else (x - west)
        width = float(node["asset"]["dimensions"][0])
        for rule in r["by_piece"][key]:
            shift = rule.get("along", 0) * width + rule.get("offset", 0) / 1000
            add(room, rule, _BACK[turn], middle + _AXIS[turn] * shift)
    for room in (r.get("checks") or {}).get("perimeter_rooms", []) if "by_perimeter" in r else []:
        if room in house.zones:
            out += _fill(house, r, room, [p for p in out if p.room == room])
    for side_point in _switches(house, r):
        out.append(side_point)
    return out, missed


def _fill(house: House, r: dict[str, Any], room: str, there: list[Point]) -> list[Point]:
    """Sockets that bring a living room up to the rule «one per so many metres of its walls»:
    each stands where the free wall is farthest from the sockets already proposed."""
    rule, c = r["by_perimeter"], r["checks"]
    west, east, north, south = house.rect(room)
    step = float(c["socket_per_perimeter_m"])
    need = math.ceil(2 * ((east - west) + (south - north)) / step - 1e-9)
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
    taken = [
        house.face(room, p.side, p.along / 1000)
        for p in there
        if p.key.startswith("socket") and p.side != "потолок"
    ]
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


def _switches(house: House, r: dict[str, Any]) -> list[Point]:
    """One switch per lit room, beside its door; for wet rooms on the outer side of the wall."""
    by = r["by_door"]
    lamps: dict[str, int] = {}
    for p in points({"nodes": house.nodes}):
        if p.kind == "light":
            lamps[p.room] = lamps.get(p.room, 0) + 1
    out = []
    for room, count in lamps.items():
        polygon = house.zones[room]["polygon"]
        doors = house.doors(room)
        if not doors or not polygon:
            continue
        # The way in: a door from another room before one to the street or to a wet room.
        doors.sort(key=lambda d: (d[4] is None, d[4] in by["outside_for"], d[0]))
        width, x, z, along_z, other = doors[0]
        at = other if room in by["outside_for"] and other else room
        west, east, north, south = house.rect(at)
        if along_z:
            side = "запад" if abs(x - west) < abs(x - east) else "восток"
            middle = z - north
        else:
            side = "север" if abs(z - north) < abs(z - south) else "юг"
            middle = x - west
        height = by["switch_height"]
        try:
            place = house.free(
                at,
                side,
                middle + width / 2 + by["from_edge"] / 1000 + 0.04,
                height / 1000,
                0.041,
            )
        except ElectricalError:
            continue
        note = f"Свет: {room}"
        key = f"switch_{min(count, 3)}"
        out.append(Point(at, key, side, round(place * 1000), height, "light", note))
        # Whoever comes in from the street finds a switch at that door too.
        for width, x, z, along_z, other in doors[1:] if by.get("street_too") else []:
            if other is not None:
                continue
            west, east, north, south = house.rect(room)
            if along_z:
                side, middle = ("запад" if abs(x - west) < abs(x - east) else "восток"), z - north
            else:
                side, middle = ("север" if abs(z - north) < abs(z - south) else "юг"), x - west
            try:
                place = house.free(
                    room,
                    side,
                    middle + width / 2 + by["from_edge"] / 1000 + 0.04,
                    height / 1000,
                    0.041,
                )
            except ElectricalError:
                continue
            out.append(Point(room, key, side, round(place * 1000), height, "light", note))
    return out


def points(scene: dict[str, Any]) -> list[Point]:
    """The points standing in the model now, numbered room by room."""
    house, r = House(scene), rules()
    names = {v["name"]: k for k, v in object_library.library().items() if v.get("trade") == TRADE}
    found: list[Point] = []
    for i, n in house.nodes.items():
        if n.get("type") != "item":
            continue
        parent = house.nodes.get(n.get("parentId") or "", {})
        mark = (n.get("metadata") or {}).get("karkas") or {}
        if parent.get("type") == "ceiling" and (n.get("asset") or {}).get("category") == "light":
            x, _, z = n["position"]
            room = next((k for k, zn in house.zones.items() if inside((x, z), zn["polygon"])), None)
            if room is None:
                continue
            west, _, north, _ = house.rect(room)
            note = f"от северной стены {round((z - north) * 1000)}"
            found.append(
                Point(room, "light", "потолок", round((x - west) * 1000), 0, "light", note, i, x, z)
            )
            continue
        key = mark.get("key") or names.get(str(n.get("name")))
        if key is None or parent.get("type") != "wall":
            continue
        (x0, z0), (x1, z1) = parent["start"], parent["end"]
        length = math.dist((x0, z0), (x1, z1)) or 1.0
        t = n["position"][0] / length
        sign = -1 if n.get("side") == "back" else 1
        nx, nz = -(z1 - z0) / length * sign, (x1 - x0) / length * sign
        half = float(parent.get("thickness") or 0) / 2
        x, z = x0 + (x1 - x0) * t + nx * half, z0 + (z1 - z0) * t + nz * half
        inner = (x + nx * 0.1, z + nz * 0.1)
        room = next((k for k, zn in house.zones.items() if inside(inner, zn["polygon"])), None)
        if room is None:
            continue
        west, _, north, _ = house.rect(room)
        if abs(nx) > 0.5:
            side, along = ("запад" if nx > 0 else "восток"), z - north
        else:
            side, along = ("север" if nz > 0 else "юг"), x - west
        found.append(
            Point(
                room,
                key,
                side,
                round(along * 1000),
                round(n["position"][1] * 1000),
                mark.get("group") or r["room_group"].get(room, "living"),
                mark.get("note", ""),
                i,
                x,
                z,
            )
        )
    order = {name: k for k, name in enumerate(house.zones)}
    sides = ["север", "восток", "юг", "запад", "потолок"]
    found.sort(key=lambda p: (order[p.room], sides.index(p.side), p.along, p.height))
    return [replace(p, number=k) for k, p in enumerate(found, 1)]


def place(pascal: PascalMcp, scene_id: str, new: list[Point]) -> int:
    """Stand the points on their walls; every place is found before the first is placed."""
    pascal.call("load_scene", {"id": scene_id})
    house = House(pascal.call("get_scene", {}))
    items = object_library.library()
    calls = []
    for p in new:
        x, z = house.face(p.room, p.side, p.along / 1000)
        wall, t = house.wall_at(x, z)
        (x0, z0), (x1, z1) = wall["start"], wall["end"]
        length = math.dist((x0, z0), (x1, z1))
        west, east, north, south = house.rect(p.room)
        to_room = ((west + east) / 2 - x, (north + south) / 2 - z)
        front = -(z1 - z0) / length * to_room[0] + (x1 - x0) / length * to_room[1] > 0
        calls.append((p, wall["id"], round(t, 4), "front" if front else "back"))
    object_library.brief(pascal, [items[p.key]["name"] for p in new])
    marks = []
    for p, wall_id, t, side in calls:
        item = items[p.key]
        node_id = object_library.add(
            pascal, p.key, wall_id, [t, p.height / 1000, 0.0], side=side, size=item["params"]
        )
        mark = {"trade": TRADE, "key": p.key, "group": p.group, "note": p.note}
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


def groups(scene: dict[str, Any]) -> list[Group]:
    """The panel's lines: what each feeds, its cable by the walls and ceiling, its phase."""
    house, r = House(scene), rules()
    ceiling = max((float(z.get("ceilingHeight") or 2.7) for z in house.zones.values()), default=2.7)
    all_points = points(scene)
    panel = next((p for p in all_points if p.kind == "panel"), None)
    out: list[Group] = []
    load = {f"L{k}": 0 for k in range(1, int(r.get("input", {}).get("phases", 3)) + 1)}
    rows = []
    for key, spec in r["groups"].items():
        mine = [p for p in all_points if p.group == key and p.kind not in BOXES]
        if not mine:
            continue
        lamps = sum(p.kind in {"light", "outlet"} for p in mine)
        watts = int(spec.get("watts", spec.get("watts_each", 0) * lamps))
        rows.append((key, spec, mine, watts))
    for key, spec, mine, watts in sorted(rows, key=lambda x: -x[3]):
        length = 0.0
        if panel is not None:
            at, here = [panel.x, panel.z], ceiling - panel.height / 1000
            left = list(mine)
            while left:
                nxt = min(left, key=lambda p: abs(p.x - at[0]) + abs(p.z - at[1]))
                drop = 0.0 if nxt.kind == "light" else ceiling - nxt.height / 1000
                length += here + abs(nxt.x - at[0]) + abs(nxt.z - at[1]) + drop
                at, here = [nxt.x, nxt.z], drop
                left.remove(nxt)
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
                math.ceil(length * (1 + r["cable_reserve"])),
                phase,
                bool(spec.get("red_zone")),
            )
        )
    keys = list(r["groups"])
    return sorted(out, key=lambda g: keys.index(g.key))


def feeder_m(scene: dict[str, Any]) -> int | None:
    """Metres of the line from the plot's main cabinet to the house panel, by the ceiling."""
    found = points(scene)
    panel = next((p for p in found if p.kind == "panel"), None)
    start = next((p for p in found if p.key == "panel_input"), None)
    if panel is None or start is None:
        return None
    zones = House(scene).zones.values()
    ceiling = max((float(z.get("ceilingHeight") or 2.7) for z in zones), default=2.7)
    run = abs(panel.x - start.x) + abs(panel.z - start.z)
    drops = 2 * ceiling - (panel.height + start.height) / 1000
    return math.ceil((run + drops) * (1 + float(rules()["cable_reserve"])))


def clear(pascal: PascalMcp, scene_id: str) -> int:
    """Take every socket, switch, outlet and panel out of the model; the lamps stay.

    For a draft nobody has worked with yet: a point a person moved goes too.
    """
    pascal.call("load_scene", {"id": scene_id})
    old = [p.node_id for p in points(pascal.call("get_scene", {})) if p.kind != "light"]
    if old:
        pascal.call("apply_patch", {"patches": [{"op": "delete", "id": i} for i in old]})
    return len(old)


def materials(scene: dict[str, Any]) -> list[tuple[str, str, float]]:
    """What to buy for the points and lines: name, unit, quantity."""
    items = object_library.library()
    count: dict[tuple[str, str], float] = {}

    def add(name: str, unit: str, n: float) -> None:
        count[(name, unit)] = count.get((name, unit), 0) + n

    for p in points(scene):
        if p.kind == "light":
            add("Светильник потолочный", "шт", 1)
            continue
        item = items[p.key]
        add(item["name"], "шт", 1)
        if p.kind in {"socket", "socket_wet", "switch"}:
            add("Подрозетник Ø68", "шт", int(item["params"].get("gangs", 1)))
    lines = groups(scene)
    for g in lines:
        add(f"Кабель {g.cable}", "м", g.cable_m)
        if g.rcd.startswith("Дифавтомат"):
            add(g.rcd, "шт", 1)
        elif g.breaker != "—":
            add(f"Автомат {g.breaker} 1P", "шт", 1)
    # One two-pole residual-current device feeds the lines of its kind on one phase.
    for rcd, _phase in {(g.rcd, g.phase) for g in lines if g.rcd.startswith("УЗО")}:
        add(rcd, "шт", 1)
    return [(name, unit, n) for (name, unit), n in sorted(count.items())]


def remarks(scene: dict[str, Any]) -> list[str]:
    """What a person should look at in the points before the fitters start: rooms short of
    sockets by the usual rule, light without a switch, a street door without one beside it,
    consumers of the earlier design that have no point yet."""
    house, r = House(scene), rules()
    c = r.get("checks") or {}
    found = points(scene)
    out: list[str] = []
    for room in house.zones:
        mine = [p for p in found if p.room == room]
        places = sum(p.kind in {"socket", "socket_wet"} for p in mine)
        west, east, north, south = house.rect(room)
        need = 0
        if room in c.get("perimeter_rooms", []):
            step = float(c["socket_per_perimeter_m"])
            need = math.ceil(2 * ((east - west) + (south - north)) / step - 1e-9)
            rule = f"одна на каждые {step:g} м периметра"
        elif room in c.get("kitchens", []):
            need, rule = int(c["kitchen_min"]), "на кухне не меньше"
        if places < need:
            out.append(f"{room}: мест с розетками {places}, по правилу «{rule}» нужно {need}.")
        lit = any(p.kind == "light" for p in mine)
        switches = [p for p in found if p.kind == "switch"]
        if not lit:
            out.append(f"{room}: нет светильника.")
        elif not any(
            p.note == f"Свет: {room}" or (p.room == room and not p.note) for p in switches
        ):
            out.append(f"{room}: у света нет выключателя.")
        reach = float(c.get("street_switch_within_m", 0))
        for _width, x, z, _along_z, other in house.doors(room) if lit and reach else []:
            near = any(p.room == room and math.dist((p.x, p.z), (x, z)) <= reach for p in switches)
            if other is None and not near:
                out.append(f"{room}: у двери с улицы нет выключателя.")
    for want in c.get("expected", []):
        text = str(want["note"]).lower()
        if want["room"] in house.zones and not any(
            p.room == want["room"] and text in p.note.lower() for p in found
        ):
            out.append(f"{want['room']}: нет точки «{want['note']}».")
    return out
