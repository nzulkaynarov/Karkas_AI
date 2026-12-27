"""Draft of the zone «Летняя кухня с мангалом», layout B: one description, every file from it.

The hearth stands at the west end with its own hoods, the worktop line runs east of it along
the fence, a table for eight stands beside them. One canopy that carries on the roof edge of
the sauna covers the whole zone (the owner, 27.12: the rain must not fall on the grill); the
flues of the hearth go up through its roof. Lengths in mm, in the frame of the plot (x east, y north); the floor
is level with the pool's terrace and the clean floor of the old house, z = 500. Nothing
outside the owner's zone is drawn or moved.
Run: python kitchen_complex.py <out.json>
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

X0, Y0 = 16140.0, 24800.0  # south-west corner of the owner's zone
W, D = 8000.0, 2900.0  # the owner's zone in plan
GROUND, FLOOR = 0.0, 500.0
PAVE, BED, SLAB, KERB = 30.0, 50.0, 120.0, 200.0  # as the terrace of the pool
# the line along the fence [ASSUMPTION: every width below is mine, none was given]
SHIFT = 600.0  # the grill stands 3.0 m from the corner of the new house at its place A
DEPTH = 700.0  # of the hearth and of the worktop
GRILL, CAULDRON, PREP, SINK, FRIDGE = 1400.0, 700.0, 900.0, 700.0, 700.0
HOT = SHIFT + GRILL + CAULDRON  # where the hearth ends and the worktop begins
END = HOT + PREP + SINK + FRIDGE  # where the line ends
TOP = 900.0  # the working height above the floor
SCREEN, SCREEN_H = 120.0, 1800.0  # the wall between the line and the fence
# the canopy carries on the roof edge of the sauna: 3100–3500 above the ground
EDGE0, EDGE1, EDGE = 3100.0, 3500.0, 30.0
MID = HOT + 50.0  # the posts between the hearth and the table: the canopy first ended here
CANOPY = 0.0  # its west end, 600 beyond the hearth: the rain must not fall on the grill
POST = 100.0
POSTS = (MID, W - POST, CANOPY)  # where its posts stand along the zone, a pair at each
# the owner took the two posts of the pool's side out of the plot on 27.12, and said that the
# canopies of the kitchen and of the barrel are one structure: the beam goes on into the front
# beam of the barrel's frame, which stands on a post at the corner of the sauna
TAKEN_OUT = {1, 2}
ROOF_W, ROOF_D = W + 30.0, 3100.0  # one roof with the barrel's: up to its frame, to its north edge
FRONT = 300.0  # the height of the beam over the pool's side: it spans 8.6 m
GAP = 50.0  # between a flue and the roof around it, closed by an insulated pass
FLUE, FLUE_TOP = 300.0, 4100.0  # the flues end 600 above the canopy
TABLE = (5000.0, 950.0, 2400.0, 1000.0)  # west, south, length, width: eight seats

#: The plain names of the materials, as the owner's own files call them.
MATERIALS = {
    "concrete": "Бетон",
    "fill": "Песчано-гравийная смесь",
    "screed": "Стяжка цементная",
    "travertine": "Травертин",
    "brick": "Кирпич печной полнотелый",
    "plaster": "Штукатурка под травертин",
    "stove": "Сталь чёрная жаростойкая",
    "dark_metal": "Сталь",
    "roof": "Алюминий",
    "wood_light": "Термососна",
    "stone_dark": "Керамогранит",
    "steel": "Нержавеющая сталь",
    "wood": "Термоясень",
    "membrane": "Кровельная мембрана",
    "white": "Холодильное оборудование",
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


def upright(
    element: str, group: str, mat: str, x: float, y: float, r: float, za: float, zb: float,
    **more: Any,
) -> None:  # fmt: skip
    """A round body standing upright: a polygon in plan pushed along z."""
    ring = [(x + r * math.cos(math.radians(a)), y + r * math.sin(math.radians(a))) for a in range(0, 360, 30)]  # fmt: skip
    parts.append(
        {
            "element": element, "group": group, "mat": mat, "axis": "z",
            "poly": [[round(X0 + u, 1), round(Y0 + v, 1)] for u, v in ring],
            "y0": round(za, 1), "y1": round(zb, 1), **more,
        }
    )  # fmt: skip


def build() -> dict[str, Any]:
    under = FLOOR - PAVE - BED  # the top of the slab
    back = D - SCREEN  # the face of the screen that looks at the kitchen
    front = back - DEPTH  # the front edge of the line
    assert TABLE[0] >= END and TABLE[0] + TABLE[2] <= W, "the line and the table do not fit"

    # the platform: a slab on compacted fill inside an edge, travertine on top, as the pool's;
    # the pool's own edge holds the south side, the sauna's decking the east
    base = "Фундамент"
    kerb = "Борт площадки, бетон 200"
    box(kerb, base, "concrete", 0, 0, -300, KERB, D, under)  # to the lawn
    box(kerb, base, "concrete", KERB, D - KERB, -300, W, D, under)  # to the fence
    box("Засыпка под плиту, уплотнённая", base, "fill", KERB, 0, GROUND, W, D - KERB, under - SLAB)  # fmt: skip
    box("Плита площадки 120", base, "concrete", KERB, 0, under - SLAB, W, D - KERB, under)
    box("Стяжка под мощение 50", base, "screed", 0, 0, under, W, D, FLOOR - PAVE, ifc="IfcCovering")  # fmt: skip
    box("Мощение: травертин 30, противоскользящий", "Полы", "travertine", 0, 0, FLOOR - PAVE, W, D, FLOOR)  # fmt: skip

    # the screen between the line and the fence: brick, plastered as the sauna's wall
    line = "Кухня"
    # (the north-west post of the canopy stands in its plane, the brick ends on both sides of it)
    for a, b in ((SHIFT, MID), (MID + POST, END)):
        box("Экран за линией: кирпич 120, высота 1800", line, "brick", a, back, FLOOR, b, D, FLOOR + SCREEN_H, ifc="IfcWall")  # fmt: skip
    box("Отделка экрана: штукатурка под травертин", line, "plaster", HOT, back - 15, FLOOR + TOP, END, back, FLOOR + SCREEN_H, ifc="IfcCovering")  # fmt: skip
    box("Отделка экрана за очагом: штукатурка жаростойкая под травертин", line, "plaster", SHIFT, back - 15, FLOOR + 850, HOT, back, FLOOR + SCREEN_H, ifc="IfcCovering")  # fmt: skip
    for a, b in ((SHIFT - 15, SHIFT), (END, END + 15)):  # the ends of the screen
        box("Отделка экрана: штукатурка под травертин", line, "plaster", a, back, FLOOR, b, D, FLOOR + SCREEN_H, ifc="IfcCovering")  # fmt: skip

    # the hearth: a brick body with a steel grill let into it, a place for a cauldron beside it
    hot = "Очаг"
    g0, g1, c1 = SHIFT, SHIFT + GRILL, HOT
    arch = [(g0, FLOOR), (g1, FLOOR), (g1, FLOOR + 850), (g0, FLOOR + 850)]
    prism("Мангал: корпус, кирпич, 1400 × 700 × 850", hot, "brick", arch, front, back, ifc="IfcChimney")  # fmt: skip
    box("Мангал: вставка стальная 1000 × 400", hot, "stove", g0 + 200, front + 150, FLOOR + 850, g1 - 200, front + 550, FLOOR + 1000, ifc="IfcFurniture")  # fmt: skip
    box("Очаг под казан: корпус, кирпич, 700 × 700 × 850", hot, "brick", g1, front, FLOOR, c1, back, FLOOR + 850, ifc="IfcChimney")  # fmt: skip
    upright("Казан Ø500 на стальной плите", hot, "stove", (g1 + c1) / 2, front + 350, 250, FLOOR + 850, FLOOR + 1000, ifc="IfcFurniture")  # fmt: skip
    clad = "Облицовка очага: штукатурка жаростойкая под травертин"
    box(clad, hot, "plaster", g0 - 15, front - 15, FLOOR, c1, front, FLOOR + 850, ifc="IfcCovering")  # fmt: skip
    box(clad, hot, "plaster", g0 - 15, front, FLOOR, g0, back, FLOOR + 850, ifc="IfcCovering")
    flues = [((a + b - FLUE) / 2, (a + b + FLUE) / 2) for a, b in ((g0, g1), (g1, c1))]
    fa, fb = back - 500, back - 200  # where the flues stand across the zone
    for n, (a, b) in enumerate(((g0, g1), (g1, c1)), 1):  # a hood and a flue over each fire
        mid, low, high = (a + b) / 2, FLOOR + 1650, FLOOR + 2250
        hood = [(a, low), (b, low), (mid + FLUE / 2, high), (mid - FLUE / 2, high)]
        prism(f"Зонт вытяжной стальной {n}", hot, "stove", hood, front, back, ifc="IfcFurniture")
        box(f"Дымоход стальной 300 × 300, длина 1,35 м, {n}", hot, "stove", mid - FLUE / 2, fa, high, mid + FLUE / 2, fb, FLUE_TOP, ifc="IfcFlowSegment")  # fmt: skip

    # the worktop: preparation, the sink, a fridge under the top
    p1, s1 = HOT + PREP, HOT + PREP + SINK
    box("Тумбы линии: каркас стальной, фасады графит", line, "dark_metal", HOT, front + 40, FLOOR + 100, s1, back - 15, FLOOR + TOP - 40, ifc="IfcFurniture")  # fmt: skip
    box("Цоколь линии", line, "dark_metal", HOT, front + 90, FLOOR, END, back - 15, FLOOR + 100, ifc="IfcFurniture")  # fmt: skip
    box("Столешница: керамогранит 40, 2300 × 700", line, "stone_dark", HOT, front, FLOOR + TOP - 40, END, back - 15, FLOOR + TOP, ifc="IfcFurniture")  # fmt: skip
    box("Мойка врезная 500 × 400", line, "steel", p1 + 100, front + 150, FLOOR + TOP - 5, s1 - 100, front + 550, FLOOR + TOP + 3, ifc="IfcSanitaryTerminal")  # fmt: skip
    upright("Смеситель мойки", line, "steel", p1 + 350, front + 610, 20, FLOOR + TOP, FLOOR + TOP + 320, ifc="IfcSanitaryTerminal")  # fmt: skip
    box("Холодильник подстольный уличный 600", line, "white", s1 + 50, front + 40, FLOOR + 100, END - 50, back - 15, FLOOR + TOP - 40, ifc="IfcElectricAppliance")  # fmt: skip

    # the canopy: steel posts and beams, the roof edge of the sauna carried on to the west
    roof = "Навес"
    c0 = CANOPY
    rows = (0.0, back + 10)
    for n, (u, v) in enumerate(((MID, rows[0]), (W - POST, rows[0]), (MID, rows[1]), (W - POST, rows[1]), (c0, rows[0]), (c0, rows[1])), 1):  # fmt: skip
        if n in TAKEN_OUT:
            continue
        box(f"Стойка навеса 100 × 100, {n}", roof, "dark_metal", u, v, FLOOR, u + POST, v + POST, EDGE0, ifc="IfcColumn")  # fmt: skip
    for n, v in enumerate((0.0, back + 10), 1):  # along the zone, post to post
        high = FRONT if n == 1 else 200.0
        box(f"Балка навеса 100 × {high:.0f}, {n}", roof, "dark_metal", c0, v, EDGE0 + 20, ROOF_W, v + POST, EDGE0 + 20 + high, ifc="IfcBeam")  # fmt: skip
    across = [MID + 60 + n * (W - MID - 180) / 6 for n in range(7)]  # every 0.85 m
    across += [60.0, 940.0, 1780.0]  # over the hearth, between and beside its flues
    assert all(u + 60 + GAP <= a or u >= b + GAP for u in across for a, b in flues), "a flue"
    for n, u in enumerate(across, 1):
        box(f"Прогон навеса 60 × 120, {n}", roof, "dark_metal", u, POST, EDGE0 + 220, u + 60, back + 10, EDGE0 + 340, ifc="IfcBeam")  # fmt: skip
    box("Подшив навеса: термососна", roof, "wood_light", MID + EDGE, EDGE, EDGE0, ROOF_W, ROOF_D - EDGE, EDGE0 + 20, ifc="IfcCovering")  # fmt: skip
    box("Кровля навеса: мембрана по настилу", roof, "membrane", MID + EDGE, EDGE, EDGE1 - 40, ROOF_W, ROOF_D - EDGE, EDGE1, ifc="IfcRoof")  # fmt: skip

    def pierced(name: str, mat: str, za: float, zb: float, ifc: str) -> None:
        """The canopy over the hearth, left open around the flues."""
        west, east, ya, yb = c0 + EDGE, MID + EDGE, fa - GAP, fb + GAP
        box(name, roof, mat, west, EDGE, za, east, ya, zb, ifc=ifc)
        box(name, roof, mat, west, yb, za, east, ROOF_D - EDGE, zb, ifc=ifc)
        cuts = [west, *(v for a, b in flues for v in (a - GAP, b + GAP)), east]
        for a, b in zip(cuts[::2], cuts[1::2], strict=True):
            box(name, roof, mat, a, ya, za, b, yb, zb, ifc=ifc)

    # over the fire nothing that burns: a steel sheet below, an insulated pass round each flue
    pierced("Подшив навеса над очагом: лист стальной", "dark_metal", EDGE0, EDGE0 + 20, "IfcCovering")  # fmt: skip
    pierced("Кровля навеса: мембрана по настилу", "membrane", EDGE1 - 40, EDGE1, "IfcRoof")
    for n, (a, b) in enumerate(flues, 1):
        ring = ((a - GAP, fa - GAP, b + GAP, fa), (a - GAP, fb, b + GAP, fb + GAP), (a - GAP, fa, a, fb), (b, fa, b + GAP, fb))  # fmt: skip
        for xa, ya, xb, yb in ring:
            box(f"Проходка дымохода через кровлю, утеплённая, {n}", roof, "stove", xa, ya, EDGE0, xb, yb, EDGE1 + 100, ifc="IfcCovering")  # fmt: skip
    edge = "Кромка кровли 400, графит"
    box(edge, roof, "roof", c0, 0, EDGE0, W, EDGE, EDGE1, ifc="IfcCovering")  # to the pool
    box(
        edge, roof, "roof", c0, ROOF_D - EDGE, EDGE0, W, ROOF_D, EDGE1, ifc="IfcCovering"
    )  # to the fence
    box(
        edge, roof, "roof", c0, EDGE, EDGE0, c0 + EDGE, ROOF_D - EDGE, EDGE1, ifc="IfcCovering"
    )  # to the hearth

    # one gutter for the whole canopy, behind its north edge, to the down pipe beyond the barrel
    box("Жёлоб общего навеса, уклон 3 мм/м к бочке", roof, "dark_metal", c0 + EDGE, D + 60, EDGE0 + 250, ROOF_W, D + 160, EDGE0 + 340, ifc="IfcPipeSegment")  # fmt: skip

    # the table for eight: four chairs a side, the ends left free for the way past
    seat = "Мебель"
    tx, ty, tl, tw = TABLE
    box("Стол обеденный 2400 × 1000, термоясень", seat, "wood", tx, ty, FLOOR + 710, tx + tl, ty + tw, FLOOR + 750, ifc="IfcFurniture")  # fmt: skip
    for du, dv in ((80, 80), (tl - 160, 80), (80, tw - 160), (tl - 160, tw - 160)):
        box("Стол обеденный 2400 × 1000, термоясень", seat, "dark_metal", tx + du, ty + dv, FLOOR, tx + du + 80, ty + dv + 80, FLOOR + 710, ifc="IfcFurniture")  # fmt: skip
    for n in range(8):
        u = tx + 90 + (n % 4) * 600
        south = n < 4
        v = ty - 420 if south else ty + tw - 80
        name = f"Стул уличный {n + 1}"
        box(
            name, seat, "wood", u, v, FLOOR + 420, u + 480, v + 500, FLOOR + 460, ifc="IfcFurniture"
        )
        b = v if south else v + 460
        box(name, seat, "wood", u, b, FLOOR + 460, u + 480, b + 40, FLOOR + 850, ifc="IfcFurniture")
        for du, dv in ((0, 0), (440, 0), (0, 460), (440, 460)):
            box(name, seat, "dark_metal", u + du, v + dv, FLOOR, u + du + 40, v + dv + 40, FLOOR + 420, ifc="IfcFurniture")  # fmt: skip

    return {
        "title": "Летняя кухня с мангалом",
        "origin": [X0, Y0],
        "size": [W, D],
        "floor": FLOOR,
        "ground": GROUND,
        "materials": MATERIALS,
        "line": {"from": X0 + SHIFT, "hot_to": X0 + HOT, "to": X0 + END, "front": Y0 + front},
        "canopy": [X0 + CANOPY, Y0, X0 + ROOF_W, Y0 + ROOF_D],
        "flues": [[X0 + a, Y0 + fa, X0 + b, Y0 + fb] for a, b in flues],
        "parts": parts,
    }


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(
        json.dumps(build(), ensure_ascii=False, indent=1), encoding="utf-8"
    )
