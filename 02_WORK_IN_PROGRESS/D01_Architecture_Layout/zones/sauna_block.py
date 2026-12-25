"""Draft of the zone «Сауна и хозблок»: one description, every file is made from it.

Everything is a prism: a polygon in the plane x–z pushed along y. Lengths in mm, in the
frame of the plot (x east, y north); the clean floor of the old house stands at z = 500.
Run: python sauna_block.py <out.json>
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

X0, Y0 = 24940.0, 16800.0  # south-west outer corner of the owner's zone
W, L = 4000.0, 8000.0  # the owner's zone in plan
GROUND, FLOOR = 0.0, 500.0
TOP = (
    3500.0  # top of the roof slab: floor + ceiling 2600 + edge 400 (the owner's volume allows 3754)
)
HEAD = 2600.0  # one head line for every opening of the facade: the underside of the roof slab
SLAT, PITCH = 40.0, 100.0  # the wooden screen of the service part
OUT, IN = 300.0, 100.0  # outer wall, partition
CEILING = 2600.0  # from the floor
ROOF_T = 250.0  # the flat roof with its insulation
WALK = 800.0  # the strip between the pool's platform and this zone
TERRACE, TO_FENCE = 3100.0, 860.0  # from the north wall and from the east wall to the fences

# rooms from the south, depths along y in the clear
STORE, WET, REST, STEAM = 1400.0, 1200.0, 2400.0, 2100.0
WC_W = 1300.0  # the wet strip: toilet to the west, shower with a dry corner to the east
GALLERY = 1100.0  # the way from the hall to the terrace, between the glazing and the steam room
STEAM_H = 2300.0  # the steam room's own ceiling: less air to heat

parts: list[dict[str, Any]] = []


def prism(
    element: str,
    group: str,
    mat: str,
    poly: list[tuple[float, float]],
    ya: float,
    yb: float,
    **more: Any,
) -> None:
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


def cylinder(
    element: str,
    group: str,
    mat: str,
    cx: float,
    cy: float,
    r: float,
    za: float,
    zb: float,
    **more: Any,
) -> None:
    """An upright round body: a polygon in plan (x–y) pushed up along z."""
    ring = [
        [
            round(X0 + cx + r * math.cos(math.radians(a)), 1),
            round(Y0 + cy + r * math.sin(math.radians(a)), 1),
        ]
        for a in range(0, 360, 15)
    ]
    parts.append(
        {
            "element": element,
            "group": group,
            "mat": mat,
            "axis": "z",
            "poly": ring,
            "y0": za,
            "y1": zb,
            **more,
        }
    )


def box(
    element: str, group: str, mat: str,
    xa: float, ya: float, za: float, xb: float, yb: float, zb: float, **more: Any,
) -> None:  # fmt: skip
    prism(element, group, mat, [(xa, za), (xb, za), (xb, zb), (xa, zb)], ya, yb, **more)


def wall(
    element: str, group: str, mat: str, along: str,
    a0: float, a1: float, t0: float, t1: float, top: float,
    openings: list[tuple[float, float, float, float, str, str]],
) -> None:  # fmt: skip
    """A wall from a0 to a1 along `along`, t0..t1 thick, with openings (from, to, sill, head, name, fill)."""

    def piece(el: str, grp: str, m: str, f: float, t: float, za: float, zb: float, u0: float, u1: float, **more: Any) -> None:  # fmt: skip
        if along == "y":
            box(el, grp, m, u0, f, za, u1, t, zb, **more)
        else:
            box(el, grp, m, f, u0, za, t, u1, zb, **more)

    cur = a0
    mid = (t0 + t1) / 2
    for f, t, sill, head, name, fill in sorted(openings):
        if f > cur:
            piece(element, group, mat, cur, f, FLOOR, top, t0, t1)
        if sill > 0:
            piece(element, group, mat, f, t, FLOOR, FLOOR + sill, t0, t1)
        piece(element, group, mat, f, t, FLOOR + head, top, t0, t1)
        frame = 50.0
        piece(name, "Окна и двери", fill, f + frame, t - frame, FLOOR + sill + frame, FLOOR + head - frame, mid - 15, mid + 15)  # fmt: skip
        for g0, g1, h0, h1 in (
            (f, f + frame, sill, head),
            (t - frame, t, sill, head),
            (f + frame, t - frame, sill, sill + frame),
            (f + frame, t - frame, head - frame, head),
        ):
            piece(name, "Окна и двери", "frame", g0, g1, FLOOR + h0, FLOOR + h1, mid - 35, mid + 35)
        cur = t
    if cur < a1:
        piece(element, group, mat, cur, a1, FLOOR, top, t0, t1)


def build() -> dict[str, Any]:
    y_wet = OUT + STORE + IN
    y_rest = y_wet + WET + IN
    y_steam = y_rest + REST + IN
    x_wc = OUT + WC_W + IN  # where the shower begins
    x_st = OUT + GALLERY + IN  # where the steam room begins
    ceiling = FLOOR + CEILING
    roof = ceiling + ROOF_T
    assert abs(y_steam + STEAM - (L - OUT)) < 1, "the rooms do not fill the length"
    assert TOP - roof >= 150, "the edge of the slab stands less than 150 above the roof"

    box("Цоколь и плита пола", "Фундамент", "concrete_dark", 0, 0, GROUND, W, L, FLOOR - 10)
    floors = (
        ("Пол · Хозблок", "tile", OUT, y_wet - IN),
        ("Пол · Душевая и санузел", "tile", y_wet, y_rest - IN),
        ("Пол · Комната отдыха", "wood_floor", y_rest, y_steam - IN),
    )
    for name, mat, ya, yb in floors:
        box(name, "Полы", mat, OUT, ya, FLOOR - 10, W - OUT, yb, FLOOR)
    box("Пол · Галерея", "Полы", "wood_floor", OUT, y_steam - IN, FLOOR - 10, x_st - IN, L - OUT, FLOOR)  # fmt: skip
    box("Пол · Парная", "Полы", "wood_light", x_st, y_steam, FLOOR - 10, W - OUT, L - OUT, FLOOR)

    # The facade by one rule. Walls are light plaster like the old house, the roof is one graphite
    # slab over the block, the entrance strip and the terrace. Every opening goes from the floor to
    # the slab. To the pool the rest part is glass; the service part is a wooden screen, with the
    # windows of the store and the toilet behind it; the screen turns the corner to the store's door.
    behind = "concrete_dark"
    wall("Стена южная", "Стены", behind, "x", 0, W, 0, OUT, TOP, [
        (1500, 2400, 0, 2100, "Дверь хозблока 900 × 2100, в рейке", "door_wood"),
    ])  # fmt: skip
    wall("Стена северная", "Стены", "plaster", "x", 0, W, L - OUT, L, TOP, [
        (OUT + 150, OUT + 950, 0, HEAD, "Дверь из галереи на террасу 800 × 2600, стеклянная", "glass"),
    ])  # fmt: skip
    wall("Стена западная за рейками", "Стены", behind, "y", OUT, y_rest, 0, OUT, TOP, [
        (500, 1500, 1700, HEAD, "Окно хозблока за рейками 1000 × 900", "glass_frosted"),
        (y_wet + 100, y_wet + 1100, 1700, HEAD, "Окно санузла за рейками 1000 × 900", "glass_frosted"),
    ])  # fmt: skip
    wall("Стена западная", "Стены", "plaster", "y", y_rest, L - OUT, 0, OUT, TOP, [
        (y_rest, y_rest + 1200, 0, HEAD, "Остекление холла 1200 × 2600, глухая створка", "glass"),
        (y_rest + 1200, y_rest + 2400, 0, HEAD, "Остекление холла 1200 × 2600, входная сдвижная створка", "glass"),
        (y_steam, L - OUT, 0, HEAD, "Остекление галереи 2100 × 2600, глухое", "glass"),
    ])  # fmt: skip
    wall("Стена восточная", "Стены", "plaster", "y", OUT, L - OUT, W - OUT, W, TOP, [
        (y_wet + 350, y_wet + 850, 1700, HEAD, "Окно душевой 500 × 900", "glass_frosted"),
    ])  # fmt: skip
    screen = "Реечный экран, дерево 40 × 40 через 60"
    for k in range(int((y_rest + 50) // PITCH)):
        box(
            screen,
            "Фасад",
            "wood_light",
            -45,
            -50 + k * PITCH,
            FLOOR,
            0,
            -50 + k * PITCH + SLAT,
            FLOOR + HEAD,
        )
    for k in range(1, int((W + 50) // PITCH)):
        box(
            screen,
            "Фасад",
            "wood_light",
            -50 + k * PITCH,
            -45,
            FLOOR,
            -50 + k * PITCH + SLAT,
            0,
            FLOOR + HEAD,
        )

    # partitions
    wall("Перегородка хозблок — мокрая зона", "Перегородки", "plaster_in", "x", OUT, W - OUT, y_wet - IN, y_wet, ceiling, [])  # fmt: skip
    wall("Перегородка санузел — душевая", "Перегородки", "plaster_in", "y", y_wet, y_rest - IN, x_wc - IN, x_wc, ceiling, [])  # fmt: skip
    wall("Перегородка мокрая зона — отдых", "Перегородки", "plaster_in", "x", OUT, W - OUT, y_rest - IN, y_rest, ceiling, [
        (OUT + 50, OUT + 750, 0, 2000, "Дверь в санузел 700 × 2000, внутрь", "door_wood"),
        (x_wc + 50, x_wc + 750, 0, 2000, "Дверь в душевую 700 × 2000, внутрь", "door_wood"),
    ])  # fmt: skip
    # the steam room stands behind partitions: no outer glass and no outer door of its own
    wall("Перегородка отдых — парная, утеплённая", "Перегородки", "wood_light", "x", x_st - IN, W - OUT, y_steam - IN, y_steam, ceiling, [])  # fmt: skip
    wall("Перегородка галерея — парная, утеплённая", "Перегородки", "wood_light", "y", y_steam, L - OUT, x_st - IN, x_st, ceiling, [
        (y_steam + 650, y_steam + 1350, 0, 2000, "Дверь парной стеклянная 700 × 2000", "glass_bronze"),
    ])  # fmt: skip

    box("Потолок", "Потолок", "plaster_in", OUT, OUT, ceiling - 20, W - OUT, L - OUT, ceiling)
    box("Потолок парной на 2300", "Потолок", "wood_light", x_st, y_steam, FLOOR + STEAM_H, W - OUT, L - OUT, FLOOR + STEAM_H + 20)  # fmt: skip

    # flat roof inside the parapet; over the entrance and the steam room it goes on as a canopy
    box(
        "Плоская кровля с утеплителем",
        "Крыша",
        "membrane",
        OUT,
        OUT,
        ceiling,
        W - OUT,
        L - OUT,
        roof,
    )
    # one slab: its edge runs round the block, over the entrance strip and over the terrace
    slab = "Плита кровли и навеса, графит"
    box(slab, "Крыша", "roof", -WALK, -30, ceiling, 0, L, TOP)
    box(slab, "Крыша", "roof", -WALK, L, ceiling, W + TO_FENCE, L + TERRACE, TOP)
    box(slab, "Крыша", "roof", 0, -30, ceiling, W + 30, 0, TOP)
    box(slab, "Крыша", "roof", W, 0, ceiling, W + 30, L, TOP)
    box(slab, "Крыша", "wood_light", -WALK + 30, 0, ceiling - 20, 0, L, ceiling, render_only=True)
    box(slab, "Крыша", "wood_light", -WALK + 30, L, ceiling - 20, W + TO_FENCE - 30, L + TERRACE - 30, ceiling, render_only=True)  # fmt: skip
    for cx, cy in ((-WALK + 100, L + TERRACE - 100), (W / 2, L + TERRACE - 100),
                   (W + TO_FENCE - 100, L + TERRACE - 100), (W + TO_FENCE - 100, L + 100)):  # fmt: skip
        box(
            "Стойка навеса 100 × 100",
            "Крыша",
            "roof",
            cx - 50,
            cy - 50,
            FLOOR,
            cx + 50,
            cy + 50,
            ceiling,
        )
    for xa, ya, xb, yb in ((-20, -20, W + 20, OUT + 20), (-20, L - OUT - 20, W + 20, L + 20),
                           (-20, -20, OUT + 20, L + 20), (W - OUT - 20, -20, W + 20, L + 20)):  # fmt: skip
        box(
            "Крышка парапета",
            "Крыша",
            "dark_metal",
            xa,
            ya,
            TOP,
            xb,
            yb,
            TOP + 30,
            render_only=True,
        )

    # equipment
    eq = "Оборудование"
    yn, xe = L - OUT, W - OUT
    # the steam room, as the owner said: the stove with its firebox on the left as you come in,
    # the benches opposite the door and to the right of it; five sit on the upper one
    xs = x_st + 100  # the stove's west side
    upper, lower = "Полок верхний 650", "Полок нижний 500"
    box(upper, eq, "wood_light", x_st, y_steam, FLOOR + 1060, xe, y_steam + 650, FLOOR + 1100, label="полок")  # fmt: skip
    box(upper, eq, "wood_light", xe - 650, y_steam + 650, FLOOR + 1060, xe, yn, FLOOR + 1100)
    box(lower, eq, "wood_light", x_st + 900, y_steam + 650, FLOOR + 560, xe - 650, y_steam + 1150, FLOOR + 600)  # fmt: skip
    box(lower, eq, "wood_light", xe - 1150, y_steam + 1150, FLOOR + 560, xe - 650, yn, FLOOR + 600)
    stove = "Печь дровяная, слева от входа"
    box(stove, eq, "stove", xs, yn - 640, FLOOR, xs + 560, yn - 80, FLOOR + 800, label="печь")
    box(stove, eq, "stone", xs + 30, yn - 610, FLOOR + 800, xs + 530, yn - 110, FLOOR + 890)
    guard = "Ограждение печи"
    box(guard, eq, "wood_light", xs - 60, yn - 720, FLOOR + 700, xs + 640, yn - 690, FLOOR + 740)
    box(guard, eq, "wood_light", xs + 610, yn - 690, FLOOR + 700, xs + 640, yn, FLOOR + 740)
    box("Экран у печи на перегородке: негорючая облицовка", eq, "stone", x_st, y_steam + 1400, FLOOR, x_st + 20, yn, FLOOR + 1500)  # fmt: skip
    # the hall: a corner sofa (the long side looks at the pool, the short one at the TV), a small
    # counter with a sink and a fridge by the gallery, a shelf over it, a TV on the wall of the wet zone
    yh = y_steam - IN
    sofa = "Диван угловой 1800 × 1100"
    box(sofa, eq, "sofa", xe - 850, yh - 1800, FLOOR, xe, yh, FLOOR + 420, label="диван")
    box(sofa, eq, "sofa", xe - 1100, yh - 850, FLOOR, xe - 850, yh, FLOOR + 420)
    box(sofa, eq, "sofa", xe - 150, yh - 1800, FLOOR + 420, xe, yh, FLOOR + 800)
    box(sofa, eq, "sofa", xe - 1100, yh - 150, FLOOR + 420, xe - 150, yh, FLOOR + 800)
    bar = "Стойка 1050: мойка и холодильник под столешницей"
    box(bar, eq, "white", x_st, yh - 550, FLOOR, x_st + 1050, yh, FLOOR + 870, label="мойка,\nхолод.")  # fmt: skip
    box(bar, eq, "wood_floor", x_st, yh - 570, FLOOR + 870, x_st + 1050, yh, FLOOR + 900)
    box(bar, eq, "frame", x_st + 80, yh - 450, FLOOR + 900, x_st + 480, yh - 110, FLOOR + 906)
    box("Полка навесная 1050 × 250", eq, "wood_floor", x_st, yh - 250, FLOOR + 1450, x_st + 1050, yh, FLOOR + 1480)  # fmt: skip
    box("Телевизор 43″ на стене", eq, "stove", xe - 1100, y_rest, FLOOR + 1000, xe - 140, y_rest + 40, FLOOR + 1560)  # fmt: skip
    box("Консоль под ТВ, навесная 1000 × 300", eq, "wood_floor", xe - 1120, y_rest, FLOOR + 450, xe - 120, y_rest + 300, FLOOR + 480, label="ТВ")  # fmt: skip
    table = "Стол низкий 600 × 400"
    box(table, eq, "wood_floor", xe - 1800, yh - 1600, FLOOR + 380, xe - 1200, yh - 1200, FLOOR + 420)  # fmt: skip
    box(table, eq, "frame", xe - 1540, yh - 1440, FLOOR, xe - 1460, yh - 1360, FLOOR + 380)
    # the stove is fed from the terrace: its tunnel goes through the north wall
    box("Топочный тоннель печи сквозь северную стену", eq, "stove", xs + 120, yn - 80, FLOOR + 120, xs + 440, L + 15, FLOOR + 520)  # fmt: skip
    box("Дверца топки на террасе", eq, "dark_metal", xs + 80, L + 15, FLOOR + 90, xs + 480, L + 40, FLOOR + 560)  # fmt: skip
    box("Портал топки: негорючая облицовка 900 × 1200", "Терраса", "stone", xs - 170, L, FLOOR, xs + 730, L + 15, FLOOR + 1200)  # fmt: skip
    box("Негорючая площадка перед топкой 1000 × 700", "Терраса", "tile", xs - 220, L, FLOOR, xs + 780, L + 700, FLOOR + 15)  # fmt: skip
    box(
        "Унитаз",
        eq,
        "white",
        x_wc - IN - 420,
        y_wet,
        FLOOR,
        x_wc - IN - 50,
        y_wet + 650,
        FLOOR + 400,
    )
    box(
        "Раковина 300",
        eq,
        "white",
        x_wc - IN - 300,
        y_rest - IN - 450,
        FLOOR + 750,
        x_wc - IN,
        y_rest - IN - 50,
        FLOOR + 870,
    )
    box(
        "Душевой поддон 900 × 900",
        eq,
        "white",
        xe - 900,
        y_wet + 150,
        FLOOR,
        xe,
        y_wet + 1050,
        FLOOR + 60,
        label="душ",
    )
    for i, z in enumerate((300, 900, 1500, 2000)):
        box(
            "Стеллаж хозблока 500",
            eq,
            "wood_floor",
            xe - 500,
            OUT + 50,
            FLOOR + z,
            xe,
            y_wet - IN - 50,
            FLOOR + z + 30,
            part=i,
            label="стеллаж",
        )
    box(
        "Бойлер горячей воды",
        eq,
        "white",
        OUT + 50,
        y_wet - IN - 600,
        FLOOR + 100,
        OUT + 600,
        y_wet - IN - 50,
        FLOOR + 1700,
        label="бойлер",
    )
    box(
        "Оборудование бассейна: фильтр, насос",
        eq,
        "frame",
        OUT + 50,
        OUT + 50,
        FLOOR,
        OUT + 850,
        OUT + 700,
        FLOOR + 900,
        label="бассейн:\nфильтр,\nнасос",
    )

    box(
        "Дымоход (если печь дровяная)",
        "Крыша",
        "dark_metal",
        xs + 160,
        yn - 480,
        roof,
        xs + 400,
        yn - 240,
        TOP + 700,
    )
    # the owner's word: the barrel almost in the corner of the fences, under the slab
    bx, by = W + TO_FENCE - 100 - 1000, L + TERRACE - 100 - 1000
    # and the firewood behind the back wall, in the free strip by the fence (no roof there: a lid)
    box("Дровница 2000 × 400 за задней стеной", "Вокруг", "wood_floor", W, L - 2100, GROUND, W + 400, L - 100, FLOOR + 1200)  # fmt: skip
    box("Дровница 2000 × 400 за задней стеной", "Вокруг", "dark_metal", W, L - 2150, FLOOR + 1200, W + 450, L - 50, FLOOR + 1230)  # fmt: skip
    cylinder("Бочка Ø2000", "Терраса", "wood_light", bx, by, 1000, FLOOR, FLOOR + 1000)
    cylinder(
        "Бочка Ø2000", "Терраса", "water", bx, by, 900, FLOOR + 1000, FLOOR + 1004, render_only=True
    )
    box(
        "Уличный душ: поддон 1100 × 1000",
        "Терраса",
        "tile",
        0,
        L + TERRACE - 1000,
        FLOOR,
        1100,
        L + TERRACE,
        FLOOR + 20,
    )
    box(
        "Уличный душ: стойка с лейкой",
        "Терраса",
        "dark_metal",
        520,
        L + TERRACE - 120,
        FLOOR,
        580,
        L + TERRACE - 60,
        FLOOR + 2200,
    )
    box(
        "Уличный душ: стойка с лейкой",
        "Терраса",
        "dark_metal",
        450,
        L + TERRACE - 420,
        FLOOR + 2180,
        650,
        L + TERRACE - 60,
        FLOOR + 2200,
    )

    # one deck: the strip before the complex up to the north fence, and the terrace under the canopy
    box(
        "Настил перед комплексом, до забора",
        "Вокруг",
        "deck",
        -WALK,
        0,
        GROUND,
        0,
        L + TERRACE,
        FLOOR,
    )
    box(
        "Настил террасы под навесом",
        "Вокруг",
        "deck",
        0,
        L,
        GROUND,
        W + TO_FENCE,
        L + TERRACE,
        FLOOR,
    )

    rooms = [
        {"n": 5, "name": "Хозблок", "x": [OUT, W - OUT], "y": [OUT, y_wet - IN], "floor": "плитка"},
        {
            "n": 3,
            "name": "Санузел",
            "x": [OUT, x_wc - IN],
            "y": [y_wet, y_rest - IN],
            "floor": "плитка",
        },
        {
            "n": 4,
            "name": "Душевая",
            "x": [x_wc, W - OUT],
            "y": [y_wet, y_rest - IN],
            "floor": "плитка",
        },
        {
            "n": 2,
            "name": "Холл (отдых)",
            "x": [OUT, W - OUT],
            "y": [y_rest, y_steam - IN],
            "floor": "доска",
        },
        {
            "n": 6,
            "name": "Галерея",
            "x": [OUT, x_st - IN],
            "y": [y_steam - IN, L - OUT],
            "floor": "доска",
        },
        {
            "n": 1,
            "name": "Парная",
            "x": [x_st, W - OUT],
            "y": [y_steam, L - OUT],
            "floor": "доска, трап",
        },
    ]
    for r in rooms:
        r["area"] = round((r["x"][1] - r["x"][0]) * (r["y"][1] - r["y"][0]) / 1e6, 1)
    # doors for the plan: hinge point, where the leaf points when shut, where it opens (local mm)
    doors = [
        {"hinge": [1500, 0], "leaf": [900, 0], "opens": [0, -900]},
        # the toilet's and the shower's open inwards and lie along a wall
        {"hinge": [OUT + 50, y_rest - IN], "leaf": [700, 0], "opens": [0, -700]},
        {"hinge": [x_wc + 50, y_rest - IN], "leaf": [700, 0], "opens": [0, -700]},
        # the steam room: one leaf into the gallery, a step from the door to the terrace
        {"hinge": [x_st - IN, y_steam + 650], "leaf": [0, 700], "opens": [-700, 0]},
        {"hinge": [OUT + 150, L], "leaf": [800, 0], "opens": [0, 800]},
    ]
    return {
        "title": "Сауна и хозблок",
        "origin": [X0, Y0],
        "size": [W, L],
        "floor": FLOOR,
        "ground": GROUND,
        "top": TOP,
        "ceiling": CEILING,
        "steam_ceiling": STEAM_H,
        "walls": [OUT, IN],
        "roof": {
            "kind": "одна плита над блоком, входом и террасой",
            "surface": roof,
            "parapet": round(TOP - roof),
            "canopy": [WALK, ceiling, TOP],
        },  # fmt: skip
        "rooms": rooms,
        "doors": doors,
        "outdoor": [
            {
                "kind": "rect",
                "name": "Терраса под навесом: тот же настил",
                "text_at": [1700, L + 1500],
                "x": [0, W + 860],
                "y": [L, L + 3100],
                "fill": "#f1e6d6",
                "hatch": "|||",
            },
            {
                "kind": "rect",
                "name": "Уличный душ",
                "x": [0, 1100],
                "y": [L + 2100, L + 3100],
                "fill": "#c9d3f0",
            },
            {
                "kind": "circle",
                "name": "Бочка Ø2000",
                "at": [W + 860 - 100 - 1000, L + 3100 - 100 - 1000],
                "r": 1000,
                "fill": "#bdbdbd",
            },
            {
                "kind": "canopy",
                "name": "навес над входом и террасой",
                "x": [-WALK, W + 860],
                "y": [L, L + 3100],
            },
            {"kind": "canopy", "name": "", "x": [-WALK, 0], "y": [0, L]},
            {
                "kind": "rect",
                "name": "дрова",
                "x": [W, W + 400],
                "y": [L - 2100, L - 100],
                "fill": "#d9b98f",
            },
            {
                "kind": "rect",
                "name": "",
                "x": [x_st - 120, x_st + 880],
                "y": [L, L + 700],
                "fill": "#bdbdbd",
            },
            {
                "kind": "idea",
                "name": "топка печи\nс террасы",
                "note": [3000, L + 420],
                "x": [x_st + 100, x_st + 660],
                "y": L,
            },
        ],
        "fence": {"east": [W + 860, W + 960], "north": [L + 3100, L + 3200]},
        "parts": parts,
    }


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(
        json.dumps(build(), ensure_ascii=False, indent=1), encoding="utf-8"
    )
