"""Second draft of the zone «Лестничный подиум»: one way up, then one level.

The owner's words of 27.12: a ramp for carts and for elderly people, no steps at the side,
«один раз подняться и спокойно передвигаться». The podium joins the veranda of the old house
to the pool's terrace on one level, z = 500; one flight as wide as the podium goes down west
to the lawn; a ramp 1:12 comes up from the south along the veranda's east side to the sauna's
platform, through the opening its railing has already, in place of the sauna's own steps. The
veranda, the pool, the drain well and the flower beds are not moved; what changes in the
sauna's file is made by `sauna_passage.py`. Lengths in mm, in the frame of the plot (x east,
y north).
Run: python podium_complex.py <out.json>
"""

from __future__ import annotations

import json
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
EAST = 6015.0  # the west edge of the sauna's platform
NOTCH = 5142.0  # the south edge of that platform
VERANDA_EAST = 8050.0
WELL = (6815.0, 4042.0, 7415.0, 4642.0)  # the drain well: the floor runs over it, with a hatch
DRAIN = (6965.0, 4642.0, 7265.0, NOTCH)  # its channel from the sauna's roof, 40 high
NECK, HATCH = 80.0, 50.0  # the walls around the well up to the slab; the hatch's frame on them

# the ramp: 1:12, what an elderly person or a wheelchair can take without help
SLOPE = 12.0
CURB, CLEAR = 100.0, 1000.0  # an edge a wheel cannot leave, and the way between the edges
RAMP_E = 9515.0  # the east post of the opening in the sauna's railing
RAMP_W = RAMP_E - CLEAR - 2 * CURB  # 40 clear of the down pipe at the corner of the house
RAMP_N = NOTCH
RAMP_S = RAMP_N - FLOOR * SLOPE  # 858 south of the owner's zone
RAIL, LOW_RAIL = 900.0, 650.0  # two handrails on both sides
GUARD = 1000.0  # the height of the sauna's railing

#: The plain names of the materials, as the owner's own files call them.
MATERIALS = {
    "concrete": "Бетон",
    "fill": "Песчано-гравийная смесь",
    "gravel": "Щебень",
    "screed": "Стяжка цементная",
    "travertine": "Травертин",
    "dark_metal": "Сталь",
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


def without(
    rect: tuple[float, float, float, float], hole: tuple[float, float, float, float]
) -> list[tuple[float, float, float, float]]:
    """A rectangle in plan (west, south, east, north) around a hole in it, as four pieces."""
    w, s, e, n = rect
    hw, hs, he, hn = hole
    return [(w, s, e, hs), (w, hn, e, n), (w, hs, hw, hn), (he, hs, e, hn)]


def slope(
    element: str, group: str, mat: str, xa: float, xb: float, poly: list[tuple[float, float]],
    **more: Any,
) -> None:  # fmt: skip
    """A polygon in the plane y–z pushed along x."""
    parts.append(
        {
            "element": element, "group": group, "mat": mat, "axis": "x",
            "poly": [[round(Y0 + y, 1), round(z, 1)] for y, z in poly],
            "y0": round(X0 + xa, 1), "y1": round(X0 + xb, 1), **more,
        }
    )  # fmt: skip


def fence(element: str, xa: float, ya: float, xb: float, yb: float) -> None:
    """A railing as the sauna's: two rails, posts at the ends, bars no more than 110 apart."""
    where, mat, more = "Ограждения", "dark_metal", {"ifc": "IfcRailing"}
    along_x = xb - xa > yb - ya
    long = (xb - xa) if along_x else (yb - ya)
    for low in (60.0, GUARD - 40):
        box(element, where, mat, xa, ya, FLOOR + low, xb, yb, FLOOR + low + 40, **more)
    for d in (0.0, long - 40):
        for za, zb in ((0.0, 60.0), (100.0, GUARD - 40)):
            u, v = (xa + d, ya) if along_x else (xa, ya + d)
            box(element, where, mat, u, v, FLOOR + za, u + 40, v + 40, FLOOR + zb, **more)
    count = max(1, round((long - 80) / 110) - 1)
    for n in range(1, count + 1):
        d = 40 + (long - 80) * n / (count + 1) - 8
        u, v = (xa + d, ya + 12) if along_x else (xa + 12, ya + d)
        box(element, where, mat, u, v, FLOOR + 100, u + 16, v + 16, FLOOR + GUARD - 40, **more)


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


def build() -> dict[str, Any]:
    under = FLOOR - PAVE - BED  # the top of the slab
    top = RUN  # where the level part begins in the west

    # the podium: a slab on compacted fill, travertine on top, as the pool's terrace; the
    # veranda's base holds it in the south, the kerb of the terrace and the sauna's platform in
    # the north, the wall of the ramp in the east
    base, floor = "Фундамент", "Полы"
    kerb = "Борт подиума, бетон 200"
    a, b = top + FACE, EAST - KERB  # behind the stone of the flight; before the sauna's platform
    c = VERANDA_EAST  # a corner 265 wide is left between the veranda and the ramp
    box(kerb, base, "concrete", a, SOUTH, -300, a + KERB, D, under)  # to the lawn
    box(kerb, base, "concrete", b, NOTCH, -300, EAST, D, under)  # to the sauna's platform
    box(kerb, base, "concrete", c, SOUTH + FACE, -300, RAMP_W, SOUTH + KERB, under)
    ww, ws, we, wn = WELL
    neck = (ww - NECK, ws - NECK, we + NECK, wn + NECK)
    slab = [
        (a + KERB, SOUTH, b, D),
        *without((b, SOUTH, c, NOTCH), neck),
        (c, SOUTH + KERB, RAMP_W, NOTCH),
    ]
    for x0, y0, x1, y1 in slab:
        box("Плита подиума 120", base, "concrete", x0, y0, under - SLAB, x1, y1, under)
        pieces = [(x0, y0, x1, y1, GROUND)]
        if y0 == neck[3]:  # the channel from the sauna's roof stays where it is, under the fill
            pieces = [(x0, y0, DRAIN[0], y1, GROUND), (DRAIN[0], y0, DRAIN[2], y1, 40.0), (DRAIN[2], y0, x1, y1, GROUND)]  # fmt: skip
        for u0, v0, u1, v1, low in pieces:
            box("Засыпка под плиту, уплотнённая", base, "fill", u0, v0, low, u1, v1, under - SLAB)
    for x0, y0, x1, y1 in without(neck, WELL):
        box("Горловина дренажного колодца: бетон 80, до плиты", base, "concrete", x0, y0, 50.0, x1, y1, under)  # fmt: skip
    lid = (ww - HATCH, ws - HATCH, we + HATCH, wn + HATCH)
    inside = (lid[0] + 15, lid[1] + 15, lid[2] - 15, lid[3] - 15)
    hatch = "Люк-ревизия 700 × 700 под мощение, над колодцем"
    box(hatch, base, "dark_metal", *lid[:2], under, *lid[2:], FLOOR - PAVE, ifc="IfcFurniture")
    for x0, y0, x1, y1 in without(lid, inside):
        box(hatch, base, "dark_metal", x0, y0, FLOOR - PAVE, x1, y1, FLOOR, ifc="IfcFurniture")
    for x0, y0, x1, y1 in ((a, SOUTH, EAST, D), *without((EAST, SOUTH, RAMP_W, NOTCH), lid)):
        box("Стяжка под мощение 50", base, "screed", x0, y0, under, x1, y1, FLOOR - PAVE, ifc="IfcCovering")  # fmt: skip
    stone = ((top, SOUTH, EAST, D), *without((EAST, SOUTH, RAMP_W, NOTCH), lid), inside)
    for x0, y0, x1, y1 in stone:
        box("Мощение подиума: травертин 30, противоскользящий", floor, "travertine", x0, y0, FLOOR - PAVE, x1, y1, FLOOR)  # fmt: skip
    box("Облицовка борта в углу у веранды: травертин 20", floor, "travertine", c, SOUTH, GROUND, RAMP_W, SOUTH + FACE, under, ifc="IfcCovering")  # fmt: skip

    flight("Сход на газон", "Сход на газон", 0.0, 1, SOUTH, D)

    # the ramp: a slab between two walls that stand 100 over it as edges for a wheel
    ramp = "Пандус"
    s, n, w, e = RAMP_S, RAMP_N, RAMP_W, RAMP_E

    def band(low: float, high: float) -> list[tuple[float, float]]:
        """What lies between two heights over the surface of the ramp, all along it."""
        return [(s, low), (n, FLOOR + low), (n, FLOOR + high), (s, high)]

    deep = PAVE + SLAB
    slope("Пандус: поверхность, травертин 30, шероховатый", ramp, "travertine", w + CURB, e - CURB, band(-PAVE, 0), ifc="IfcCovering")  # fmt: skip
    slope("Пандус: плита 120", ramp, "concrete", w + CURB, e - CURB, band(-deep, -PAVE), ifc="IfcFooting")  # fmt: skip
    slope("Пандус: засыпка, уплотнённая", ramp, "fill", w + CURB, e - CURB, [(s + deep * SLOPE, GROUND), (n, GROUND), (n, FLOOR - deep)], ifc="IfcFooting")  # fmt: skip
    for u in (w, e - CURB):
        wall = [(s, -300.0), (n, -300.0), (n, FLOOR + 100), (s, 100.0)]
        slope("Пандус: стенки с бортиком 100, бетон 100", ramp, "concrete", u, u + CURB, wall, ifc="IfcFooting")  # fmt: skip
        side = "Поручни пандуса с двух сторон, 900 и 650"
        mid = u + CURB / 2
        for high in (RAIL, LOW_RAIL):
            slope(side, "Ограждения", "dark_metal", mid - 20, mid + 20, band(high - 40, high), ifc="IfcRailing")  # fmt: skip
        for d in (30.0, 1505.0, 2980.0, 4455.0, 5930.0):
            foot = d / SLOPE
            for za, zb in ((100.0, LOW_RAIL - 40), (LOW_RAIL, RAIL - 40)):
                post = [(s + d, foot + za), (s + d + 40, foot + za + 40 / SLOPE), (s + d + 40, foot + zb + 40 / SLOPE), (s + d, foot + zb)]  # fmt: skip
                slope(side, "Ограждения", "dark_metal", mid - 20, mid + 20, post, ifc="IfcRailing")

    # the one place where a drop of half a metre is left open: the corner by the veranda
    fence("Ограждение в углу у веранды, высота 1000", c, SOUTH, w, SOUTH + 40)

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
