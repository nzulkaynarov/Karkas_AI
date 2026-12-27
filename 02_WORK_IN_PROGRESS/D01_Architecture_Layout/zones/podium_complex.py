"""Third draft of the zone «Лестничный подиум»: the owner's own outline, under the sauna's deck.

On 27.12 the owner drew the podium anew in their editor as one plain volume: a walk level with
the floor of the old house (z = 500) from the porch of the new house past the veranda and the
pool to the east fence, one step 250 high on the west and the south, a ramp down to the south
between the veranda and the fence. Their words: the deck of the podium and of the whole pool
complex with the sauna is one and the same. This file keeps that outline to the millimetre and
says what it is made of: the sauna's deck (thermo-ash boards on joists) over a slab on
compacted fill. The part of the volume that lies inside the plinth of the new house is left
out: nothing of it is seen. No railing: the owner took them out. Lengths in mm, in the frame of
the plot (x east, y north).
Run: python podium_complex.py <out.json>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

Box = tuple[float, float, float, float]  # west, south, east, north

X0, Y0 = 10840.0, 10310.0  # south-west corner of the owner's volume
W, D = 19060.0, 6490.0  # the volume in plan
GROUND, LOW, FLOOR = 0.0, 250.0, 500.0

# the owner's outline
TOP: tuple[Box, Box] = ((18725.0, 13908.0, 29900.0, 16800.0), (14680.0, 15260.0, 18725.0, 16800.0))
TREADS: tuple[Box, Box] = ((18425.0, 13908.0, 18725.0, 14960.0), (10840.0, 14960.0, 18725.0, 15260.0))  # fmt: skip
RAMP: Box = (26400.0, 10310.0, 28900.0, 13908.0)  # rises to the north
VERANDA_EAST = 26175.0  # the veranda's base holds the podium's south side up to here
HOUSE_DECK_EAST = 16140.0  # the new house's own deck lies north of the podium up to here

# the deck, as the sauna's [ASSUMPTION: board 28 × 140 on aluminium joists 40 × 60 on supports]
BOARD, JOIST, PITCH, JOIST_W = 28.0, 52.0, 400.0, 60.0
SLAB, KERB = 120.0, 200.0  # as the terrace of the pool
UNDER = FLOOR - BOARD - JOIST  # the top of the slab
WALL = 100.0  # the side walls of the ramp

#: The plain names of the materials, as the owner's own files call them.
MATERIALS = {
    "concrete": "Бетон",
    "fill": "Песчано-гравийная смесь",
    "gravel": "Щебень",
    "decking": "Термоясень",
    "alu": "Алюминий",
}

parts: list[dict[str, Any]] = []


def box(
    element: str, group: str, mat: str,
    xa: float, ya: float, za: float, xb: float, yb: float, zb: float, **more: Any,
) -> None:  # fmt: skip
    """A box by its corners; the polygon lies in the plane x–z and is pushed along y."""
    poly = [[xa, za], [xb, za], [xb, zb], [xa, zb]]
    parts.append({"element": element, "group": group, "mat": mat, "poly": poly, "y0": ya, "y1": yb, **more})  # fmt: skip


def slope(
    element: str, group: str, mat: str, xa: float, xb: float, poly: list[tuple[float, float]],
    **more: Any,
) -> None:  # fmt: skip
    """A polygon in the plane y–z pushed along x."""
    parts.append(
        {
            "element": element, "group": group, "mat": mat, "axis": "x",
            "poly": [[round(y, 1), round(z, 1)] for y, z in poly], "y0": xa, "y1": xb, **more,
        }
    )  # fmt: skip


def joists(element: str, group: str, area: Box, za: float, zb: float) -> None:
    """Joists across the boards (the boards run east–west), one every PITCH or closer."""
    w, s, e, n = area
    count = max(2, round((e - w - JOIST_W) / PITCH) + 1)
    for k in range(count):
        x = w + (e - w - JOIST_W) * k / (count - 1)
        box(element, group, "alu", x, s, za, x + JOIST_W, n, zb, ifc="IfcBeam")


def build() -> dict[str, Any]:
    (aw, as_, ae, an), (bw, bs, be, bn) = TOP
    (s1w, s1s, s1e, s1n), (s2w, s2s, s2e, s2n) = TREADS
    rw, rs, re, rn = RAMP
    face = BOARD  # a board on every open upright side

    # the deck, level with the floor of the house, and the joists under it
    floor = "Полы"
    deck = "Настил подиума: доска террасная 28 × 140, термоясень, как у сауны"
    for w, s, e, n in TOP:
        box(deck, floor, "decking", w, s, FLOOR - BOARD, e, n, FLOOR, ifc="IfcSlab")
    lags = "Лаги настила 40 × 60 на регулируемых опорах, шаг 400"
    joists(lags, floor, (aw + face + 30, as_ + face, ae - 30, an - 10), UNDER, FLOOR - BOARD)
    joists(lags, floor, (bw + 30, bs + face, be - 30, bn - 10), UNDER, FLOOR - BOARD)
    side = "Доска на торцах подиума: термоясень 28"
    box(side, floor, "decking", aw, as_, LOW, aw + face, bs + face, UNDER + JOIST, ifc="IfcCovering")  # fmt: skip
    box(side, floor, "decking", bw, bs, LOW, be, bs + face, UNDER + JOIST, ifc="IfcCovering")
    for w, e in ((VERANDA_EAST, rw), (re, ae)):  # the two open pieces of the south side
        box(side, floor, "decking", w, as_, GROUND, e, as_ + face, UNDER + JOIST, ifc="IfcCovering")  # fmt: skip

    # what holds it: a kerb on the open sides, a slab on compacted fill inside
    base = "Фундамент"
    kerb = "Борт подиума, бетон 200"
    low, k = -300.0, KERB
    box(kerb, base, "concrete", aw + face, as_, low, aw + face + k, bs + face + k, UNDER)
    box(kerb, base, "concrete", bw, bs + face, low, aw + face, bs + face + k, UNDER)
    box(kerb, base, "concrete", bw, bn - k, low, HOUSE_DECK_EAST, bn, UNDER)  # to the house's deck
    box(kerb, base, "concrete", VERANDA_EAST, as_ + face, low, ae, as_ + face + k, UNDER)
    box(kerb, base, "concrete", rw, as_, low, re, as_ + face, UNDER)  # the head of the ramp
    box(kerb, base, "concrete", ae - k, as_ + face + k, low, ae, an, UNDER)  # along the fence
    inside: list[Box] = [
        (aw + face + k, as_ + face + k, ae - k, an),
        (aw + face + k, as_, VERANDA_EAST, as_ + face + k),
        (bw, bs + face + k, aw + face + k, bn - k),
        (HOUSE_DECK_EAST, bn - k, aw + face + k, bn),
    ]
    for w, s, e, n in inside:
        box("Плита подиума 120", base, "concrete", w, s, UNDER - SLAB, e, n, UNDER)
        box("Засыпка под плиту, уплотнённая", base, "fill", w, s, GROUND, e, n, UNDER - SLAB)

    # the one step, 250 and 250: concrete under the same board
    step = "Ступень"
    top = LOW - BOARD
    tread = "Ступень: проступь 300, доска термоясень 28"
    for w, s, e, n in TREADS:
        box(tread, step, "decking", w, s, top, e, n, LOW, ifc="IfcCovering")
    riser = "Ступень: подступёнок, доска термоясень 28"
    box(riser, step, "decking", s1w, s1s, GROUND, s1w + face, s1n, top, ifc="IfcCovering")
    box(riser, step, "decking", s2w, s2s, GROUND, s1w + face, s2s + face, top, ifc="IfcCovering")
    box(riser, step, "decking", s2w, s2s + face, GROUND, s2w + face, s2n, top, ifc="IfcCovering")
    body = "Ступень: бетон"
    box(body, step, "concrete", s1w + face, s1s, -150, s1e, s2s + face, top, ifc="IfcStair")
    box(body, step, "concrete", s2w + face, s2s + face, -150, s2e, s2n, top, ifc="IfcStair")
    for w, s, e, n in TREADS:
        box("Ступень: подготовка, щебень 150", step, "gravel", w, s, -300, e, n, -150, ifc="IfcFooting")  # fmt: skip

    # the ramp: the same board laid across the way, on joists along the slope
    ramp = "Пандус"
    run = rn - rs

    def band(za: float, zb: float) -> list[tuple[float, float]]:
        """What lies between two heights over the surface of the ramp, all along it."""
        return [(rs, za), (rn, FLOOR + za), (rn, FLOOR + zb), (rs, zb)]

    under = BOARD + JOIST
    slope("Пандус: настил, доска термоясень 28 поперёк хода, с противоскользящими вставками", ramp, "decking", rw, re, band(-BOARD, 0), ifc="IfcCovering")  # fmt: skip
    count = round((re - rw - 2 * WALL - JOIST_W) / PITCH) + 1
    for n in range(count):
        x = rw + WALL + (re - rw - 2 * WALL - JOIST_W) * n / (count - 1)
        slope("Пандус: лаги 40 × 60 по уклону, шаг 400", ramp, "alu", x, x + JOIST_W, band(-under, -BOARD), ifc="IfcBeam")  # fmt: skip
    slope("Пандус: плита 120", ramp, "concrete", rw + WALL, re - WALL, band(-under - SLAB, -under), ifc="IfcFooting")  # fmt: skip
    deep = under + SLAB
    slope("Пандус: засыпка, уплотнённая", ramp, "fill", rw + WALL, re - WALL, [(rs + deep * run / FLOOR, GROUND), (rn, GROUND), (rn, FLOOR - deep)], ifc="IfcFooting")  # fmt: skip
    for x in (rw, re - WALL):
        wall = [(rs, -300.0), (rn, -300.0), (rn, FLOOR - BOARD), (rs, -BOARD)]
        slope("Пандус: стенки, бетон 100", ramp, "concrete", x, x + WALL, wall, ifc="IfcFooting")

    return {
        "title": "Лестничный подиум",
        "origin": [X0, Y0],
        "size": [W, D],
        "floor": FLOOR,
        "ground": GROUND,
        "materials": MATERIALS,
        "ramp": {"run": run, "rise": FLOOR, "one_in": round(run / FLOOR, 1), "width": re - rw},
        "deck_m2": round(sum((e - w) * (n - s) for w, s, e, n in TOP) / 1e6, 1),
        "parts": parts,
    }


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(
        json.dumps(build(), ensure_ascii=False, indent=1), encoding="utf-8"
    )
