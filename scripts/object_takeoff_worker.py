"""What an object detailed in a file of its own is made of, measured from its bodies.

    <cad python> object_takeoff_worker.py <object.ifc> <out.json> [cut level, mm]

Run by `services/object_takeoff.py` in the CAD runtime Python. For every element of the
file: its group (the storey it stands in), name, type and material, its box, its volume,
the area of its faces that look up and of its faces that stand, its shadow on the ground
and its cut by a level plane. Nothing is taken from properties: an editor's export may
carry none, the bodies are always there. Lengths in mm, the file's own frame.
"""

import json
import os
import sys

import ifcopenshell
import ifcopenshell.geom
import ifcopenshell.util.element as ue
import numpy as np
from shapely.geometry import LineString, MultiPolygon, Polygon
from shapely.ops import polygonize, unary_union

CUT_ABOVE_FLOOR = 1200.0
SKIP = ("IfcOpeningElement", "IfcSpace", "IfcSite", "IfcBuilding", "IfcBuildingStorey")


def mesh(shape) -> tuple[np.ndarray, np.ndarray]:
    """Welded vertices in mm and triangles: an export repeats a vertex for every face."""
    verts = np.array(shape.geometry.verts, dtype=float).reshape(-1, 3) * 1000.0
    faces = np.array(shape.geometry.faces, dtype=int).reshape(-1, 3)
    verts, back = np.unique(np.round(verts, 2), axis=0, return_inverse=True)
    return verts, back.reshape(-1)[faces]


def measures(verts: np.ndarray, faces: np.ndarray) -> dict:
    a, b, c = (verts[faces[:, i]] for i in range(3))
    normal = np.cross(b - a, c - a)
    double = np.linalg.norm(normal, axis=1)
    live = double > 1e-9
    nz = np.zeros(len(faces))
    nz[live] = normal[live, 2] / double[live]
    area = double / 2
    centre = verts.mean(axis=0)
    volume = abs(np.einsum("ij,ij->i", a - centre, np.cross(b - centre, c - centre)).sum() / 6)
    # the faces of a closed body sum to nothing; counting shared edges would fail on a body cut
    # by openings, whose triangles meet in the middle of an edge
    leak = float(np.linalg.norm(normal.sum(axis=0))) / max(float(double.sum()), 1e-9)
    return {
        "volume_m3": round(volume / 1e9, 4),
        "closed": leak < 1e-3,  # an open body has no volume to trust
        "up_m2": round(float(area[nz > 0.7].sum()) / 1e6, 3),
        "side_m2": round(float(area[np.abs(nz) < 0.3].sum()) / 1e6, 3),
    }


def rings(shape) -> list[list[list[float]]]:
    """The outer rings of a flat shape, mm."""
    if shape.is_empty:
        return []
    polys = shape.geoms if isinstance(shape, MultiPolygon) else [shape]
    return [
        [[round(x, 1), round(y, 1)] for x, y in p.exterior.coords]
        for p in polys
        if isinstance(p, Polygon) and p.area > 100.0
    ]


def label_point(shape) -> list[float]:
    """A point inside the largest piece of a flat shape: where its name is written."""
    if shape.is_empty:
        return []
    polys = list(shape.geoms) if isinstance(shape, MultiPolygon) else [shape]
    at = max(polys, key=lambda p: p.area).representative_point()
    return [round(at.x, 1), round(at.y, 1)]


def shadow(verts: np.ndarray, faces: np.ndarray):
    tris = [Polygon(verts[f][:, :2]) for f in faces]
    return unary_union([t.buffer(0) for t in tris if t.area > 1e-6]).simplify(2.0)


def cut(verts: np.ndarray, faces: np.ndarray, level: float):
    """The body cut by the level plane: every triangle that crosses it gives a segment."""
    z = verts[:, 2] - level
    lines = []
    for f in faces:
        zs = z[f]
        if (zs > 0).all() or (zs < 0).all():
            continue
        pts = []
        for i, j in ((0, 1), (1, 2), (2, 0)):
            za, zb = zs[i], zs[j]
            if (za > 0) != (zb > 0):
                t = za / (za - zb)
                pts.append(verts[f[i]][:2] + t * (verts[f[j]][:2] - verts[f[i]][:2]))
        if len(pts) == 2 and np.linalg.norm(pts[0] - pts[1]) > 0.05:
            lines.append(LineString([np.round(pts[0], 1), np.round(pts[1], 1)]))
    if not lines:
        return Polygon()
    return unary_union(list(polygonize(unary_union(lines)))).simplify(1.0)


def material(element) -> str:
    found = ue.get_material(element)
    if found is None:
        return ""
    if found.is_a("IfcMaterial"):
        return found.Name or ""
    names = [m.Name for m in ue.get_materials(element) if m.Name]
    return ", ".join(dict.fromkeys(names))


def read(path: str, level: float | None) -> dict:
    model = ifcopenshell.open(path)
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    bodies = []
    for element in model.by_type("IfcElement"):
        if element.is_a() in SKIP or element.Representation is None:
            continue
        try:
            verts, faces = mesh(ifcopenshell.geom.create_shape(settings, element))
        except RuntimeError:
            continue
        if len(faces):
            bodies.append((element, verts, faces))
    # the floor of the object: the tops of the slabs, by their area
    tops: dict[float, float] = {}
    for element, verts, faces in bodies:
        if element.is_a("IfcSlab"):
            top = round(float(verts[:, 2].max()), -1)
            tops[top] = tops.get(top, 0.0) + measures(verts, faces)["up_m2"]
    # the lowest of the wide ones: a slab over the rooms is as wide as the floor under them
    wide = [z for z in tops if tops[z] >= 0.5 * max(tops.values())]
    floor = min(wide) if wide else 0.0
    if level is None:
        level = floor + CUT_ABOVE_FLOOR
    out = []
    known = []
    for element, verts, faces in bodies:
        group = ue.get_container(element)
        named = (group.Name or "") if group is not None else ""
        known.append((element.Name or "", element.is_a(), named, verts, faces))
        low, high = verts.min(axis=0), verts.max(axis=0)
        ground = shadow(verts, faces)
        out.append(
            {
                "id": element.GlobalId,
                "name": element.Name or "",
                "type": element.is_a(),
                "group": named,
                "material": material(element),
                "box": [*(round(float(v)) for v in low), *(round(float(v)) for v in high)],
                **measures(verts, faces),
                "shadow": rings(ground),
                "at": label_point(ground),
                "cut": rings(cut(verts, faces, level)) if low[2] < level < high[2] else [],
            }
        )
    groups = [s.Name or "" for s in model.by_type("IfcBuildingStorey")]
    upper = []
    try:  # the rooms and walls, where the file has walls; the measures stand without them
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # run with -I: no path
        import object_plan_worker

        rooms = object_plan_worker.plan(known, floor, cut, shadow)
        upper = object_plan_worker.above(known, floor, wide, cut, shadow)
    except Exception as exc:  # noqa: BLE001 — whatever a strange body makes the geometry raise
        rooms = {"rooms": [], "walls": [], "wall_section": [], "note": f"План не прочитан: {exc}"}
    return {
        "schema": model.schema,
        "cut_level": round(level),
        "groups": groups,
        "elements": out,
        "plan": rooms,
        "storeys": upper,
    }


if __name__ == "__main__":
    asked = float(sys.argv[3]) if len(sys.argv) > 3 else None
    with open(sys.argv[2], "w", encoding="utf-8") as handle:
        json.dump(read(sys.argv[1], asked), handle, ensure_ascii=False)
