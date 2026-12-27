"""The sauna's file with its south platform opened to the podium, on the owner's word of 27.12.

Two things of the author's file change and nothing else: the platform loses its own steps (the
ramp comes up in their place), the railing loses its western half, where
the podium's floor is now level with the platform. Every other element keeps its body, name and id.
Run with the CAD runtime Python: python sauna_passage.py <sauna.ifc> <out.ifc> [<swap.json>]
(swap.json gives `pool_render.py` the two changed bodies.)
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import ifcopenshell
import ifcopenshell.geom
import ifcopenshell.util.element
import numpy as np

#: element → what is cut out of it: west, south, bottom, east, north, top, mm in the plot
CUTS = {
    "Площадка у южного торца и ступени в сад": (24000.0, 14000.0, -100.0, 29900.0, 15550.0, 600.0),
    "Ограждение площадки у южного торца": (24100.0, 15500.0, 400.0, 26200.0, 16900.0, 1600.0),
}


def mesh(shape: Any) -> tuple[np.ndarray, np.ndarray]:
    return (
        np.array(shape.verts).reshape(-1, 3) * 1000,
        np.array(shape.faces).reshape(-1, 3),
    )


def main() -> None:
    f = ifcopenshell.open(sys.argv[1])
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    swaps = []
    for name, (x0, y0, z0, x1, y1, z1) in CUTS.items():
        element = next(p for p in f.by_type("IfcProduct") if p.Name == name)
        was, _ = mesh(ifcopenshell.geom.create_shape(settings, element).geometry)
        shape = element.Representation.Representations[0]
        corner = f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((x0, y0, z0)))
        block = f.createIfcBlock(corner, x1 - x0, y1 - y0, z1 - z0)
        styles = {s for i in shape.Items for t in i.StyledByItem for s in t.Styles}
        kept, earlier = [], list(shape.Items)
        for item in shape.Items:
            shape.Items = [item]
            body, _ = mesh(ifcopenshell.geom.create_shape(settings, element).geometry)
            if (body.min(0) >= (x0, y0, z0)).all() and (body.max(0) <= (x1, y1, z1)).all():
                continue  # the whole body goes
            if (body.min(0) >= (x1, y1, z1)).any() or (body.max(0) <= (x0, y0, z0)).any():
                kept.append(item)
                continue
            shape.Items = [f.createIfcBooleanResult("DIFFERENCE", item, block)]
            shape.RepresentationType = "CSG"
            verts, faces = mesh(ifcopenshell.geom.create_shape(settings, element).geometry)
            points = [f.createIfcCartesianPoint([round(float(c), 2) for c in v]) for v in verts]
            shell = f.createIfcClosedShell([
                f.createIfcFace([f.createIfcFaceOuterBound(f.createIfcPolyLoop([points[i] for i in t]), True)])
                for t in faces.tolist()
            ])  # fmt: skip
            body = f.createIfcFacetedBrep(shell)
            if styles:
                f.createIfcStyledItem(body, list(styles), None)
            kept.append(body)
        shape.Items = kept
        shape.RepresentationType = "Brep"
        for result in f.by_type("IfcBooleanResult"):
            f.remove(result)
        for item in [
            i for i in earlier if i not in kept
        ]:  # the bodies as they were leave the file with their colour links
            for link in item.StyledByItem:
                f.remove(link)
            ifcopenshell.util.element.remove_deep2(f, item)
        ifcopenshell.util.element.remove_deep2(f, block)
        now, faces = mesh(ifcopenshell.geom.create_shape(settings, element).geometry)
        print(name, was.min(0).round(), was.max(0).round(), "→", now.min(0).round(), now.max(0).round())  # fmt: skip
        swaps.append(
            {
                "name": name,
                "was": [*was.min(0).tolist(), *was.max(0).tolist()],
                "verts": now.round(1).tolist(),
                "faces": faces.tolist(),
            }
        )
    f.write(sys.argv[2])
    if len(sys.argv) > 3:
        Path(sys.argv[3]).write_text(json.dumps(swaps, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
