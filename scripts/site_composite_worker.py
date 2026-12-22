"""Worker for build_site_composite.py: runs in the CAD runtime Python (ifcopenshell 0.9).

    python site_composite_worker.py <config.json>

Writes one GLB of the whole plot and an inventory JSON. The plot is the site model with the
EH shell replaced by the LiDAR-checked house model:
- from dream_home.ifc: every element of the house (walls, slabs, roof, openings, ceilings);
- from yangibazar.ifc: everything else. Inside the LiDAR footprint all of the site model's EH
  is left out: its shell is the old, unmeasured one, and its furniture and equipment stand
  where that old shell had its walls (furnishing comes from the «Обставить» variants).
  Whatever EH has outside the footprint (the veranda) stays.

With "include_house": false in the config the house itself is left out: the plot around it,
for a scene that builds the house natively (scripts/build_pascal_context.py). With "groups"
(rows of building, storeys, classes) it writes a GLB per group into "groups_dir" instead.
"""

from __future__ import annotations

import collections
import json
import multiprocessing
import sys
from typing import Any

import ifcopenshell
import ifcopenshell.geom as geom
import ifcopenshell.util.element as uel
import numpy as np

#: Never drawn: room volumes, voids, helper volumes.
SKIP_CLASSES = ("IfcSpace", "IfcOpeningElement", "IfcVirtualElement")


def building_of(element: Any) -> str | None:
    node = uel.get_container(element) or uel.get_aggregate(element)
    while node is not None and not node.is_a("IfcBuilding"):
        node = uel.get_aggregate(node)
    return node.Name if node is not None else None


def drawable(f: ifcopenshell.file) -> list[Any]:
    return [
        e
        for e in f.by_type("IfcProduct")
        if e.Representation is not None and not any(e.is_a(c) for c in SKIP_CLASSES)
    ]


def world_boxes(settings: Any, f: ifcopenshell.file, elements: list[Any]) -> dict[int, np.ndarray]:
    """Element id -> [min xyz, max xyz] in world metres."""
    boxes: dict[int, np.ndarray] = {}
    if not elements:
        return boxes
    it = geom.iterator(settings, f, multiprocessing.cpu_count(), include=elements)
    if it.initialize():
        while True:
            shape = it.get()
            verts = np.asarray(shape.geometry.verts, dtype=float).reshape(-1, 3)
            if len(verts):
                m = np.asarray(shape.transformation.matrix, dtype=float).reshape(4, 4).T
                world = verts @ m[:3, :3].T + m[:3, 3]
                boxes[shape.id] = np.array([world.min(0), world.max(0)])
            if not it.next():
                break
    return boxes


def group_of(element: Any, groups: list[dict[str, Any]]) -> int | None:
    """The first row that names the element's building (ST: the plot), storey and class."""
    building = building_of(element) or "ST"
    container = uel.get_container(element) or uel.get_aggregate(element)
    storey = container.Name if container is not None else None
    for i, row in enumerate(groups):
        if row["building"] != building:
            continue
        if row.get("storeys") and storey not in row["storeys"]:
            continue
        if row.get("classes") and element.is_a() not in row["classes"]:
            continue
        return i
    return None


def write_glb(path: str, settings: Any, sources: list[tuple[Any, list[Any]]]) -> int:
    serializer = geom.serializers.glb(path, settings)
    serializer.setFile(sources[0][0])
    serializer.writeHeader()
    written = 0
    for f, elements in sources:
        it = geom.iterator(settings, f, multiprocessing.cpu_count(), include=elements)
        if it.initialize():
            while True:
                serializer.write(it.get())
                written += 1
                if not it.next():
                    break
    serializer.finalize()
    return written


def main(config_path: str) -> None:
    with open(config_path, encoding="utf-8") as fh:
        cfg = json.load(fh)
    site = ifcopenshell.open(cfg["site_ifc"])
    house = ifcopenshell.open(cfg["house_ifc"])
    house_building = cfg["house_building"]
    tolerance = float(cfg["footprint_tolerance_m"])

    settings = geom.settings()
    house_elements = drawable(house)
    house_walls = [e for e in house_elements if e.is_a("IfcWall")]
    wall_boxes = world_boxes(settings, house, house_walls)
    if not wall_boxes:
        raise SystemExit("No walls in the house model: cannot place it on the site.")
    lo = np.min([b[0] for b in wall_boxes.values()], axis=0)
    hi = np.max([b[1] for b in wall_boxes.values()], axis=0)
    footprint = [lo[0] - tolerance, lo[1] - tolerance, hi[0] + tolerance, hi[1] + tolerance]

    site_elements = drawable(site)
    site_boxes = world_boxes(settings, site, site_elements)
    kept, replaced = [], []
    for e in site_elements:
        box = site_boxes.get(e.id())
        if box is None:
            continue
        cx, cy = (box[0][:2] + box[1][:2]) / 2
        inside = footprint[0] <= cx <= footprint[2] and footprint[1] <= cy <= footprint[3]
        if building_of(e) == house_building and inside:
            replaced.append(e)
        else:
            kept.append(e)

    groups = cfg.get("groups")
    ungrouped: list[str] = []
    if groups:
        rows: dict[int, list[Any]] = collections.defaultdict(list)
        for e in kept:
            i = group_of(e, groups)
            if i is None:
                ungrouped.append(e.Name or e.GlobalId)
            else:
                rows[i].append(e)
        written = sum(
            write_glb(f"{cfg['groups_dir']}/{i}.glb", settings, [(site, elements)])
            for i, elements in sorted(rows.items())
        )
    else:
        sources = [(site, kept)]
        if cfg.get("include_house", True):
            sources.append((house, house_elements))
        written = write_glb(cfg["out_glb"], settings, sources)

    def count(elements: list[Any]) -> dict[str, dict[str, int]]:
        out: dict[str, collections.Counter[str]] = collections.defaultdict(collections.Counter)
        for e in elements:
            out[building_of(e) or "участок"][e.is_a()] += 1
        return {b: dict(sorted(c.items())) for b, c in sorted(out.items())}

    inventory = {
        "footprint_m": [round(v, 3) for v in footprint],
        "written": written,
        "ungrouped": ungrouped,
        "from_site_model": count(kept),
        "from_house_model": count(house_elements) if cfg.get("include_house", True) else {},
        "replaced_in_site_model": count(replaced),
    }
    with open(cfg["out_inventory"], "w", encoding="utf-8") as fh:
        json.dump(inventory, fh, ensure_ascii=False, indent=2)
    print("COMPOSITE_RESULT " + json.dumps({"written": written, "replaced": len(replaced)}))


if __name__ == "__main__":
    main(sys.argv[1])
