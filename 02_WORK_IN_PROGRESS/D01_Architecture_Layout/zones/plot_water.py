"""First draft of the plot object «Отвод воды и мощение»: all the water goes from north to south.

The owner's words of 27.12: the water of the whole plot is led from north to south; before the
fence of the house a large channel runs from west to east and takes all of it; the open sides
of the old and of the new house get a blind area; a path of tiles leads from the wicket, and
the same tiles pave the way of a car to the new house. The street fence with its gate and its
wickets stands exactly 3 m from the facade (`fence_move.py`), and the channel goes right after it.

Two lines of grated channels carry it: the west one along the drive takes the new house, the
yard and half of the old roof; the east one along the path takes the sauna, the pool's deck,
the podium, the ramp and the other half. They are kept shallow, so that they reach the street's
channel whatever its depth is. The ground of the model is flat (nobody measured the plot): the
falls are in the bottoms of the channels and in the paving. Lengths in mm, in the frame of the
plot (x east, y north), z = 0 is the ground, the floor of the house is 500 over it.
Run: python plot_water.py <out.json>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

Box = tuple[float, float, float, float]  # west, south, east, north

# what stands (read from the file of the plot on 27.12)
OLD: Box = (13314.0, 0.0, 26175.0, 10368.0)
NEW: Box = (6600.0, 15260.0, 14680.0, 24840.0)  # by its plinth
PORCH: Box = (5600.0, 16175.0, 6600.0, 17975.0)  # of the new house's boiler room
VERANDA_W, STEP_W, STEP_S = 18425.0, 10840.0, 14960.0
RAMP: Box = (26400.0, 10310.0, 28900.0, 13908.0)
FENCE_S = -3100.0  # the outer face of the street fence: its posts are 100 thick, 3000 clear inside
INNER = -3000.0  # its inner face
GATE_POST = -2880.0  # the posts of the gate go deeper inside, 220
GATE = (9114.0, 13114.0)
WICKET = (27160.0, 28120.0)
PIPES = {"01": (13354.0, -120.0), "02": (26135.0, -100.0), "03": (13210.0, 10350.0), "04": (26360.0, 10350.0)}  # fmt: skip

GRATE = 10.0  # the top of every grate over the ground: the lowest line of the paving
FALL = 0.005  # of the bottoms, 5 mm in a metre
SMALL, MAIN = 100.0, 150.0  # the clear width of the channels
WALL = 30.0
BLIND_OLD, BLIND_NEW = 900.0, 700.0  # 300 past the eaves (600 and 400)
AT_WALL, AT_EDGE = 60.0, 20.0  # the top of the blind area over the ground
SLAB = 100.0
START = -110.0  # the bottom at the head of every line

# the two main lines and the street's channel
WX = OLD[0] - BLIND_OLD  # the east side of the west line
EX = OLD[2] + BLIND_OLD  # the west side of the east line
MW, SW = MAIN + 2 * WALL, SMALL + 2 * WALL  # outside
PATH_W = 1200.0
STREET: Box = (8904.0, -3810.0, 30000.0, -3110.0)  # [ASSUMPTION: 500 × 700 clear, walls 100]
STREET_WALL, STREET_DEEP = 100.0, 700.0
PIPE = 160.0

MATERIALS = {
    "polymer": "Полимербетон",
    "grate": "Чугун",
    "concrete": "Бетон",
    "paver": "Плитка бетонная",
    "gravel": "Щебень",
    "pvc_pipe": "ПВХ труба",
    "steel_dark": "Сталь оцинкованная, графит",
}

parts: list[dict[str, Any]] = []
lines: dict[str, dict[str, float]] = {}


def prism(
    element: str, group: str, mat: str, axis: str, poly: list[tuple[float, float]],
    a: float, b: float, **more: Any,
) -> None:  # fmt: skip
    """axis y: the polygon in x–z pushed along y; axis x: the polygon in y–z pushed along x."""
    parts.append({"element": element, "group": group, "mat": mat, "axis": axis, "poly": [[round(u, 1), round(v, 1)] for u, v in poly], "y0": round(a, 1), "y1": round(b, 1), **more})  # fmt: skip


def box(element: str, group: str, mat: str, r: Box, za: float, zb: float, **more: Any) -> None:
    w, s, e, n = r
    prism(element, group, mat, "y", [(w, za), (e, za), (e, zb), (w, zb)], s, n, **more)


def channel(line: str, r: Box, clear: float, to: str, start: float, end: float | None = None) -> float:  # fmt: skip
    """A grated channel in the rectangle; its bottom falls from `start` towards side `to`."""
    w, s, e, n = r
    along_y = to in "ns"
    a, b = (s, n) if along_y else (w, e)
    u, v = (w, e) if along_y else (s, n)
    end = start - FALL * (b - a) if end is None else end
    za, zb = (end, start) if to in "sw" else (start, end)
    axis, name = ("x" if along_y else "y"), f"Лоток {line}"
    body = {"ifc": "IfcPipeSegment"}
    prism(f"{name}: корпус", "Лотки", "polymer", axis, [(a, za - WALL), (b, zb - WALL), (b, zb), (a, za)], u, v, **body)  # fmt: skip
    for p, q in ((u, u + WALL), (v - WALL, v)):
        prism(f"{name}: корпус", "Лотки", "polymer", axis, [(a, za), (b, zb), (b, GRATE - 20), (a, GRATE - 20)], p, q, **body)  # fmt: skip
    # the grate in pieces of half a metre, as it is sold
    count = max(1, round((b - a) / 500))
    for k in range(count):
        p, q = a + (b - a) * k / count, a + (b - a) * (k + 1) / count - 6
        prism(f"{name}: решётка С250", "Лотки", "grate", axis, [(p, GRATE - 20), (q, GRATE - 20), (q, GRATE), (p, GRATE)], u, v, ifc="IfcFurniture")  # fmt: skip
    had = lines.setdefault(line, {"length": 0.0, "clear": clear, "from": start, "to": end})
    had["length"] += b - a
    had["to"] = end
    return end


def pipe(name: str, a: tuple[float, float, float], b: tuple[float, float, float], d: float) -> None:
    """A pipe between two points of its axis; drawn square, `d` wide, along x or along y."""
    (xa, ya, za), (xb, yb, zb) = a, b
    if abs(xa - xb) < 1:
        (ya, za), (yb, zb) = sorted(((ya, za), (yb, zb)))
        poly = [(ya, za - d / 2), (yb, zb - d / 2), (yb, zb + d / 2), (ya, za + d / 2)]
        prism(name, "Трубы", "pvc_pipe", "x", poly, xa - d / 2, xa + d / 2, ifc="IfcPipeSegment")
    else:
        (xa, za), (xb, zb) = sorted(((xa, za), (xb, zb)))
        poly = [(xa, za - d / 2), (xb, zb - d / 2), (xb, zb + d / 2), (xa, za + d / 2)]
        prism(name, "Трубы", "pvc_pipe", "y", poly, ya - d / 2, ya + d / 2, ifc="IfcPipeSegment")


def blind(house: str, r: Box, to: str, high: float = AT_WALL, low: float = AT_EDGE) -> None:
    """A strip of the blind area in slabs two metres long, falling away from the wall."""
    w, s, e, n = r
    name = f"Отмостка {house}: бетон 100 с сеткой, уклон от стены"
    along_y = to in "we"
    a, b = (s, n) if along_y else (w, e)
    u, v = (w, e) if along_y else (s, n)
    zu, zv = {"w": (low, high), "s": (low, high), "e": (high, low), "n": (high, low), "-": (low, low)}[to]  # fmt: skip
    count = max(1, round((b - a) / 2000))
    for k in range(count):
        p, q = a + (b - a) * k / count, a + (b - a) * (k + 1) / count - (10 if k < count - 1 else 0)  # fmt: skip
        prism(name, "Отмостка", "concrete", "y" if along_y else "x", [(u, zu - SLAB), (v, zv - SLAB), (v, zv), (u, zu)], p, q, ifc="IfcSlab")  # fmt: skip
    box(f"Отмостка {house}: подготовка, щебень 150", "Отмостка", "gravel", r, low - SLAB - 150, low - SLAB, ifc="IfcFooting")  # fmt: skip


def tiles(name: str, r: Box, east: float, fall: float, size: tuple[float, float], thick: float) -> float:  # fmt: skip
    """Tiles over the rectangle; the top falls to the line x = `east` (west of it or east)."""
    w, s, e, n = r
    tx, ty = size

    def z(x: float) -> float:
        return GRATE + abs(east - x) * fall

    x = w
    while x < e - 1:
        x1 = min(x + tx, e)
        y = s
        while y < n - 1:
            y1 = min(y + ty, n)
            poly = [(x, z(x) - thick), (x1 - 8, z(x1 - 8) - thick), (x1 - 8, z(x1 - 8)), (x, z(x))]
            prism(name, "Мощение", "paver", "y", poly, y, y1 - 8, ifc="IfcSlab")
            y = y1
        x = x1
    return (e - w) * (n - s) / 1e6


def build() -> dict[str, Any]:
    ow, os_, oe, on = OLD
    nw, ns, ne, nn = NEW
    b, c = BLIND_OLD, BLIND_NEW

    # --- the west line: round the new house, across its front, down the drive
    x0 = nw - c  # the outer edge of the new house's blind area in the west
    z = channel("нового дома", (x0 - SW, nn + c, ne + c, nn + c + SW), SMALL, "w", START)
    z = channel("нового дома", (x0 - SW, PORCH[3] + SW, x0, nn + c), SMALL, "s", z)
    jog = PORCH[0] - SW  # round the porch of the boiler room
    z = channel("нового дома", (jog, PORCH[3], x0, PORCH[3] + SW), SMALL, "w", z)
    z = channel("нового дома", (jog, PORCH[1], PORCH[0], PORCH[3]), SMALL, "s", z)
    z = channel("нового дома", (jog, PORCH[1] - SW, x0, PORCH[1]), SMALL, "e", z)
    front = ns - c - SW  # the south side of the channel before the house
    z = channel("нового дома", (x0 - SW, front, x0, PORCH[1] - SW), SMALL, "s", z)
    z = channel("нового дома", (x0, front, WX - MW, front + SW), SMALL, "e", z)
    west = z - 10  # it falls into the main line
    channel("у ступени подиума", (WX, STEP_S - SW, VERANDA_W, STEP_S), SMALL, "w", START)
    south = channel("западный, вдоль проезда", (WX - MW, FENCE_S, WX, STEP_S), MAIN, "s", west)
    channel("отмостки двора", (WX, on + b, VERANDA_W, on + b + SW), SMALL, "w", START)

    # --- before the old house: from the middle to both lines, no deeper than 200 (the septic
    # tank stands somewhere here)
    mid = (WX + EX) / 2
    channel("фасада старого дома", (WX, os_ - b - SW, mid, os_ - b), SMALL, "w", START)
    channel("фасада старого дома", (mid, os_ - b - SW, EX, os_ - b), SMALL, "e", START)

    # --- the east line: the sauna's channel, a pipe under the podium and in the gap between the
    # veranda and the ramp (it can be dug out there), then the channel along the path
    name = "Труба Ø160 от лотка сауны под подиумом"
    foot = RAMP[1] - MW  # the channel at the foot of the ramp
    tx, ty = 24230.0, 16700.0  # where the sauna's channel ends
    px = (oe + RAMP[0]) / 2
    zf = -190.0  # the axis at the foot: just under the slab of the blind area
    zc = zf + 0.01 * (ty - RAMP[1])
    zb = zc + 0.01 * (px - tx)
    pipe(name, (tx + 80, ty, zb), (px, ty, zc), PIPE)
    pipe(name, (px, ty - 80, zc), (px, RAMP[1], zf), PIPE)
    hatch = "Ревизия Ø160 с крышкой под съёмной доской"
    for x in (tx, px):  # at both ends of the pipe under the podium
        box(hatch, "Трубы", "pvc_pipe", (x - 80, ty - 80, x + 80, ty + 80), zb - 80, 418, ifc="IfcPipeSegment")  # fmt: skip
    # the channel round the barrel has no way out in the sauna's file: a pipe under its deck
    pipe("Труба Ø110 от лотка бочки в лоток сауны", (27550.0, 27650.0, 445.0), (24230.0, 27650.0, 412.0), 90.0)  # fmt: skip
    head = channel("у начала пандуса", (oe + 45, foot, EX, RAMP[1]), MAIN, "e", zf - PIPE / 2 - 5)
    channel("у начала пандуса", (EX + MW, foot, RAMP[2], RAMP[1]), SMALL, "w", START)
    east = channel(
        "восточный, вдоль дорожки", (EX, INNER + 20, EX + MW, RAMP[1]), MAIN, "s", head - 5
    )

    # --- the down pipes of the old house, under the blind area
    down = "Отвод водосточной трубы Ø110 под отмосткой"
    for key, x1 in (("01", WX), ("02", EX), ("03", WX)):
        x, y = PIPES[key]
        pipe(down, (x, y, -120.0), (x1, y, -120.0 - 0.02 * abs(x1 - x)), 110.0)
        box(down, "Трубы", "pvc_pipe", (x - 55, y - 55, x + 55, y + 55), -175, 80, ifc="IfcPipeSegment")  # fmt: skip

    # --- the eaves of the new house: nothing takes their water in its model, and the east one
    # drips on the deck by the pool. Two gutters, three down pipes, into the channels round it
    gutter, spout = "Жёлоб карниза нового дома", "Водосточная труба нового дома Ø100"
    roof_n, roof_s, eave = 25240.0, 14860.0, 4400.0
    front_y, back_y = front + SW, nn + c  # the channels before the house and behind it
    for x, y0, side, falls in (
        (6000.0, roof_s, -1, ((15160.0, front_y), (24940.0, back_y))),
        (15280.0, 17600.0, 1, ((24940.0, back_y),)),
    ):
        out = x + side * 100
        box(gutter, "Водосток нового дома", "steel_dark", (min(x, out), y0, max(x, out), roof_n), eave - 90, eave, ifc="IfcPipeSegment")  # fmt: skip
        wall = (nw - 60) if side < 0 else (ne + 60)
        for y, to_y in falls:
            mid_x = x + side * 50
            slope = [(mid_x, eave - 190), (wall, eave - 490), (wall, eave - 390), (mid_x, eave - 90)]  # fmt: skip
            prism(spout, "Водосток нового дома", "steel_dark", "y", slope, y - 50, y + 50, ifc="IfcPipeSegment")  # fmt: skip
            box(spout, "Водосток нового дома", "steel_dark", (wall - 50, y - 50, wall + 50, y + 50), -60, eave - 390, ifc="IfcPipeSegment")  # fmt: skip
            pipe("Отвод водосточной трубы Ø110 под отмосткой", (wall, y, -100.0), (wall, to_y, -105.0), 110.0)  # fmt: skip

    # --- the street's channel, from west to east, and the outlets into it
    sw, ss, se, sn = STREET
    fall = FALL * (se - sw)
    where, what = "Уличный лоток", "Лоток вдоль забора: бетон, 500 × 700 в свету"
    bottom = [(sw, -STREET_DEEP - 100), (se, -STREET_DEEP - 100 - fall), (se, -STREET_DEEP - fall), (sw, -STREET_DEEP)]  # fmt: skip
    prism(what, where, "concrete", "y", bottom, ss, sn, ifc="IfcPipeSegment")
    side = [(sw, -STREET_DEEP), (se, -STREET_DEEP - fall), (se, 0), (sw, 0)]
    for p in (ss, sn - STREET_WALL):
        prism(what, where, "concrete", "y", side, p, p + STREET_WALL, ifc="IfcPipeSegment")
    cover = "Перекрытие лотка: плита 100 с решёткой"
    for a, e_ in ((GATE[0] - 100, GATE[1] + 100), (WICKET[0] - 100, WICKET[1] + 100)):
        n = max(1, round((e_ - a) / 600))
        for k in range(n):
            p = a + (e_ - a) * k / n
            box(cover, where, "grate" if k % 3 == 1 else "concrete", (p, ss + 100, p + (e_ - a) / n - 8, sn - 100), -90, GRATE, ifc="IfcSlab")  # fmt: skip
    # the east one starts at the inner face of the fence and passes beside its post
    for x, y, zz in ((WX - MW / 2, FENCE_S, south), (EX + MW - 60, INNER + 20, east)):
        pipe("Выпуск Ø160 в уличный лоток", (x, y, zz + PIPE / 2), (x, sn - 100, zz + PIPE / 2 - 5), PIPE)  # fmt: skip

    # --- the blind areas of the open sides
    house = "старого дома"
    blind(house, (WX, 0, ow, on), "w")
    blind(house, (ow, -b, oe, 0), "s")
    blind(house, (oe, 0, EX, foot), "e")
    blind(house, (ow, on, VERANDA_W, on + b), "n")
    for r in ((WX, -b, ow, 0), (oe, -b, EX, 0), (WX, on, ow, on + b)):
        blind(house, r, "-")
    blind(house, (oe, RAMP[1], RAMP[0], RAMP[3]), "s", 80.0, GRATE)  # between the veranda and the ramp  # fmt: skip
    house = "нового дома"
    blind(house, (nw, ns - c, STEP_W, ns), "s")
    blind(house, (x0, ns, nw, PORCH[1]), "w")
    blind(house, (x0, PORCH[3], nw, nn), "w")
    blind(house, (nw, nn, ne, nn + c), "n")
    for r in ((x0, ns - c, nw, ns), (x0, nn, nw, nn + c), (ne, nn, ne + c, nn + c)):
        blind(house, r, "-")

    # --- the tiles: the way of a car and the path from the wicket
    edge = WX - MW
    drive = "Мощение въезда: плитка бетонная 80, под автомобиль"
    # the leaves of the gate stand 50 over the ground, so the bay of the gate is flatter
    runs: list[tuple[Box, float]] = [
        ((GATE[0], FENCE_S, edge, GATE_POST), 0.01),
        ((8904.0, GATE_POST, edge, 0.0), 0.01),
        ((8824.0, 0.0, edge, 8543.0), 0.015),
        ((6524.0, 8543.0, edge, 10368.0), 0.015),
        ((5604.0, 10368.0, edge, front), 0.015),
    ]
    paved = sum(tiles(drive, r, edge, f, (800.0, 400.0), 80.0) for r, f in runs)
    last = (STEP_W, front + SW, edge, STEP_S)
    paved += tiles(drive, last, edge, 0.015, (800.0, 400.0), 80.0)
    # a car stands here, half over the line, under the canopy
    bay = (WX, on + b + SW, 13400.0, STEP_S - SW)
    paved += tiles(drive, bay, WX, 0.015, (800.0, 400.0), 80.0)
    # the rest of the opening of the gate, east of the line
    beside = [(WX, FENCE_S, GATE[1] - 10, GATE_POST), (WX, GATE_POST, ow, -b - SW)]
    paved += sum(tiles(drive, r, WX, 0.01, (800.0, 400.0), 80.0) for r in beside)
    for r in (*(r for r, _ in runs), last, bay, *beside):
        box("Основание въезда: щебень 250 и песок 30", "Мощение", "gravel", r, GRATE - 80 - 280, GRATE - 80, ifc="IfcFooting")  # fmt: skip
    slab = "Дорожка от калитки: плитка бетонная 600 × 600 × 60"
    path = (EX + MW, INNER, EX + MW + PATH_W, foot)
    walk = tiles(slab, path, EX + MW, 0.02, (600.0, 600.0), 60.0)
    walk += tiles(slab, (EX + MW, FENCE_S, WICKET[1], INNER), EX + MW, 0.02, (600.0, 600.0), 60.0)
    box("Основание дорожки: щебень 150 и песок 30", "Мощение", "gravel", path, GRATE - 60 - 180, GRATE - 60, ifc="IfcFooting")  # fmt: skip

    return {
        "title": "Отвод воды и мощение",
        "origin": [5440.0, STREET[1]],
        "size": [se - 5440.0, nn + c + SW - STREET[1]],
        "floor": 500.0,
        "ground": 0.0,
        "materials": MATERIALS,
        "lines": lines,
        "outlets": {"west": round(south), "east": round(east)},
        "paved_m2": round(paved, 1),
        "path_m2": round(walk, 1),
        "parts": parts,
    }


if __name__ == "__main__":
    zone = build()
    Path(sys.argv[1]).write_text(json.dumps(zone, ensure_ascii=False, indent=1), encoding="utf-8")
    print({k: v for k, v in zone.items() if k not in ("parts", "materials")}, len(zone["parts"]))
