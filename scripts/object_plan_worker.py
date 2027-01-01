"""The plan of an object read from its bodies: rooms, walls and the openings in them.

    <cad python> object_plan_worker.py <object.ifc> <out.json>

Used by `object_takeoff_worker.py` in the same pass (CAD runtime Python). An editor's export
carries neither rooms nor openings, the bodies are always there, so everything is measured:

- the walls and what closes their openings, cut 1200 mm above the floor, enclose the rooms;
- a room is the largest rectangle that fits between its walls, and what is left of an
  L-shaped one is a room of its own: a point of a section is tied to a wall and a corner;
- a wall is what stands behind a side of a room, a line through every room it bounds;
- an opening is where the wall's own body is absent, seen from its face: a door, a window
  or a plain way through, named by the thing that stands in it.

The result has the shape of the plan of the house (`services/base_plan.py`): millimetres,
the file's own frame, heights from the object's own floor.
"""

import json
import sys
from statistics import median

import numpy as np
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union
from shapely.prepared import prep

WALLS = ("IfcWall", "IfcColumn")
OPENERS = ("IfcDoor", "IfcWindow", "IfcCurtainWall", "IfcPlate")
LININGS = ("IfcCovering",)
CUT = 1200.0  # above the floor, mm
CLOSE = 50.0  # a gap narrower than twice this is no way through
ROOM_M2 = 1.0  # a smaller rectangle is a niche, not a room
ROOM_SIDE = 700.0
SPARE = 0.03  # this share of a room's rectangle may be a column or a screen standing in it
ACROSS = 0.6  # ...none of them longer than this share of the room's side
EDGE = 0.85  # ...and this much of every side of the rectangle is free
LOW = 300.0  # the walls are also cut here, under the sills: a window's niche is not the room
RUN = 400.0  # a shorter stretch of another thickness is a column at the wall, not a wall
REACH = 900.0  # a wall is looked for this far behind a side of a room
STEP = 50.0  # along a side, between two looks behind it
SAME = 25.0  # two faces closer than this are one face
OPENING = 350.0  # a smaller hole in a wall is not an opening
HEAD = 2300.0  # what starts higher above the floor stands over the storey, not in it
ABOVE_DOORS = 2100.0  # a gap that starts higher is the top of a lower wall
THIN = 60.0  # a "wall" thinner than this is glass
STOREY = 2000.0  # two floors closer than this are one storey with a step
WALK = 1800  # a passage is at least this high from the floor; a lower hole is not a way


def _polys(shape) -> list[Polygon]:
    if shape.is_empty:
        return []
    if shape.geom_type == "Polygon":
        return [shape]
    return [g for g in getattr(shape, "geoms", []) if g.geom_type == "Polygon"]


def _snap(values: list[float], tol: float = 3.0) -> list[float]:
    out: list[float] = []
    for v in sorted(values):
        if not out or v - out[-1] > tol:
            out.append(round(v))
    return out


def _slight(free: np.ndarray, dx: np.ndarray, dy: np.ndarray) -> bool:
    """Whether what stands inside a rectangle is slight: a column, a screen, not a wall."""
    width, height = float(dx.sum()), float(dy.sum())
    for row, along, whole in ((free[0], dy, height), (free[-1], dy, height),
                              (free[:, 0], dx, width), (free[:, -1], dx, width)):  # fmt: skip
        if float(along[row].sum()) < EDGE * whole:  # a side of the room lies on a wall, not in it
            return False
    left = ~free
    while left.any():
        i, j = (int(v) for v in np.argwhere(left)[0])
        stack, cols, rows = [(i, j)], set(), set()
        left[i, j] = False
        while stack:
            a, b = stack.pop()
            cols.add(a)
            rows.add(b)
            for c, d in ((a + 1, b), (a - 1, b), (a, b + 1), (a, b - 1)):
                if 0 <= c < left.shape[0] and 0 <= d < left.shape[1] and left[c, d]:
                    left[c, d] = False
                    stack.append((c, d))
        if sum(dx[c] for c in cols) > ACROSS * width or sum(dy[r] for r in rows) > ACROSS * height:
            return False
    return True


def rectangles(
    cell: Polygon, side: float = ROOM_SIDE, least: float = ROOM_M2 * 1e6, spare: float = SPARE
) -> list[tuple[float, float, float, float]]:
    """The room between the walls as rectangles, the largest first.

    A rectangle may hold a little that is not room: a column in a corner or a short screen
    does not make the room smaller, a wall does.
    """
    rings = [cell.exterior, *cell.interiors]
    xs = _snap([x for r in rings for x, _ in r.coords])
    ys = _snap([y for r in rings for _, y in r.coords])
    if len(xs) < 2 or len(ys) < 2:
        return []
    within = prep(cell.buffer(2.0))
    free = np.array(
        [
            [
                within.contains(Point((xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2))
                for j in range(len(ys) - 1)
            ]
            for i in range(len(xs) - 1)
        ]
    )
    dx, dy = np.diff(xs), np.diff(ys)
    out = []
    while True:
        room = np.zeros((len(xs), len(ys)))
        room[1:, 1:] = np.cumsum(np.cumsum(np.where(free, np.outer(dx, dy), 0.0), axis=0), axis=1)
        best = None
        for i0 in range(len(dx)):
            for i1 in range(i0, len(dx)):
                width = xs[i1 + 1] - xs[i0]
                if width < side:
                    continue
                for j0 in range(len(dy)):
                    for j1 in range(j0, len(dy)):
                        height = ys[j1 + 1] - ys[j0]
                        whole = width * height
                        if height < side or (best is not None and whole <= best[0]):
                            continue
                        got = (
                            room[i1 + 1, j1 + 1]
                            - room[i0, j1 + 1]
                            - room[i1 + 1, j0]
                            + room[i0, j0]
                        )
                        if got >= (1 - spare) * whole - 1.0 and _slight(
                            free[i0 : i1 + 1, j0 : j1 + 1], dx[i0 : i1 + 1], dy[j0 : j1 + 1]
                        ):
                            best = (whole, i0, i1, j0, j1)
        if best is None or best[0] < least:
            return out
        _, i0, i1, j0, j1 = best
        out.append((xs[i0], ys[j0], xs[i1 + 1], ys[j1 + 1]))
        free[i0 : i1 + 1, j0 : j1 + 1] = False


def _behind(solid, at: tuple[float, float], axis: int, way: int) -> float:
    """How thick the solid standing right behind a side is at one place, mm; 0: none."""
    far = list(at)
    far[axis] += way * REACH
    near = list(at)
    near[axis] -= way * 5.0
    hit = LineString([near, far]).intersection(solid)
    if hit.is_empty:
        return 0.0
    for part in getattr(hit, "geoms", [hit]):
        if part.geom_type != "LineString":
            continue
        ends = part.coords[:: len(part.coords) - 1]
        a, b = sorted((c[axis] - at[axis]) * way for c in ends)  # how far ahead, mm
        if a <= SAME and b > 0:
            return b
    return 0.0


def _thick(solid, looks, axis: int, at: float, way: int) -> list[float]:
    """The solid behind a side of a room, looked at every step along it."""
    return [_behind(solid, (a, at) if axis == 0 else (at, a), 1 - axis, way) for a in looks]


def _stretches(values: list[float]) -> list[tuple[int, int, float]]:
    """Runs of one thickness along a side: (first look, last look, thickness)."""
    out: list[tuple[int, int, float]] = []
    start = 0
    for i in range(1, len(values) + 1):
        if i == len(values) or abs(values[i] - values[start]) > SAME:
            out.append((start, i - 1, median(values[start:i])))
            start = i
    return out


def _sides(rect: tuple[float, float, float, float]) -> list[tuple[int, float, int, float, float]]:
    """(the axis the wall runs along, the side's place across, the way out, from, to)."""
    x0, y0, x1, y1 = rect
    return [(0, y0, -1, x0, x1), (0, y1, 1, x0, x1), (1, x0, -1, y0, y1), (1, x1, 1, y0, y1)]


def _band(axis: int, lo: float, hi: float, a0: float, a1: float) -> Polygon:
    return box(a0, lo, a1, hi) if axis == 0 else box(lo, a0, hi, a1)


def _span(shape, axis: int) -> list[tuple[float, float]]:
    """What a flat shape covers along an axis, as merged stretches."""
    spans = sorted((p.bounds[axis], p.bounds[axis + 2]) for p in _polys(shape))
    out: list[list[float]] = []
    for a, b in spans:
        if out and a <= out[-1][1] + 150.0:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def plan(bodies: list[tuple], floor: float, cut, shadow) -> dict:
    """`bodies`: (name, type, group, vertices, triangles); `cut`, `shadow`: the worker's own."""
    level = floor + CUT
    among_walls = {g for _, t, g, _, _ in bodies if t.startswith(WALLS)}

    def stands(kind: str, group: str) -> bool:
        return kind.startswith(WALLS) or (
            kind == "IfcBuildingElementProxy" and group in among_walls
        )

    wall_cuts, low_cuts, lining_cuts, opener_shadows, wall_shadows = [], [], [], [], []
    openers: list[tuple[str, str, Polygon]] = []
    for name, kind, group, verts, faces in bodies:
        low, high = float(verts[:, 2].min()), float(verts[:, 2].max())
        crosses = low < level < high
        under = low < floor + LOW < high
        if stands(kind, group):
            if crosses:
                wall_cuts.append(cut(verts, faces, level))
            if under:
                low_cuts.append(cut(verts, faces, floor + LOW))
            if high > floor + 300.0 and low < floor + HEAD:
                wall_shadows.append(shadow(verts, faces))
        elif kind.startswith(LININGS) and (crosses or under):
            lining_cuts += [cut(verts, faces, z) for z in (level, floor + LOW) if low < z < high]
        elif kind.startswith(OPENERS) and high > floor + 300.0 and low < floor + HEAD:
            ground = shadow(verts, faces)
            opener_shadows.append(ground)
            x0, y0, x1, y1 = ground.bounds
            wide = (x1 - x0) * (
                y1 - y0
            )  # one thing in one opening is small, all the frames are not
            door = "door" if kind.startswith("IfcDoor") else "window"
            openers.append((name, door, ground, wide, (x1 - x0, y1 - y0), low, high))
    bare = unary_union(wall_cuts) if wall_cuts else Polygon()
    if bare.is_empty:
        return {"rooms": [], "walls": [], "wall_section": [], "note": "В файле нет стен."}
    solid = unary_union([bare, *low_cuts, *lining_cuts])
    solid = solid.buffer(1.0, join_style=2).buffer(-1.0, join_style=2)
    filled = unary_union([solid, *opener_shadows])
    # joined as a round brush joins: two frames that meet corner to corner leave no way through
    joined = filled.buffer(CLOSE).buffer(-CLOSE)
    closed = unary_union([filled.buffer(CLOSE, join_style=2).buffer(-CLOSE, join_style=2), joined])
    bridges = unary_union([*opener_shadows, *wall_shadows])

    # --- rooms
    # the round brush also rounds the corners of a room: its true corners are taken back
    # from the bodies themselves, a little way around the rounded cell
    cells = []
    for part in _polys(joined):
        for ring in part.interiors:
            if Polygon(ring).area < ROOM_M2 * 1e6:
                continue
            true = Polygon(ring).buffer(1.5 * CLOSE, join_style=2).difference(filled)
            cells.append(max(_polys(true), key=lambda piece: piece.area))
    found = [(rect, n) for n, cell in enumerate(cells) for rect in rectangles(cell)]
    found.sort(key=lambda item: (-round(item[0][3], -2), item[0][0]))  # north first, then west

    def over(rect: tuple[float, float, float, float], wanted) -> float | None:
        """The lowest (or highest) level of what lies over most of a room."""
        room = box(*rect)
        levels = []
        for _name, kind, _group, verts, faces in bodies:
            z = wanted(kind, float(verts[:, 2].min()), float(verts[:, 2].max()))
            if z is None:
                continue
            x0, y0 = verts[:, :2].min(axis=0)
            x1, y1 = verts[:, :2].max(axis=0)
            if box(x0, y0, x1, y1).intersection(room).area < 0.5 * room.area:
                continue
            if shadow(verts, faces).intersection(room).area >= 0.5 * room.area:
                levels.append(z)
        return levels or None

    rooms = []
    for number, (rect, cell) in enumerate(found, start=1):
        x0, y0, x1, y1 = rect
        tops = over(rect, lambda k, lo, hi: lo if lo >= floor + 1800.0 else None)
        slabs = over(
            rect,
            lambda k, lo, hi: (
                hi
                if k.startswith(("IfcSlab", "IfcCovering")) and abs(hi - floor) <= 600.0
                else None
            ),
        )
        rooms.append(
            {
                "number": number,
                "name": f"Помещение {number}",
                "outline": [[x1, y0], [x0, y0], [x0, y1], [x1, y1]],
                "rect": [x0, y0, x1, y1],
                "label": [(x0 + x1) / 2, (y0 + y1) / 2],
                "area_m2": round((x1 - x0) * (y1 - y0) / 1e6, 2),
                "floor": round(max(slabs) - floor) if slabs else 0,
                "ceiling": round(min(tops) - floor) if tops else 0,
                "cell": cell,
            }
        )

    # --- what stands behind every side of every room
    behind: list[dict] = []
    for room in rooms:
        for axis, at, way, a0, a1 in _sides(tuple(room["rect"])):
            looks = np.arange(a0 + STEP / 2, a1, STEP)
            if not len(looks):
                continue

            walls = _thick(solid, looks, axis, at, way)
            anything = _thick(closed, looks, axis, at, way)

            def bridged(a: float, b: float, t: float) -> bool:  # noqa: B023 — used in this turn
                """Whether a door, a window or a lintel fills the wall's line from a to b."""
                gap = _band(axis, *sorted((at, at + way * t)), a, b)  # noqa: B023
                return gap.intersection(bridges).area >= 0.2 * gap.area

            runs = [list(run) for run in _stretches(walls)]
            for _ in range(3):  # a column at the wall, the end of a crossing wall: the wall
                for k, (i, j, t) in enumerate(runs):
                    beside = [runs[n][2] for n in (k - 1, k + 1) if 0 <= n < len(runs)]
                    thinner = [b for b in beside if 0 < b < t - SAME]
                    if looks[j] - looks[i] + STEP < RUN and thinner:
                        runs[k][2] = min(thinner)
            merged: list[list[float]] = []
            for i, j, t in runs:
                a, b = looks[i] - STEP / 2, looks[j] + STEP / 2
                if t <= 0:
                    continue
                if (
                    merged
                    and abs(merged[-1][2] - t) <= SAME
                    and (a - merged[-1][1] < 1.0 or bridged(merged[-1][1], a, t))
                ):
                    merged[-1][1] = b
                else:
                    merged.append([a, b, t])
            if merged:  # to the corners of the room, where a door or a window stands there
                if merged[0][0] > a0 + 1.0 and bridged(a0, merged[0][0], merged[0][2]):
                    merged[0][0] = a0
                if merged[-1][1] < a1 - 1.0 and bridged(merged[-1][1], a1, merged[-1][2]):
                    merged[-1][1] = a1
            else:  # no wall of its own: glass from side to side, or nothing at all
                glass = [t for t in anything if t > 0]
                if len(glass) >= 0.5 * len(looks):
                    hit = [a for a, t in zip(looks, anything, strict=True) if t > 0]
                    merged.append([min(hit) - STEP / 2, max(hit) + STEP / 2, median(glass)])
            for a, b, t in merged:
                lo, hi = sorted((at, at + way * t))
                behind.append({"axis": axis, "lo": lo, "hi": hi, "a0": a, "a1": b})

    # --- one wall through every room it bounds
    lines: list[dict] = []
    for side in sorted(behind, key=lambda s: (s["axis"], s["lo"], s["a0"])):
        for line in lines:
            shared = min(line["hi"], side["hi"]) - max(line["lo"], side["lo"])
            least = min(line["hi"] - line["lo"], side["hi"] - side["lo"])
            apart = max(side["a0"] - line["a1"], line["a0"] - side["a1"])
            if line["axis"] != side["axis"] or shared < 0.7 * least or apart > 700.0:
                continue
            if apart > 0:
                between = _band(
                    side["axis"], max(line["lo"], side["lo"]), min(line["hi"], side["hi"]),
                    min(line["a1"], side["a1"]), max(line["a0"], side["a0"]),
                )  # fmt: skip
                if between.intersection(closed).area < 0.8 * between.area:
                    continue
            longer = side if side["a1"] - side["a0"] > line["a1"] - line["a0"] else line
            line.update(
                lo=longer["lo"], hi=longer["hi"],
                a0=min(line["a0"], side["a0"]), a1=max(line["a1"], side["a1"]),
            )  # fmt: skip
            break
        else:
            lines.append(dict(side))
    lines = [line for line in lines if line["a1"] - line["a0"] >= RUN]  # a post is no wall
    for line in lines:  # through the corners, while the wall's own body goes on
        middle = (line["lo"] + line["hi"]) / 2
        for end, way in (("a0", -1), ("a1", 1)):
            at = (line[end], middle) if line["axis"] == 0 else (middle, line[end])
            line[end] += way * _behind(solid, at, line["axis"], way)

    # --- openings: where the wall's own body is absent, seen from its face
    outer_edge = unary_union([Polygon(p.exterior) for p in _polys(closed)])
    # seen from its face a wall goes on down into its footing, which is wider than the wall
    standing = [(v, f, 5.0) for _n, k, g, v, f in bodies if stands(k, g)]
    standing += [(v, f, 150.0) for _n, k, _g, v, f in bodies if k.startswith("IfcFooting")]
    heights = {tuple(r["rect"]): (r["ceiling"], r["floor"]) for r in rooms}
    walls_out = []
    taken: dict[str, int] = {}
    for n, line in enumerate(sorted(lines, key=lambda s: (s["axis"], s["lo"], s["a0"])), start=1):
        axis, lo, hi, a0, a1 = line["axis"], line["lo"], line["hi"], line["a0"], line["a1"]
        seen = []
        for verts, faces, wider in standing:
            centre = verts[faces].mean(axis=1)
            across, along = centre[:, 1 - axis], centre[:, axis]
            mine = (across >= lo - wider) & (across <= hi + wider)
            mine &= (along >= a0 - 5) & (along <= a1 + 5)
            for tri in verts[faces[mine]]:
                flat = Polygon(tri[:, [axis, 2]])
                if flat.area > 1.0:
                    seen.append(flat)
        face = unary_union(seen) if seen else Polygon()
        beside = [
            pair
            for rect, pair in heights.items()
            if box(*rect).distance(_band(axis, lo, hi, a0, a1)) <= SAME
        ]
        near = [h for h, _ in beside if h]
        low = floor + min([f for _, f in beside] + [0])  # a room may lie lower than the rest
        top = floor + (min(near) if near else 2400.0)
        if not face.is_empty:
            top = min(top, face.bounds[3])
        holes = box(a0, low + 10.0, a1, top).difference(face.buffer(2.0))
        openings = []
        gaps = [
            # the face was widened by 2 mm to weld its triangles: the hole gets them back
            (
                max(h0 - 2.0, a0),
                low if z0 <= low + 11.0 else z0 - 2.0,
                min(h1 + 2.0, a1),
                min(z1 + 2.0, top),
            )
            for hole in _polys(holes)
            for h0, z0, h1, z1 in rectangles(hole, OPENING - 4.0, OPENING**2, 0.0)
        ]
        for h0, z0, h1, z1 in gaps:
            if z0 - floor >= ABOVE_DOORS and z1 >= top - 20.0:
                continue  # the wall is lower than the ceiling here: nothing stands in that gap
            # a wall that crosses this one shows no face to it, yet stands in its line
            middle, mark = (z0 + z1) / 2, _band(axis, lo, hi, h0, h1)
            crossing = [
                cut(verts, faces, middle)
                for verts, faces, _ in standing
                if verts[:, 2].min() < middle < verts[:, 2].max()
                and box(*verts[:, :2].min(axis=0), *verts[:, :2].max(axis=0)).intersects(mark)
            ]
            if crossing and unary_union(crossing).intersection(mark).area >= 0.5 * mark.area:
                continue
            around = _band(axis, lo - 200.0, hi + 200.0, h0, h1)
            cover = {"door": [], "window": []}
            for name, kind, ground, wide, long, bottom, head in openers:
                for a, b in _span(ground.intersection(around), axis):
                    cover[kind].append((a, b, name, wide, long[axis], bottom, head))
            doors = (
                _span(unary_union([box(a, 0, b, 1) for a, b, *_ in cover["door"]]), 0)
                if cover["door"]
                else []
            )
            doors = [(a, b) for a, b in doors if b - a >= OPENING]
            parts: list[tuple[float, float, str]] = []
            at = h0
            for a, b in doors:
                if a - at >= OPENING:
                    parts.append((at, a, ""))
                    at = a
                parts.append((at, b, "door"))
                at = b
            if parts and h1 - at < OPENING:
                parts[-1] = (parts[-1][0], h1, parts[-1][2])
            elif h1 - at >= OPENING or not parts:
                parts.append((at, h1, ""))
            for p0, p1, kind in parts:

                def among(found: list[tuple], p0: float = p0, p1: float = p1) -> tuple[float, str]:
                    """How much of the opening the things fill and the name of the one in it."""
                    fits = [(min(c[1], p1) - max(c[0], p0), c[3], c[2], c[4]) for c in found]
                    most = max((share for share, *_ in fits), default=0.0)
                    full = [c for c in fits if 0 < 0.7 * most <= c[0]]
                    # the thing that stands in this opening alone; else the least of those that
                    # run through several (the glass of a row of windows, not all the frames)
                    own = [c for c in full if c[3] <= 2.0 * (p1 - p0)]
                    named = max(own, default=None) or min(full, key=lambda c: c[1], default=None)
                    return most, (named[2] if named else "Проём")

                glass, pane = among(cover["window"])
                kind = kind or ("window" if glass >= 0.3 * (p1 - p0) else "passage")
                if kind == "passage" and z1 - floor < WALK:
                    kind = "window"  # a hole nobody walks through: a hatch, a stove's firebox
                levels = [(z0, z1, kind, among(cover[kind])[1] if kind in cover else "Проём")]
                heads = [c[6] for c in cover["door"] if min(c[1], p1) > max(c[0], p0)]
                over = [c for c in cover["window"] if heads and c[5] >= max(heads) - 100.0]
                if kind == "door" and z1 - max(heads) >= 300.0 and among(over)[0] > 0:
                    # a window over a door stands in the same hole of the wall
                    levels = [(z0, max(heads), kind, levels[0][3])]
                    levels.append((max(heads), z1, "window", among(over)[1]))
                for bottom, head, what, name in levels:
                    openings.append(
                        {
                            "name": name,
                            "kind": what,
                            "rect": [
                                round(v)
                                for v in ((p0, lo, p1, hi) if axis == 0 else (lo, p0, hi, p1))
                            ],
                            "width": round(p1 - p0),
                            "sill": round(bottom - floor) if abs(bottom - floor) > 20 else 0,
                            "height": round(head - bottom),
                        }
                    )
        middle = _band(axis, lo, hi, a0, a1)
        beyond = _band(axis, lo - 60.0, hi + 60.0, a0 + 100.0, a1 - 100.0).difference(outer_edge)
        walls_out.append(
            {
                "name": f"Стена {n}",
                "kind": "остекление"
                if hi - lo < THIN
                else "перегородка"
                if hi - lo < 200.0
                else "стена",
                "axis": "xy"[axis],
                "thickness": round(hi - lo),
                "outer": bool(beyond.area > 0.3 * 60.0 * max(a1 - a0 - 200.0, 1.0)),
                "rect": [round(v) for v in middle.bounds],
                "openings": sorted(openings, key=lambda o: o["rect"][axis]),
            }
        )
    for wall in walls_out:  # one name, one opening
        for opening in wall["openings"]:
            name = opening["name"]
            taken[name] = taken.get(name, 0) + 1
            if taken[name] > 1:
                opening["name"] = f"{name} · {taken[name]}"
    for room in rooms:
        del room["cell"]
    ceilings = [r["ceiling"] for r in rooms if r["ceiling"]]
    around = unary_union([box(*w["rect"]) for w in walls_out]) if walls_out else closed
    x0, y0, x1, y1 = around.bounds
    return {
        "units": "mm",
        "floor_level": round(floor),
        "outline": [round(x0), round(y0), round(x1), round(y1)],
        "ceiling": max(set(ceilings), key=ceilings.count) if ceilings else 2700,
        "walls": walls_out,
        "wall_section": [
            {
                "outer": [[round(x, 1), round(y, 1)] for x, y in p.exterior.coords],
                "holes": [
                    [[round(x, 1), round(y, 1)] for x, y in ring.coords] for ring in p.interiors
                ],
            }
            for p in _polys(bare.simplify(1.0))
            if p.area > 100.0 and p.intersects(around)  # not a fence that stands apart
        ],
        "rooms": rooms,
    }


def above(bodies: list[tuple], floor: float, tops: list[float], cut, shadow) -> list[dict]:
    """The plans of the storeys over the first: `tops` are the tops of the wide slabs.

    A slab a storey's height above the floor under it is the floor of a storey of its own
    when walls stand on it and enclose rooms; the slab of a flat roof gives none.
    """
    out, under = [], floor
    for top in sorted(z for z in tops if z > floor):
        if top - under < STOREY:
            continue
        try:
            storey = plan(bodies, top, cut, shadow)
        except Exception:  # noqa: BLE001 — the storeys already read still stand
            continue
        if storey.get("rooms"):
            out.append(storey)
            under = top
    return out


if __name__ == "__main__":
    import object_takeoff_worker as takeoff

    with open(sys.argv[2], "w", encoding="utf-8") as handle:
        json.dump(takeoff.read(sys.argv[1], None)["plan"], handle, ensure_ascii=False)
