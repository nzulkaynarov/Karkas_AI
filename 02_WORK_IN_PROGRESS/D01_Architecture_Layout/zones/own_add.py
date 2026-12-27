"""A draft's elements added to an object's own file, each into the group of its name.

Run in the CAD runtime Python: own_add.py <object.ifc> <draft.ifc> <out.ifc>
"""

from __future__ import annotations

import sys

import ifcopenshell
import ifcopenshell.api.material
import ifcopenshell.api.root
import ifcopenshell.api.spatial
import ifcopenshell.util.element as el
import ifcopenshell.util.unit

f, draft = ifcopenshell.open(sys.argv[1]), ifcopenshell.open(sys.argv[2])
scale = ifcopenshell.util.unit.calculate_unit_scale
if abs(scale(f) - scale(draft)) > 1e-9:
    raise SystemExit("the two files are in different units")
groups = {s.Name: s for s in f.by_type("IfcBuildingStorey")}
stand = {(el.get_container(e).Name, e.Name) for e in f.by_type("IfcElement") if el.get_container(e)}
context = next(e for e in f.by_type("IfcElement") if e.Representation).Representation
context = context.Representations[0].ContextOfItems
materials = {m.Name: m for m in f.by_type("IfcMaterial")}
for e in draft.by_type("IfcElement"):
    group = el.get_container(e).Name
    if (group, e.Name) in stand:
        raise SystemExit(f"«{group}: {e.Name}» is in the file already")
    new = ifcopenshell.api.root.create_entity(f, ifc_class=e.is_a(), name=e.Name)
    new.GlobalId = e.GlobalId
    items = []
    for item in e.Representation.Representations[0].Items:
        items.append(f.add(item))
        for styled in item.StyledByItem:
            f.add(styled)
    shape = f.createIfcShapeRepresentation(context, "Body", "Brep", items)
    new.Representation = f.createIfcProductDefinitionShape(None, None, [shape])
    zero = f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, 0.0)))
    new.ObjectPlacement = f.createIfcLocalPlacement(None, zero)
    ifcopenshell.api.spatial.assign_container(f, products=[new], relating_structure=groups[group])
    if material := el.get_material(e):
        if material.Name not in materials:
            materials[material.Name] = ifcopenshell.api.material.add_material(f, material.Name)
        ifcopenshell.api.material.assign_material(
            f, products=[new], material=materials[material.Name]
        )
    print("added:", group, "|", e.Name)
f.write(sys.argv[3])
