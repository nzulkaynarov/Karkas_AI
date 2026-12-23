"""A base file as a person returned it from their editor, read into plain data.

Runs in the CAD runtime Python (ifcopenshell, shapely, numpy):
    /data/luna-cad/runtime/freecad/usr/bin/python scripts/base_return_worker.py \\
        <file.ifc> <out.json>

Nothing is compared here: the same reading is taken of the base and of the returned file,
`services/base_return.py` compares the two. Millimetres, world frame of the file.

Per element: class, name, GlobalId, bounding box. A wall or a footing also carries the
holes of its side face (a door's hole, a window's, a notch), because an editor such as
SketchUp returns no opening elements: the hole is only in the body. A slab carries its
parts (the floor between the footings), each with its own levels.
"""

import json
import sys

import ifcopenshell
import ifcopenshell.geom
import numpy as np
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

HOLE_MIN_MM = 30  # a slit thinner than this is a seam between layers, not a hole
WITH_HOLES = ("IfcWall", "IfcFooting")


def side_holes(verts: np.ndarray, faces: np.ndarray) -> tuple[str, list[list[int]]]:
    """Holes of the long side face: [from, to] along the element, [bottom, top]."""
    lo, hi = verts.min(axis=0), verts.max(axis=0)
    along = int(np.argmax((hi - lo)[:2]))
    across = 1 - along
    on_face = np.abs(verts[:, across] - lo[across]) <= 1
    tris = []
    for f in faces:
        if on_face[f].all():
            tri = Polygon([(verts[i, along], verts[i, 2]) for i in f])
            if tri.area > 0:
                tris.append(tri)
    if not tris:
        return "xy"[along], []
    face = unary_union(tris).buffer(0.5).buffer(-0.5)  # close the seams, keep the size
    rest = box(lo[along], lo[2], hi[along], hi[2]).difference(face)
    holes = []
    for part in getattr(rest, "geoms", [rest]):
        if part.is_empty:
            continue
        a0, z0, a1, z1 = part.bounds
        if a1 - a0 >= HOLE_MIN_MM and z1 - z0 >= HOLE_MIN_MM:
            holes.append([round(a0), round(a1), round(z0), round(z1)])
    return "xy"[along], sorted(holes)


def parts(verts: np.ndarray, faces: np.ndarray) -> list[list[int]]:
    """Bodies that touch nowhere, each as its box: x0, y0, z0, x1, y1, z1."""
    _, first = np.unique(verts, axis=0, return_inverse=True)
    first = first.reshape(-1)
    parent = list(range(int(first.max()) + 1))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for f in faces:
        a, b, c = (root(int(first[i])) for i in f)
        parent[b] = a
        parent[c] = a
    groups: dict[int, list[int]] = {}
    for i in range(len(verts)):
        groups.setdefault(root(int(first[i])), []).append(i)
    out = []
    for members in groups.values():
        v = verts[members]
        out.append([int(x) for x in v.min(axis=0)] + [int(x) for x in v.max(axis=0)])
    return sorted(out)


def read(path: str) -> dict:
    f = ifcopenshell.open(path)
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    app = f.by_type("IfcApplication")
    elements = []
    for p in f.by_type("IfcProduct"):
        row: dict = {"cls": p.is_a(), "name": p.Name or "", "gid": p.GlobalId}
        if p.Representation:
            try:
                geometry = ifcopenshell.geom.create_shape(settings, p).geometry
            except Exception as exc:  # noqa: BLE001 — one unreadable body must not hide the rest
                row["unreadable"] = str(exc)[:120]
            else:
                verts = np.round(np.array(geometry.verts).reshape(-1, 3) * 1000).astype(int)
                faces = np.array(geometry.faces).reshape(-1, 3)
                if len(verts):
                    row["box"] = [int(x) for x in verts.min(axis=0)] + [
                        int(x) for x in verts.max(axis=0)
                    ]
                    if p.is_a() in WITH_HOLES:
                        row["along"], row["holes"] = side_holes(verts, faces)
                    if p.is_a("IfcSlab"):
                        row["parts"] = parts(verts, faces)
        elements.append(row)
    return {
        "schema": f.schema,
        "program": app[0].ApplicationFullName if app else "",
        "elements": elements,
    }


if __name__ == "__main__":
    reading = read(sys.argv[1])
    with open(sys.argv[2], "w", encoding="utf-8") as out:
        json.dump(reading, out, ensure_ascii=False)
