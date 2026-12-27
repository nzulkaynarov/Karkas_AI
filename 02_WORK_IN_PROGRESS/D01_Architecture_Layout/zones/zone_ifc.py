"""A zone draft as IFC for the owner's editor: <cad python> zone_ifc.py <zone.json> <out.ifc>

One element per named thing (its pieces are bodies of the same element), plain names, groups
as storeys, millimetres in the frame of the plot. Parts marked render_only are left out.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import ifcopenshell
import ifcopenshell.api.aggregate
import ifcopenshell.api.context
import ifcopenshell.api.material
import ifcopenshell.api.root
import ifcopenshell.api.spatial
import ifcopenshell.api.unit

COLOURS = {
    "concrete": (0.42, 0.41, 0.39), "plaster": (0.86, 0.84, 0.79), "plaster_in": (0.9, 0.89, 0.86),
    "cladding": (0.55, 0.36, 0.2), "wood_light": (0.72, 0.55, 0.36), "wood_floor": (0.5, 0.35, 0.22),
    "tile": (0.5, 0.49, 0.47), "roof": (0.16, 0.17, 0.18), "frame": (0.1, 0.1, 0.11),
    "door_steel": (0.2, 0.21, 0.22), "door_wood": (0.55, 0.38, 0.24), "glass": (0.6, 0.78, 0.82),
    "glass_frosted": (0.82, 0.88, 0.88), "glass_bronze": (0.6, 0.47, 0.35), "stove": (0.08, 0.08, 0.08),
    "stone": (0.3, 0.29, 0.28), "concrete_dark": (0.16, 0.16, 0.16), "stone_dark": (0.17, 0.17, 0.18),
    "dark_metal": (0.1, 0.1, 0.11), "membrane": (0.3, 0.3, 0.3), "sofa": (0.62, 0.59, 0.54), "water": (0.2, 0.45, 0.5), "white": (0.93, 0.93, 0.91), "deck": (0.6, 0.45, 0.3),
}  # fmt: skip
COLOURS |= {
    "fill": (0.55, 0.5, 0.42), "screed": (0.6, 0.6, 0.58), "travertine": (0.85, 0.8, 0.7),
    "mosaic": (0.35, 0.62, 0.7), "steel": (0.72, 0.73, 0.74), "plastic": (0.92, 0.92, 0.9),
    "wood": (0.5, 0.36, 0.24), "pvc": (0.8, 0.82, 0.82), "cloth": (0.8, 0.78, 0.72),
    "brick": (0.62, 0.36, 0.26), "gravel": (0.5, 0.5, 0.48), "drymix": (0.62, 0.61, 0.57),
    # the sauna's deck and the joists of its roof, by the very colours its file has
    "decking": (0.71, 0.604, 0.471), "alu": (0.604, 0.627, 0.651),
    "polymer": (0.62, 0.62, 0.6), "grate": (0.2, 0.2, 0.21), "paver": (0.66, 0.64, 0.6),
    "pvc_pipe": (0.75, 0.42, 0.2), "steel_dark": (0.2, 0.21, 0.22),
}  # fmt: skip
CLASS = {"Стены": "IfcWall", "Перегородки": "IfcWall", "Крыша": "IfcRoof", "Полы": "IfcSlab",
         "Фундамент": "IfcFooting", "Потолок": "IfcCovering", "Оборудование": "IfcFurniture"}  # fmt: skip

zone = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
f = ifcopenshell.file(schema="IFC4")
project = ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject", name=zone["title"])
ifcopenshell.api.unit.assign_unit(f, length={"is_metric": True, "raw": "MILLIMETERS"})
model = ifcopenshell.api.context.add_context(f, context_type="Model")
body = ifcopenshell.api.context.add_context(
    f, context_type="Model", context_identifier="Body", target_view="MODEL_VIEW", parent=model
)
site = ifcopenshell.api.root.create_entity(f, ifc_class="IfcSite", name="Участок")
building = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBuilding", name=zone["title"])
ifcopenshell.api.aggregate.assign_object(f, products=[site], relating_object=project)
ifcopenshell.api.aggregate.assign_object(f, products=[building], relating_object=site)
origin = f.createIfcLocalPlacement(
    None, f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, 0.0)))
)
styles: dict[str, object] = {}
#: Where the description names its materials plainly, the file names them so and gives every
#: element its material: the quantities are then summed by material, and a colour keeps its name.
NAMES: dict[str, str] = zone.get("materials", {})
materials: dict[str, object] = {}


def style(mat: str) -> object:
    if mat not in styles:
        shade = f.createIfcSurfaceStyleShading(
            f.createIfcColourRgb(None, *COLOURS[mat]),
            0.6 if mat.startswith("glass") else 0.45 if mat == "water" else 0.0,
        )
        styles[mat] = f.createIfcSurfaceStyle(NAMES.get(mat, mat), "BOTH", [shade])
    return styles[mat]


def brep(part: dict) -> object:
    poly = part["poly"]
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(poly, poly[1:] + poly[:1], strict=True))
    if area < 0:  # counter-clockwise in x–z, so every face looks outwards
        poly = poly[::-1]
    n = len(poly)
    if part.get("axis") == "z":  # an upright body: the polygon is in plan, turned so it looks down
        poly = poly[::-1]
        near = [f.createIfcCartesianPoint((float(x), float(y), float(part["y0"]))) for x, y in poly]
        far = [f.createIfcCartesianPoint((float(x), float(y), float(part["y1"]))) for x, y in poly]
    elif part.get("axis") == "x":  # pushed along x: the polygon is in y–z
        poly = poly[::-1]
        near = [f.createIfcCartesianPoint((float(part["y0"]), float(y), float(z))) for y, z in poly]
        far = [f.createIfcCartesianPoint((float(part["y1"]), float(y), float(z))) for y, z in poly]
    else:
        near = [f.createIfcCartesianPoint((float(x), float(part["y0"]), float(z))) for x, z in poly]
        far = [f.createIfcCartesianPoint((float(x), float(part["y1"]), float(z))) for x, z in poly]
    loops = [near, far[::-1]] + [
        [near[i], far[i], far[(i + 1) % n], near[(i + 1) % n]] for i in range(n)
    ]
    faces = [
        f.createIfcFace([f.createIfcFaceOuterBound(f.createIfcPolyLoop(loop), True)])
        for loop in loops
    ]
    item = f.createIfcFacetedBrep(f.createIfcClosedShell(faces))
    f.createIfcStyledItem(item, [style(part["mat"])], None)
    return item


groups: dict[str, list[object]] = {}
elements: dict[tuple[str, str], list[dict]] = {}
for part in zone["parts"]:
    if not part.get("render_only"):
        elements.setdefault((part["group"], part["element"]), []).append(part)
for (group, name), pieces in elements.items():
    kind = pieces[0].get("ifc") or CLASS.get(group, "IfcBuildingElementProxy")
    if group == "Окна и двери":
        kind = "IfcDoor" if name.startswith("Дверь") else "IfcWindow"
    element = ifcopenshell.api.root.create_entity(f, ifc_class=kind, name=name)
    element.ObjectPlacement = origin
    shape = f.createIfcShapeRepresentation(body, "Body", "Brep", [brep(p) for p in pieces])
    element.Representation = f.createIfcProductDefinitionShape(None, None, [shape])
    groups.setdefault(group, []).append(element)
    made_of = NAMES.get(pieces[0]["mat"])
    if made_of:
        if made_of not in materials:
            materials[made_of] = ifcopenshell.api.material.add_material(f, name=made_of)
        ifcopenshell.api.material.assign_material(
            f, products=[element], material=materials[made_of]
        )
for group, members in groups.items():
    storey = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBuildingStorey", name=group)
    ifcopenshell.api.aggregate.assign_object(f, products=[storey], relating_object=building)
    ifcopenshell.api.spatial.assign_container(f, products=members, relating_structure=storey)
f.write(sys.argv[2])
print(len(elements), "elements in", len(groups), "groups")
