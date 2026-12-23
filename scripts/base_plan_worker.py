"""The base's plan as data: walls, openings and rooms of the old house, in millimetres.

Runs in the CAD runtime Python (it has shapely and the table reader's modules):
    /data/luna-cad/runtime/freecad/usr/bin/python scripts/base_plan_worker.py <out.json> [engine]

`engine` is the folder of the table reader's scripts (`…/dh_engine/scripts`); without it,
the one of this checkout.

Everything comes from the house's table of sizes through the project's own reader
(plan_table, plan_rooms, params): nothing is measured or assumed here. The frame is the
project's and the owner's model's: x east, y north, zero where their model has it.
"""

import json
import sys
from pathlib import Path

ENGINE = (
    Path(sys.argv[2])
    if len(sys.argv) > 2
    else Path(__file__).resolve().parents[1]
    / "02_WORK_IN_PROGRESS/D01_Architecture_Layout/dh_engine/scripts"
)
sys.path[:0] = [str(ENGINE / "freecad"), str(ENGINE)]
import eh_wall_types  # noqa: E402
import params  # noqa: E402
import plan_rooms  # noqa: E402
import plan_table  # noqa: E402
import shapely  # noqa: E402

KIND = {"Window": "window", "Door": "door", None: "passage"}
GRID = 0.001  # mm: the rounding grid before shapes are joined, as plan_rooms has it


def _ring(coords) -> list[list[float]]:
    return [[round(x, 1), round(y, 1)] for x, y in list(coords)[:-1]]


def cut_walls(walls) -> list[dict]:
    """The walls as a section through the openings: joined bodies, each opening left open."""
    solid = shapely.union_all([shapely.set_precision(shapely.box(*w.rect()), GRID) for w in walls])
    holes = []
    for w in walls:
        half = w.t / 2.0 + 1.0  # past both faces, so no sliver of the wall stays in the opening
        for o in w.openings:
            holes.append(
                shapely.box(o.a0, w.c - half, o.a1, w.c + half)
                if w.axis == "x"
                else shapely.box(w.c - half, o.a0, w.c + half, o.a1)
            )
    cut = solid.difference(shapely.union_all(holes)) if holes else solid
    return [
        {"outer": _ring(p.exterior.coords), "holes": [_ring(r.coords) for r in p.interiors]}
        for p in shapely.get_parts(cut)
        if p.geom_type == "Polygon" and not p.is_empty
    ]


def plan() -> dict:
    walls = plan_table.walls_of("EH", eh_wall_types.wall_thickness)
    names = params.get("eh.room_names")
    records, _ = plan_table.load("EH")
    out_walls = []
    for w in walls:
        half = w.t / 2.0
        openings = []
        for o in w.openings:
            rect = (
                (o.a0, w.c - half, o.a1, w.c + half)
                if w.axis == "x"
                else (w.c - half, o.a0, w.c + half, o.a1)
            )
            openings.append(
                {
                    "name": o.element or o.name,
                    "kind": KIND[plan_table.FILLS[o.fill]],
                    "rect": [round(v, 1) for v in rect],
                    "width": round(o.a1 - o.a0, 1),
                    "sill": round(o.z0, 1),
                    "height": round(o.z1 - o.z0, 1),
                }
            )
        out_walls.append(
            {
                "name": w.name,
                "kind": w.kind,
                "axis": w.axis,
                "thickness": round(w.t, 1),
                "outer": w.outer is not None,
                "rect": [round(v, 1) for v in w.rect()],
                "openings": openings,
            }
        )
    rooms = []
    for r in plan_rooms.rooms(walls, 1.0):
        cx, cy = r.center()
        rooms.append(
            {
                "number": r.number,
                "name": names[r.number - 1],
                "outline": [[round(x, 1), round(y, 1)] for x, y in r.shape.exterior.coords[:-1]],
                "rect": [round(v, 1) for v in (r.x0, r.y0, r.x1, r.y1)],
                "label": [round(cx, 1), round(cy, 1)],
                "area_m2": round(r.area / 1e6, 2),
                # the room's clean floor against the house's: -400 is 400 mm lower
                "floor": round(plan_table.floor_level(records, "EH", r.number), 1),
            }
        )
    return {
        "building": "EH",
        "units": "mm",
        "outline": [round(v, 1) for v in plan_table.outline(walls)],
        "ceiling": params.get("eh.ceiling_height"),
        "walls": out_walls,
        "wall_section": cut_walls(walls),
        "rooms": rooms,
    }


if __name__ == "__main__":
    data = plan()
    Path(sys.argv[1]).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(
        len(data["walls"]),
        "walls",
        sum(len(w["openings"]) for w in data["walls"]),
        "openings",
        len(data["rooms"]),
        "rooms",
    )
