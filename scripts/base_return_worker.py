"""A base file as a person returned it from their editor, read into plain data.

Runs in the CAD runtime Python (ifcopenshell, shapely, numpy):
    /data/luna-cad/runtime/freecad/usr/bin/python scripts/base_return_worker.py \\
        <file.ifc> <out.json>

Nothing is compared here: the same reading is taken of the base and of the returned file,
`services/base_return.py` compares the two. Millimetres, world frame of the file.

Per element: class, name, GlobalId, bounding box. A wall or a footing also carries the
holes of its side face (a door's hole, a window's, a notch), because an editor such as
SketchUp returns no opening elements: the hole is only in the body. A slab carries its
parts (the floor between the footings), each with its own levels. For the objects around
the house a body also says how much surface it has, where the middle of it is and its
colours: an edit that keeps the box (a hole, a cut corner, new paint) shows there.
"""

import json
import sys

import ifcopenshell
import ifcopenshell.geom
import ifcopenshell.util.element as el
import numpy as np
from shapely import polygons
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


def surface(points: np.ndarray, faces: np.ndarray) -> tuple[float, list[float]]:
    """Area in m² and its middle in mm, what lies twice in one plane counted once.

    SketchUp merges the coinciding faces of two bodies that touch, so a plain sum of the
    triangles would change without any edit.
    """
    t = points[faces]
    normals = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    twice = np.linalg.norm(normals, axis=1)
    real = twice > 1e-9
    t, twice = t[real], twice[real]
    if not len(t):
        return 0.0, [0.0, 0.0, 0.0]
    normals = normals[real] / twice[:, None]
    lead = np.abs(normals).argmax(axis=1)
    normals *= np.sign(normals[np.arange(len(t)), lead])[:, None]
    offsets = np.einsum("ij,ij->i", normals, t[:, 0])
    total, middle = 0.0, np.zeros(3)
    left = np.ones(len(t), bool)
    for i in range(len(t)):
        if not left[i]:
            continue
        plane = left & (np.abs(offsets - offsets[i]) < 1e-3)
        plane &= normals @ normals[i] > 1 - 1e-6
        left &= ~plane
        ids = np.flatnonzero(plane)
        areas, centres = twice[ids] / 2, t[ids].mean(axis=1)
        if len(ids) > 1:
            u = np.cross(normals[i], np.eye(3)[np.abs(normals[i]).argmin()])
            u /= np.linalg.norm(u)
            v = np.cross(normals[i], u)
            whole = unary_union(polygons(np.stack([t[ids] @ u, t[ids] @ v], axis=-1)))
            if whole.area < areas.sum() * (1 - 1e-6):
                c = whole.centroid
                areas = np.array([whole.area])
                centres = np.array([c.x * u + c.y * v + offsets[i] * normals[i]])
        total += float(areas.sum())
        middle += (centres * areas[:, None]).sum(axis=0)
    return round(total, 4), [round(float(x) * 1000, 1) for x in middle / total]


def colour(material) -> list[float]:
    c, t = material.diffuse, material.transparency
    return [round(v, 3) for v in (c.r(), c.g(), c.b(), 0.0 if t != t else t)]  # nan: not given


def place(p) -> str:
    """Where an object is in the tree of the file: building and group."""
    storey = el.get_container(p)
    whole = el.get_aggregate(storey) if storey else None
    return " · ".join(x.Name for x in (whole, storey) if x is not None and x.Name)


def read(path: str) -> dict:
    f = ifcopenshell.open(path)
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    app = f.by_type("IfcApplication")
    elements = []
    bodies: dict[str, list[tuple[dict, np.ndarray, np.ndarray]]] = {}  # of one thing, by its code
    for p in f.by_type("IfcProduct"):
        row: dict = {"cls": p.is_a(), "name": p.Name or "", "gid": p.GlobalId}
        row["step"] = p.id()
        if p.is_a("IfcElement"):
            whole = el.get_aggregate(p)
            row |= {"tag": p.Tag or "", "place": place(p), "whole": whole.id() if whole else 0}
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
                    points = np.array(geometry.verts).reshape(-1, 3)
                    row["area"], row["middle"] = surface(points, faces)
                    if row.get("tag"):
                        code = row["tag"].partition("/")[0]
                        bodies.setdefault(code, []).append((row, points, faces))
                    row["colours"] = sorted(colour(m) for m in geometry.materials)
                    if p.is_a() in WITH_HOLES:
                        row["along"], row["holes"] = side_holes(verts, faces)
                    if p.is_a("IfcSlab"):
                        row["parts"] = parts(verts, faces)
        elements.append(row)
    for code, parts_of in bodies.items():
        first = next((row for row, _, _ in parts_of if row["tag"] == code), None)
        if first is None or len({row["tag"] for row, _, _ in parts_of}) < max(2, len(parts_of)):
            continue  # one body, or two things of one code: not the bodies of one thing
        # a thing given out as a body for each material, measured as the one thing it is:
        # where its bodies touch, the faces are counted once, as in its author's file
        starts = np.cumsum([0] + [len(points) for _, points, _ in parts_of[:-1]])
        points = np.concatenate([points for _, points, _ in parts_of])
        faces = np.concatenate(
            [faces + start for (_, _, faces), start in zip(parts_of, starts, strict=True)]
        )
        area, middle = surface(points, faces)
        first["joined"] = {"area": area, "middle": middle}
    return {
        "schema": f.schema,
        "program": app[0].ApplicationFullName if app else "",
        "elements": elements,
    }


if __name__ == "__main__":
    reading = read(sys.argv[1])
    with open(sys.argv[2], "w", encoding="utf-8") as out:
        json.dump(reading, out, ensure_ascii=False)
