"""Trial: the EH measurement table -> a payload for Pascal's own `author_scene` command.

Run with the CAD runtime Python (it has shapely):
    /data/luna-cad/runtime/freecad/usr/bin/python scripts/eh_table_to_pascal.py <payload.json>

Walls, openings and rooms come from the project's table reader (plan_table, plan_rooms,
params): nothing is measured or assumed here. Pascal frame: metres, plan x/z, z = -y.
Pascal then builds the scene itself (walls joined at centrelines, rooms, floor plate,
ceilings); the floor is raised with `set_floor_foundation` to the table's floor level.
"""

import json
import sys
from pathlib import Path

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
walls = plan_table.walls_of("EH", eh_wall_types.wall_thickness)
height = (P("eh.ceiling_height") + P("eh.ceiling_gkl_drop")) * M  # clean floor to the slab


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
payload = {
    "levels": [{"name": "EH_E1", "elevation": 0, "walls": out_walls, "rooms": rooms}],
    "notes": notes,
}
Path(sys.argv[1]).write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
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
