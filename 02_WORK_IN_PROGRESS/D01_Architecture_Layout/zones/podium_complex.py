"""Draft of the zone «Лестничный подиум», layout B: one description, every file is made from it.

The podium joins the veranda of the old house to the pool's terrace on one level, z = 500; a
flight as wide as the podium goes down west to the lawn, a second one is let into its east
edge and goes down to a lower yard by the sauna. A porch serves the veranda's west door: on
the owner's word of 27.12 it leaves the zone by 1.3 m to the west. The veranda, the pool, the
sauna's platform with its steps, the drain well and the flower beds are not moved. Lengths in
mm, in the frame of the plot (x east, y north).
Run: python podium_complex.py <out.json>
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

X0, Y0 = 18125.0, 10408.0  # south-west corner of the owner's zone
W, D = 10815.0, 6392.0  # the owner's zone in plan
GROUND, FLOOR = 0.0, 500.0
PAVE, BED, SLAB, KERB = 30.0, 50.0, 120.0, 200.0  # as the terrace of the pool

# the flights [ASSUMPTION: as the sauna's own steps, 3 risers of 167, with a deeper tread]
RISERS, TREAD = 3, 350.0
RISE = FLOOR / RISERS
RUN = (RISERS - 1) * TREAD
FACE = 20.0  # the stone on a riser and on an open side

# the podium, in the zone's own frame
SOUTH = 3500.0  # the face of the veranda
EAST = 6015.0  # the edge of the sauna's platform
NOTCH = 5142.0  # the north side of the east flight: the south edge of that platform
# the porch at the west door of the veranda
LAND = (-600.0, 0.0, 300.0, 1510.0)  # west, south, east, north: the whole door, 1430 wide
FLIGHT = (500.0, 1510.0)  # its flight along y, clear of the flower bed to the south
# the lower yard: 5 above the lawn, within what an uneven first riser may differ by
YARD = GROUND + 5.0
YARD_EAST = 10775.0  # the flower bed along the fence
VERANDA_EAST = 8050.0
WELL = (6815.0, 4042.0, 7415.0, 4642.0)  # the drain well
DRAIN = (6965.0, 4642.0, 7265.0, NOTCH)  # its channel from the sauna's roof
SAUNA_STEPS = (8015.0, 4542.0, 9515.0, NOTCH)  # the sauna's own steps

#: The plain names of the materials, as the owner's own files call them.
MATERIALS = {
    "concrete": "Бетон",
    "fill": "Песчано-гравийная смесь",
    "gravel": "Щебень",
    "screed": "Стяжка цементная",
    "drymix": "Смесь цементно-песчаная сухая",
    "travertine": "Травертин",
}

parts: list[dict[str, Any]] = []


def prism(
    element: str, group: str, mat: str, poly: list[tuple[float, float]], ya: float, yb: float,
    **more: Any,
) -> None:  # fmt: skip
    """A polygon in the plane x–z pushed along y."""
    parts.append(
        {
            "element": element,
            "group": group,
            "mat": mat,
            "poly": [[round(X0 + x, 1), round(z, 1)] for x, z in poly],
            "y0": round(Y0 + ya, 1),
            "y1": round(Y0 + yb, 1),
            **more,
        }
    )


def box(
    element: str, group: str, mat: str,
    xa: float, ya: float, za: float, xb: float, yb: float, zb: float, **more: Any,
) -> None:  # fmt: skip
    prism(element, group, mat, [(xa, za), (xb, za), (xb, zb), (xa, zb)], ya, yb, **more)


def corner(
    element: str, group: str, mat: str, sx: int, sy: int, za: float, zb: float, **more: Any
) -> None:
    """What is left of the square around the round well in one of its corners, seen in plan."""
    west, south, east, north = WELL
    cx, cy, r = (west + east) / 2, (south + north) / 2, (east - west) / 2
    arc = [(r * math.cos(math.radians(a)), r * math.sin(math.radians(a))) for a in range(0, 91, 15)]
    ring = [(X0 + cx + sx * x, Y0 + cy + sy * y) for x, y in (*arc, (r, r))]
    if sx * sy < 0:  # counter-clockwise like every other body
        ring.reverse()
    parts.append(
        {
            "element": element, "group": group, "mat": mat, "axis": "z",
            "poly": [[round(x, 1), round(y, 1)] for x, y in ring],
            "y0": za, "y1": zb, **more,
        }
    )  # fmt: skip


def flight(
    name: str, where: str, foot: float, way: int, ya: float, yb: float, low: float = GROUND,
    lip: float = 0.0,
) -> None:  # fmt: skip
    """Three risers up from `foot`; way is +1 when the flight rises to the east, −1 to the west.

    `lip` carries the stone of treads and risers over the stone of an open side.
    """

    def x(d: float) -> float:
        return foot + way * d

    under = -150.0
    body = [(x(FACE), under)]
    for k in range(1, RISERS):  # the concrete under the stone of every tread
        body += [(x((k - 1) * TREAD + FACE), k * RISE - PAVE), (x(k * TREAD + FACE), k * RISE - PAVE)]  # fmt: skip
    body.append((x(RUN + FACE), under))
    prism(f"{name}: ступени, бетон", where, "concrete", body, ya, yb, ifc="IfcStair")
    a, b = sorted((x(0), x(RUN + FACE)))
    box(f"{name}: подготовка под ступени, щебень 150", where, "gravel", a, ya, under - 150, b, yb, under, ifc="IfcFooting")  # fmt: skip
    for k in range(1, RISERS):
        a, b = sorted((x((k - 1) * TREAD), x(k * TREAD + FACE)))
        box(f"{name}: проступи, травертин 30, противоскользящий", where, "travertine", a, ya - lip, k * RISE - PAVE, b, yb + lip, k * RISE, ifc="IfcCovering")  # fmt: skip
    for k in range(RISERS):
        a, b = sorted((x(k * TREAD), x(k * TREAD + FACE)))
        box(f"{name}: подступёнки, травертин 20", where, "travertine", a, ya - lip, low if k == 0 else k * RISE, b, yb + lip, (k + 1) * RISE - PAVE, ifc="IfcCovering")  # fmt: skip


def cheek(name: str, where: str, foot: float, way: int, ya: float, yb: float) -> None:
    """The stone on an open side of a flight, one piece under each tread."""
    for k in range(1, RISERS):
        a, b = sorted((foot + way * ((k - 1) * TREAD + FACE), foot + way * (k * TREAD + FACE)))
        box(name, where, "travertine", a, ya, GROUND, b, yb, k * RISE - PAVE, ifc="IfcCovering")


def build() -> dict[str, Any]:
    under = FLOOR - PAVE - BED  # the top of the slab
    top, back = RUN, EAST - RUN  # where the level part begins in the west and ends at the flight

    # the podium: a slab on compacted fill, travertine on top, as the pool's terrace; the
    # veranda's base holds it in the south, the kerb of the terrace in the north
    base, floor = "Фундамент", "Полы"
    kerb = "Борт подиума, бетон 200"
    a, b = top + FACE, back - FACE  # the concrete behind the stone of the two flights
    box(kerb, base, "concrete", a, SOUTH, -300, a + KERB, D, under)  # to the lawn
    box(kerb, base, "concrete", b - KERB, SOUTH, -300, b, NOTCH + FACE + KERB, under)  # behind the east flight  # fmt: skip
    box(kerb, base, "concrete", b, NOTCH + FACE, -300, EAST, NOTCH + FACE + KERB, under)  # beside it  # fmt: skip
    box(kerb, base, "concrete", EAST - KERB, NOTCH + FACE + KERB, -300, EAST, D, under)  # to the sauna  # fmt: skip
    for name, mat, za, zb in (
        ("Засыпка под плиту, уплотнённая", "fill", GROUND, under - SLAB),
        ("Плита подиума 120", "concrete", under - SLAB, under),
    ):
        box(name, base, mat, a + KERB, SOUTH, za, b - KERB, D, zb)
        box(name, base, mat, b - KERB, NOTCH + FACE + KERB, za, EAST - KERB, D, zb)
    bed = "Стяжка под мощение 50"
    box(bed, base, "screed", a, SOUTH, under, b, D, FLOOR - PAVE, ifc="IfcCovering")
    box(bed, base, "screed", b, NOTCH + FACE, under, EAST, D, FLOOR - PAVE, ifc="IfcCovering")
    stone = "Мощение подиума: травертин 30, противоскользящий"
    box(stone, floor, "travertine", top, SOUTH, FLOOR - PAVE, back, D, FLOOR)
    box(stone, floor, "travertine", back, NOTCH, FLOOR - PAVE, EAST, D, FLOOR)

    flight("Сход на газон", "Сход на газон", 0.0, 1, SOUTH, D)
    east = "Сход в нижний дворик"
    flight(east, east, EAST, -1, SOUTH, NOTCH, YARD)
    box("Облицовка борта у схода, травертин 20", east, "travertine", back, NOTCH, GROUND, EAST, NOTCH + FACE, FLOOR - PAVE, ifc="IfcCovering")  # fmt: skip

    # the porch at the west door of the veranda
    porch = "Крыльцо у западной двери"
    w, s, e, n = LAND
    fs, fn = FLIGHT
    box("Крыльцо: площадка, бетон", porch, "concrete", w + FACE, s, -150, e, n - FACE, FLOOR - PAVE, ifc="IfcFooting")  # fmt: skip
    box("Крыльцо: подготовка под площадку, щебень 150", porch, "gravel", w + FACE, s, -300, e, n, -150, ifc="IfcFooting")  # fmt: skip
    box("Крыльцо: пол площадки, травертин 30, противоскользящий", porch, "travertine", w, s, FLOOR - PAVE, e, n, FLOOR, ifc="IfcSlab")  # fmt: skip
    flight("Крыльцо", porch, w - RUN, 1, fs + FACE, fn - FACE, lip=FACE)
    side = "Крыльцо: облицовка боков, травертин 20"
    box(side, porch, "travertine", w + FACE, n - FACE, GROUND, e, n, FLOOR - PAVE, ifc="IfcCovering")  # fmt: skip
    box(side, porch, "travertine", w, s, GROUND, w + FACE, fs, FLOOR - PAVE, ifc="IfcCovering")
    cheek(side, porch, w - RUN, 1, fn - FACE, fn)
    cheek(side, porch, w - RUN, 1, fs, fs + FACE)

    # the lower yard: stone on a dry mix over crushed stone, around what stands there already
    yard = "Нижний дворик"
    sx, sy, ex, _ = SAUNA_STEPS
    wx, wy, we, wn = WELL
    dx, _, de, _ = DRAIN
    areas = (
        (VERANDA_EAST, 0.0, YARD_EAST, SOUTH),  # beside the veranda
        (EAST, SOUTH, YARD_EAST, wy),  # along its north side
        (EAST, wy, wx, NOTCH), (we, wy, sx, NOTCH),  # on both sides of the well
        (wx, wn, dx, NOTCH), (de, wn, we, NOTCH),  # on both sides of its channel
        (sx, wy, YARD_EAST, sy), (ex, sy, YARD_EAST, NOTCH),  # around the sauna's steps
    )  # fmt: skip
    for name, mat, za, zb, kind in (
        ("Мощение дворика: травертин 30, противоскользящий", "travertine", YARD - 30, YARD, "IfcCovering"),
        ("Дворик: сухая смесь 40", "drymix", YARD - 70, YARD - 30, "IfcCovering"),
        ("Дворик: щебень 150, уплотнённый", "gravel", YARD - 220, YARD - 70, "IfcFooting"),
    ):  # fmt: skip
        for x0, y0, x1, y1 in areas:
            box(name, yard, mat, x0, y0, za, x1, y1, zb, ifc=kind)
        for sx_, sy_ in ((1, 1), (-1, 1), (-1, -1), (1, -1)):  # to the round lid of the well
            corner(name, yard, mat, sx_, sy_, za, zb, ifc=kind)

    return {
        "title": "Лестничный подиум",
        "origin": [X0, Y0],
        "size": [W, D],
        "floor": FLOOR,
        "ground": GROUND,
        "materials": MATERIALS,
        "parts": parts,
    }


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(
        json.dumps(build(), ensure_ascii=False, indent=1), encoding="utf-8"
    )
