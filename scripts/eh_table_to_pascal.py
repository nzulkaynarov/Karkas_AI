"""The EH house -> arguments for Pascal's own commands.

Run with the CAD runtime Python (it has shapely and ifcopenshell):
    /data/luna-cad/runtime/freecad/usr/bin/python scripts/eh_table_to_pascal.py <payload.json>

Walls, openings and rooms come from the project's table reader (plan_table, plan_rooms,
params): nothing is measured or assumed here. The brick upstand on the slab and the hip
roof's pitch and overhang are read from the published base model
(01_BASE_GEOMETRY/dream_home.ifc, read only), whose roof form is the SketchUp intent.
Pascal frame: metres, plan x/z, z = -y.

Writes {"author_scene": payload, "floor": set_floor_foundation patch, "create_roof": arguments,
"site": the lot's outline} (scripts/pascal_build_eh.py runs them). Pascal builds the scene
itself (walls joined at centrelines, rooms, floor plate, ceilings). The slab over the storey and the
brick upstand on it are the knee walls `create_roof` raises under the hip roof: Pascal refuses
a slab on the walls' tops ("it builds a wall's cap itself") and a storey for the 0.5 m upstand
(no headroom). The ground floor is raised with `set_floor_foundation` to the table's floor level.
"""

import json
import math
import sys
from pathlib import Path

import ifcopenshell
import ifcopenshell.geom
import numpy as np

ENGINE = (
    Path(__file__).resolve().parents[1]
    / "02_WORK_IN_PROGRESS/D01_Architecture_Layout/dh_engine/scripts"
)
sys.path[:0] = [str(ENGINE / "freecad"), str(ENGINE)]
import eh_wall_types  # noqa: E402
import params  # noqa: E402
import plan_rooms  # noqa: E402
import plan_table  # noqa: E402

P = params.get
M = 0.001
BASE_IFC = Path(__file__).resolve().parents[1] / "01_BASE_GEOMETRY/dream_home.ifc"
walls = plan_table.walls_of("EH", eh_wall_types.wall_thickness)
height = (P("eh.ceiling_height") + P("eh.ceiling_gkl_drop")) * M  # clean floor to the slab
slab = P("eh.slab_thickness") * M  # the slab over the storey, on the walls' tops


def snap(wall, value):
    """A wall end on the centreline of the wall it meets (Pascal joins walls at centrelines)."""
    for q in walls:
        if q.axis == wall.axis:
            continue
        if q.c - q.t / 2 - 1 <= value <= q.c + q.t / 2 + 1 and q.a0 - q.t <= wall.c <= q.a1 + q.t:
            return q.c
    return value


def point(wall, along):
    x, y = (along, wall.c) if wall.axis == "x" else (wall.c, along)
    return [round(x * M, 4), round(-y * M, 4)]


out_walls, notes = [], []
for w in walls:
    s, e = snap(w, w.a0), snap(w, w.a1)
    openings = []
    for o in w.openings:
        kind = {"Window": "window", "Door": "door", None: "passage"}[plan_table.FILLS[o.fill]]
        item = {
            "kind": kind,
            "name": o.element or o.name,
            "along": round(((o.a0 + o.a1) / 2 - s) * M, 4),
            "width": round((o.a1 - o.a0) * M, 4),
            "height": round((o.z1 - o.z0) * M, 4),
            "sill": round(o.z0 * M, 4),
        }
        if kind == "door":
            item["type"] = "hinged"
        openings.append(item)
    out_walls.append(
        {
            "id": w.name,
            "start": point(w, s),
            "end": point(w, e),
            "height": round(height, 4),
            "thickness": round(w.t * M, 4),
            "openings": openings,
        }
    )

names = P("eh.room_names")
rooms = [
    {
        "name": names[r.number - 1],
        "seed": [round(r.center()[0] * M, 3), round(-r.center()[1] * M, 3)],
    }
    for r in plan_rooms.rooms(walls, 1.0)
]
notes.append(
    "Door swing and hinge side are not in the measurement table: Pascal defaults are used."
)
notes.append("Window type is not in the table: written as fixed.")


def roof_storey(house):
    """The brick upstand on the slab and the hip roof over it, as the base model has them.

    `house`: the outer outline (x0, y0, x1, y1) in metres; the overhang is measured from it,
    as Pascal stands the roof on the house's walls.
    """
    model = ifcopenshell.open(str(BASE_IFC))
    cfg = ifcopenshell.geom.settings()
    cfg.set(cfg.USE_WORLD_COORDS, True)

    def verts(element):
        shape = ifcopenshell.geom.create_shape(cfg, element)
        return np.array(shape.geometry.verts).reshape(-1, 3)

    upstand = [w for w in model.by_type("IfcWall") if model_storey(w) == "EH_R"]
    boxes = [(verts(w).min(0), verts(w).max(0)) for w in upstand]
    lo = np.min([b[0] for b in boxes], 0).tolist()
    hi = np.max([b[1] for b in boxes], 0).tolist()
    t = float(min(min(b[1][0] - b[0][0], b[1][1] - b[0][1]) for b in boxes))
    up_height = hi[2] - lo[2]
    roof = verts(model.by_type("IfcRoof")[0])
    eave_z, ridge_z = float(roof[:, 2].min()), float(roof[:, 2].max())
    eave = roof[np.isclose(roof[:, 2], eave_z, atol=0.01)]
    ex0, ey0 = eave[:, :2].min(0).tolist()
    ex1, ey1 = eave[:, :2].max(0).tolist()
    run = min(ex1 - ex0, ey1 - ey0) / 2  # hip with equal slopes: eave line to the ridge
    pitch = math.degrees(math.atan2(ridge_z - eave_z, run))
    hx0, hy0, hx1, hy1 = house
    overhang = float(np.mean([hx0 - ex0, ex1 - hx1, hy0 - ey0, ey1 - hy1]))
    return {
        "name": "Вальмовая кровля",
        "roofType": "hip",
        "pitch": round(pitch, 2),
        "overhang": round(overhang, 3),
        # knee walls: the slab's edge and the brick upstand on it, up to the roof
        "wallHeight": round(slab + up_height, 3),
        "wallThickness": round(t, 3),
    }


def model_storey(element):
    for rel in element.ContainedInStructure or []:
        return rel.RelatingStructure.Name
    return None


roof = roof_storey(tuple(v * M for v in plan_table.outline(walls)))
notes.append(
    "Roof: knee walls = eh.slab_thickness + the brick upstand; upstand, pitch and overhang read "
    "from dream_home.ifc, whose roof form is the SketchUp intent."
)
payload = {
    "levels": [
        {
            "name": "EH_E1",
            "elevation": 0,
            "walls": out_walls,
            "rooms": rooms,
        }
    ],
    "notes": notes,
}
# The ground floor: its layers bottom up (gravel, screeds, heating) on the raised foundation.
floor_top = (P("eh.foundation_height_above_ground") + P("eh.floor_above_foundation")) * M
floor_slab = sum(P(thickness) for _, thickness in P("eh.floor_layers")) * M
floor = {
    "thickness": round(floor_slab, 4),
    "foundationHeight": round(floor_top - floor_slab, 4),
    "foundation": {"type": "solid"},
}
# The lot: the plot's outline as the project has it (the SketchUp layer «01 Участок»; no
# survey yet), in the same frame as the house.
sx0, sx1 = P("site.x_min") * M, P("site.x_max") * M
sy0, sy1 = P("site.y_min") * M, P("site.y_max") * M
site = [[sx0, -sy0], [sx1, -sy0], [sx1, -sy1], [sx0, -sy1]]
Path(sys.argv[1]).write_text(
    json.dumps(
        {
            "author_scene": payload,
            "floor": floor,
            "create_roof": roof,
            "site": [[round(x, 4), round(z, 4)] for x, z in site],
        },
        ensure_ascii=False,
        indent=1,
    ),
    encoding="utf-8",
)
print(
    len(out_walls),
    "walls",
    sum(len(w["openings"]) for w in out_walls),
    "openings",
    len(rooms),
    "rooms",
)
for w in out_walls:
    print(w["id"], w["start"], w["end"], w["thickness"], len(w["openings"]))
print("roof", roof)
