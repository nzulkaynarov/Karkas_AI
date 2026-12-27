"""Take a flat sheet of the ground out from under a thing that is sunk into it.

Runs in the CAD runtime Python:
    /data/luna-cad/runtime/freecad/usr/bin/python scripts/plot_sheet_cut_worker.py \\
        <yangibazar.ifc> <out.ifc> <sheet> <place> <name>

The lawn of the plot is one sheet at the level of the ground: under the basin of a pool it
lies inside the water and shows through it. `sheet` is the code name of the sheet, `place`
and `name` the group and the start of the name of the thing whose outline is cut out (its
box on the plan). The sheet keeps its GlobalId, its colour and its box. Prints what was cut
as JSON; a sheet that does not lie whole under the thing is left alone (exit 1).
"""

import json
import sys

import ifcopenshell
import ifcopenshell.geom
import ifcopenshell.util.element as el
import ifcopenshell.util.placement
import ifcopenshell.util.unit
import numpy as np
import shapely
from shapely.geometry import Polygon, box
from shapely.ops import unary_union


def main(path: str, out: str, sheet_name: str, place: str, name: str) -> int:
    f = ifcopenshell.open(path)
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)

    def source(e: ifcopenshell.entity_instance) -> dict:
        return el.get_psets(e).get("DH_Source", {})

    things = [
        e
        for e in f.by_type("IfcProduct")
        if e.Representation is not None
        and source(e).get("OwnerPlace") == place
        and str(source(e).get("OwnerName", "")).startswith(name)
    ]
    sheets = [e for e in f.by_type("IfcProduct") if e.Name == sheet_name]
    if len(things) != 1 or len(sheets) != 1:
        print(f"нашлось не по одному: «{name}» {len(things)}, «{sheet_name}» {len(sheets)}")
        return 1
    verts = ifcopenshell.geom.create_shape(settings, things[0]).geometry.verts
    corners = np.array(verts).reshape(-1, 3) * 1000
    hole = box(*corners[:, :2].min(0), *corners[:, :2].max(0))

    sheet = sheets[0]
    reps = sheet.Representation.Representations
    if (
        len(reps) != 1
        or len(reps[0].Items) != 1
        or not reps[0].Items[0].is_a("IfcTriangulatedFaceSet")
    ):
        print(f"«{sheet_name}» не один лист из треугольников")
        return 1
    item = reps[0].Items[0]
    scale = ifcopenshell.util.unit.calculate_unit_scale(f) * 1000  # the file's unit in mm
    placed = ifcopenshell.util.placement.get_local_placement(sheet.ObjectPlacement)
    placed[:3, 3] *= scale
    own = np.array(item.Coordinates.CoordList, dtype=float) * scale
    world = (placed @ np.c_[own, np.ones(len(own))].T).T[:, :3]
    if np.ptp(world[:, 2]) > 0.01:
        print(f"«{sheet_name}» не плоский лист")
        return 1
    level = float(world[0, 2])
    whole = unary_union([Polygon(world[np.array(t) - 1][:, :2]) for t in item.CoordIndex])
    if not whole.contains(hole):
        print(f"«{sheet_name}» не лежит целиком под «{name}»: вырезать нечего")
        return 1
    cut = whole.difference(hole)

    points: list[tuple[float, float]] = []
    index: list[tuple[int, int, int]] = []
    for triangle in shapely.constrained_delaunay_triangles(cut).geoms:
        row = []
        for x, y in list(triangle.exterior.coords)[:3]:
            point = (round(x, 3), round(y, 3))
            if point not in points:
                points.append(point)
            row.append(points.index(point) + 1)
        (ax, ay), (bx, by), (cx, cy) = (points[i - 1] for i in row)
        if (bx - ax) * (cy - ay) - (by - ay) * (cx - ax) < 0:  # the face looks up
            row = [row[0], row[2], row[1]]
        index.append((row[0], row[1], row[2]))
    flat = np.c_[np.array(points), np.full(len(points), level), np.ones(len(points))]
    back = (np.linalg.inv(placed) @ flat.T).T[:, :3] / scale
    item.Coordinates.CoordList = [tuple(float(v) for v in p) for p in back]
    item.CoordIndex = index
    for field in ("Normals", "PnIndex"):
        if getattr(item, field, None) is not None:
            setattr(item, field, None)
    f.write(out)
    print(
        json.dumps(
            {
                "hole_mm": [round(v) for v in hole.bounds],
                "area_was_m2": round(whole.area / 1e6, 2),
                "area_now_m2": round(cut.area / 1e6, 2),
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:6]))
