"""Draft of the zone «Бассейный комплекс», layout B: one description, every file is made from it.

The basin lies across the zone, a 3.8 m terrace between the water and the summer kitchen.
Everything is a prism: a polygon in the plane x–z pushed along y. Lengths in mm, in the frame
of the plot (x east, y north); the clean floor of the old house stands at z = 500, and the
terrace is level with it. Nothing outside the owner's zone is drawn or moved.
Run: python pool_complex.py <out.json>
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

X0, Y0 = 16140.0, 16800.0  # south-west corner of the owner's zone
W, L = 8000.0, 8000.0  # the owner's zone in plan
GROUND, FLOOR = 0.0, 500.0

# the basin of the earlier concept, in the clear [ASSUMPTION: 3.5 × 7.0 m, water 1.40 m]
U0, U1 = 300.0, 7300.0  # along x: 700 mm of paving is left to the sauna's decking strip
V0, V1 = 700.0, 4200.0  # along y: 700 mm to the podium, 3800 mm of terrace to the kitchen
WATER = FLOOR - 100.0  # a skimmer pool: the water stands 100 mm under the coping
DEPTH = 1400.0
BOTTOM = WATER - DEPTH
SHELL = 250.0  # walls and bottom of the basin, reinforced concrete [ASSUMPTION: by the engineer]
COPING, COPING_T = 300.0, 50.0  # the stone around the water
PAVE, BED = 30.0, 50.0  # travertine on its bed
SLAB = 120.0  # the slab of the terrace on compacted fill
KERB = 200.0  # the edge that holds the fill on the free sides
TREAD, RISER, TREADS = 300.0, 280.0, 4  # the steps across the east end

#: The plain names of the materials, as the owner's own files call them.
MATERIALS = {
    "concrete": "Бетон",
    "fill": "Песчано-гравийная смесь",
    "screed": "Стяжка цементная",
    "travertine": "Травертин",
    "mosaic": "Мозаика стеклянная",
    "steel": "Нержавеющая сталь",
    "plastic": "Пластик ABS",
    "wood": "Термоясень",
    "pvc": "ПВХ-ламели покрытия",
    "water": "Вода",
    "cloth": "Уличная ткань",
}

parts: list[dict[str, Any]] = []


def prism(
    element: str, group: str, mat: str, poly: list[tuple[float, float]], ya: float, yb: float,
    **more: Any,
) -> None:  # fmt: skip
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


def ring(
    element: str, group: str, mat: str,
    inner: tuple[float, float, float, float], outer: tuple[float, float, float, float],
    za: float, zb: float, **more: Any,
) -> None:  # fmt: skip
    """A frame between two rectangles in plan (west, south, east, north), as four boxes."""
    iw, is_, ie, in_ = inner
    ow, os_, oe, on = outer
    box(element, group, mat, ow, os_, za, oe, is_, zb, **more)  # south
    box(element, group, mat, ow, in_, za, oe, on, zb, **more)  # north
    box(element, group, mat, ow, is_, za, iw, in_, zb, **more)  # west
    box(element, group, mat, ie, is_, za, oe, in_, zb, **more)  # east


def around(
    element: str, group: str, mat: str, hole: tuple[float, float, float, float],
    za: float, zb: float, edge: float = 0.0, **more: Any,
) -> None:  # fmt: skip
    """The zone without a rectangle (west, south, east, north), `edge` in from the free sides."""
    hw, hs, he, hn = hole
    box(element, group, mat, edge, edge, za, W, hs, zb, **more)  # south of it
    box(element, group, mat, edge, hn, za, W, L - edge, zb, **more)  # north of it
    if hw > edge:
        box(element, group, mat, edge, hs, za, hw, hn, zb, **more)  # west of it
    box(element, group, mat, he, hs, za, W, hn, zb, **more)  # east of it, to the sauna's strip


def build() -> dict[str, Any]:
    clear = (U0, V0, U1, V1)
    shell = (U0 - SHELL, V0 - SHELL, U1 + SHELL, V1 + SHELL)
    stone = (U0 - COPING, V0 - COPING, U1 + COPING, V1 + COPING)
    top = FLOOR - COPING_T  # the walls of the basin end under the coping
    under = FLOOR - PAVE - BED  # the top of the terrace's slab
    assert stone[0] >= 0 and stone[2] <= W, "the coping leaves the zone"
    assert WATER - RISER * (TREADS + 1) == BOTTOM, "the steps do not reach the bottom"

    # the basin
    base, fin = "Фундамент", "Чаша"
    box("Чаша: дно, железобетон 250", base, "concrete", shell[0], shell[1], BOTTOM - SHELL, shell[2], shell[3], BOTTOM)  # fmt: skip
    ring("Чаша: стены, железобетон 250", base, "concrete", clear, shell, BOTTOM, top)
    lining = 10.0
    box("Отделка чаши: мозаика, дно", fin, "mosaic", U0, V0, BOTTOM, U1, V1, BOTTOM + lining, ifc="IfcCovering")  # fmt: skip
    inside = (U0 + lining, V0 + lining, U1 - lining, V1 - lining)
    ring("Отделка чаши: мозаика, стены", fin, "mosaic", inside, clear, BOTTOM + lining, top, ifc="IfcCovering")  # fmt: skip
    steps = [(U1 - lining - TREAD * TREADS, BOTTOM + lining), (U1 - lining, BOTTOM + lining)]
    for k in range(TREADS):  # from the east wall down to the bottom
        z = WATER - RISER * (k + 1)
        steps += [(U1 - lining - TREAD * k, z), (U1 - lining - TREAD * (k + 1), z)]
    prism("Ступени чаши: 4 проступи по 300, подступёнок 280", fin, "concrete", steps, V0 + lining, V1 - lining, ifc="IfcStair")  # fmt: skip
    for n, u in enumerate((2300.0, 4900.0), 1):  # skimmers in the south wall, at the water line
        box(f"Скиммер {n}", fin, "plastic", u - 150, V0 + lining, WATER - 150, u + 150, V0 + lining + 15, WATER + 50)  # fmt: skip
    for n, u in enumerate((1500.0, 3500.0, 5300.0), 1):  # the water comes back opposite
        box(f"Форсунка возвратная {n}", fin, "plastic", u - 40, V1 - lining - 10, WATER - 440, u + 40, V1 - lining, WATER - 360)  # fmt: skip
    for n, u in enumerate((2100.0, 4500.0), 1):  # lights under the terrace, looking away from it
        box(f"Прожектор подводный 12 В {n}", fin, "steel", u - 80, V1 - lining - 20, WATER - 680, u + 80, V1 - lining, WATER - 520)  # fmt: skip
    box("Донный слив", fin, "plastic", 3000, V0 + 1650, BOTTOM + lining, 3250, V0 + 1900, BOTTOM + lining + 10)  # fmt: skip
    # the water is the setting of the object: seen in every view, never counted or ordered
    box("Вода бассейна", "Вокруг", "water", U0 + lining, V0 + lining, BOTTOM + lining, U1 - lining, V1 - lining, WATER)  # fmt: skip

    # the terrace: a slab on compacted fill inside an edge, travertine on top
    kerb = "Борт площадки, бетон 200"
    box(kerb, base, "concrete", 0, 0, -300, W, KERB, under)  # to the podium
    box(kerb, base, "concrete", 0, L - KERB, -300, W, L, under)  # to the summer kitchen
    box(kerb, base, "concrete", 0, KERB, -300, KERB, shell[1], under)  # to the lawn
    box(kerb, base, "concrete", 0, shell[3], -300, KERB, L - KERB, under)
    around("Засыпка под плиту площадки, уплотнённая", base, "fill", shell, GROUND, under - SLAB, KERB)  # fmt: skip
    around("Плита площадки 120", base, "concrete", shell, under - SLAB, under, KERB)
    around("Стяжка под мощение 50", base, "screed", stone, under, FLOOR - PAVE, ifc="IfcCovering")  # fmt: skip
    around("Мощение площадки: травертин 30, противоскользящий", "Полы", "travertine", stone, FLOOR - PAVE, FLOOR)  # fmt: skip
    ring("Бортовой камень чаши: травертин 300 × 50", "Полы", "travertine", clear, stone, top, FLOOR)  # fmt: skip

    # the cover: slats that roll into a bench at the west end; in the file it is rolled up,
    # so the water is seen, and it is ordered as one thing made to the size of the basin
    cover = "Покрытие"
    roll = [(155 + 110 * math.cos(math.radians(a)), FLOOR + 200 + 110 * math.sin(math.radians(a))) for a in range(0, 360, 30)]  # fmt: skip
    prism("Покрытие-жалюзи автоматическое 7,0 × 3,5 м, свёрнуто в скамье", cover, "pvc", roll, V0, V1, ifc="IfcFurniture")  # fmt: skip
    box("Короб ролеты покрытия, скамья 400", cover, "wood", 20, V0 - 150, FLOOR, 290, V1 + 150, FLOOR + 400, ifc="IfcFurniture")  # fmt: skip
    # the handrail at the steps, on the coping of the south side
    rail = "Поручень у ступеней Ø40"
    for u in (U1 - TREAD * TREADS + 100, U1 - 100):
        box(rail, fin, "steel", u - 20, V0 - 170, FLOOR, u + 20, V0 - 130, FLOOR + 900, ifc="IfcRailing")  # fmt: skip
    box(rail, fin, "steel", U1 - TREAD * TREADS + 80, V0 - 170, FLOOR + 860, U1 - 80, V0 - 130, FLOOR + 900, ifc="IfcRailing")  # fmt: skip

    # for scale only, never in the file: four loungers and a table on the terrace
    for i in range(4):
        u = 500 + i * 950
        box("Лежак", "Вокруг", "wood", u, V1 + 900, FLOOR + 250, u + 700, V1 + 2900, FLOOR + 300, render_only=True)  # fmt: skip
        box("Лежак", "Вокруг", "cloth", u + 30, V1 + 930, FLOOR + 300, u + 670, V1 + 2870, FLOOR + 350, render_only=True)  # fmt: skip
        for du, dv in ((40, 60), (620, 60), (40, 1900), (620, 1900)):
            box("Лежак", "Вокруг", "wood", u + du, V1 + 900 + dv, FLOOR, u + du + 40, V1 + 940 + dv, FLOOR + 250, render_only=True)  # fmt: skip
    box("Стол", "Вокруг", "wood", 4900, V1 + 1500, FLOOR + 710, 6900, V1 + 2500, FLOOR + 750, render_only=True)  # fmt: skip
    for du, dv in ((60, 60), (1900, 60), (60, 900), (1900, 900)):
        box("Стол", "Вокруг", "wood", 4900 + du, V1 + 1500 + dv, FLOOR, 4940 + du, V1 + 1540 + dv, FLOOR + 710, render_only=True)  # fmt: skip

    return {
        "title": "Бассейный комплекс",
        "origin": [X0, Y0],
        "size": [W, L],
        "floor": FLOOR,
        "ground": GROUND,
        "materials": MATERIALS,
        "basin": {
            "clear": [X0 + U0, Y0 + V0, X0 + U1, Y0 + V1],
            "water": WATER,
            "bottom": BOTTOM,
            "depth": DEPTH,
            "water_m3": round((U1 - U0) * (V1 - V0) * DEPTH / 1e9, 1),
        },
        "parts": parts,
    }


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(
        json.dumps(build(), ensure_ascii=False, indent=1), encoding="utf-8"
    )
