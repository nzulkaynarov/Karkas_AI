"""First draft of the canopy over the open balcony of the new house.

The owner's words of 27.12: the balcony of the upper floor is open, it needs a canopy, an awning
or one of Lexan, or the rain and the snow lie on its floor and run down the facade. Lexan is
taken: an awning has to be rolled up in wind and under snow, that is exactly when it is needed.

A frame on the west wall and on two posts at the open corners, sheets of polycarbonate over it,
one fall to the east into a gutter; the down pipe goes along the corner post and the corner of
the house into the channel at the step of the podium. Lengths in mm, in the frame of the plot
(x east, y north, z = 0 the ground); the floor of the balcony is at 3680.
Run: python balcony_canopy.py <out.json>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

WALL_W, NORTH = 10870.0, 17640.0  # the finished west wall; the cut edge of the roof in the north
EAST, SOUTH = 14640.0, 15300.0  # the edges of the balcony
OVER = 350.0  # the canopy goes out over the open edges
FLOOR, HIGH, FALL = 3680.0, 6620.0, 0.08  # the top of the sheets at the wall
SHEET, RAFTER, BEAM, POST = 8.0, 80.0, 100.0, 80.0
E1, S1 = EAST + OVER, SOUTH - OVER
MATERIALS = {
    "glass": "Поликарбонат монолитный 8 мм, прозрачный",
    "dark_metal": "Алюминий, графит",
    "pvc_pipe": "ПВХ труба",
}
parts: list[dict[str, Any]] = []


def top(x: float) -> float:
    return HIGH - (x - WALL_W) * FALL


def add(element: str, mat: str, axis: str, poly: list[tuple[float, float]], a: float, b: float, ifc: str) -> None:  # fmt: skip
    parts.append({"element": element, "group": "Балкон", "mat": mat, "axis": axis, "poly": [[round(u, 1), round(v, 1)] for u, v in poly], "y0": round(a, 1), "y1": round(b, 1), "ifc": ifc})  # fmt: skip


def bar(element: str, mat: str, w: float, s: float, e: float, n: float, za: float, zb: float, ifc: str) -> None:  # fmt: skip
    add(element, mat, "y", [(w, za), (e, za), (e, zb), (w, zb)], s, n, ifc)


def sloped(element: str, mat: str, s: float, n: float, below: float, thick: float, ifc: str) -> None:  # fmt: skip
    """A body along the fall, from the wall to the east edge, `below` under the sheets' top."""
    a, b = top(WALL_W) - below, top(E1) - below
    add(element, mat, "y", [(WALL_W, a - thick), (E1, b - thick), (E1, b), (WALL_W, a)], s, n, ifc)


def build() -> dict[str, Any]:
    metal = "dark_metal"
    frame = "Козырёк балкона: каркас"
    width = (NORTH - S1) / 3
    for k in range(3):  # sheets with a joint of 10 on a rafter
        sloped("Козырёк балкона: поликарбонат 8 мм", "glass", S1 + k * width, S1 + (k + 1) * width - 10, 0, SHEET, "IfcRoof")  # fmt: skip
    for k in range(7):  # rafters every 440
        y = S1 + (NORTH - S1 - 40) * k / 6
        sloped(frame, metal, y, y + 40, SHEET, RAFTER, "IfcBeam")
    under = SHEET + RAFTER
    bar(frame, metal, WALL_W, S1, WALL_W + 60, NORTH, top(WALL_W + 60) - under - BEAM, top(WALL_W + 60) - under, "IfcBeam")  # fmt: skip
    beam = top(EAST) - under
    bar(frame, metal, EAST - POST, S1, EAST, NORTH, beam - BEAM, beam, "IfcBeam")
    for y in (SOUTH, NORTH - POST):  # inside the railing, on the edge beam of the balcony
        bar("Козырёк балкона: стойка 80 × 80", metal, EAST - POST, y, EAST, y + POST, FLOOR, beam - BEAM, "IfcColumn")  # fmt: skip
    z = top(E1) - 10
    bar("Козырёк балкона: жёлоб", metal, E1 - 20, S1, E1 + 90, NORTH, z - 100, z, "IfcPipeSegment")
    # the down pipe: back from the gutter to the corner, down along it, into the channel
    spout = "Козырёк балкона: водосточная труба Ø80"
    x, y = EAST + 110, SOUTH - 110  # past the railing, clear of the corner of the wall
    bar(spout, metal, x - 40, y - 40, x + 40, y + 40, -60, z - 100, "IfcPipeSegment")
    run = [(14960.0 - 100, -145.0), (y + 40, -140.0), (y + 40, -60.0), (14960.0 - 100, -65.0)]
    add(spout, "pvc_pipe", "x", run, x - 40, x + 40, "IfcPipeSegment")
    return {
        "title": "Козырёк балкона", "origin": [WALL_W, S1], "size": [E1 - WALL_W, NORTH - S1],
        "floor": FLOOR, "ground": 0.0, "materials": MATERIALS, "parts": parts,
        "cover_m2": round((E1 - WALL_W) * (NORTH - S1) / 1e6, 1),
        "clear": [round(top(WALL_W + 60) - under - BEAM - FLOOR), round(beam - BEAM - FLOOR)],
    }  # fmt: skip


if __name__ == "__main__":
    zone = build()
    Path(sys.argv[1]).write_text(json.dumps(zone, ensure_ascii=False, indent=1), encoding="utf-8")
    print({k: v for k, v in zone.items() if k not in ("parts", "materials")}, len(zone["parts"]))
