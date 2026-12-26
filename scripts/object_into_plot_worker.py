"""An object's own file laid over the file of the whole plot.

Runs in the CAD runtime Python:
    /data/luna-cad/runtime/freecad/usr/bin/python object_into_plot_worker.py \\
        <Весь_участок.ifc> <object.ifc> <out.ifc> <building name> [--skip NAME]...
        [--left-out NAME]... [--replaces NAME]...

A detailed object comes as a file of its own, in its own units, with its groups as storeys.
The plot takes new objects only from a returned file of the whole plot
(`scripts/check_base_return.py`, `apply_base_return.py --new`), so this writes that file: the
plot as it was given out, plus the object's elements under one building, each in its group,
under its name and id, in the colours and with the names of the materials of its file. Nothing
of the plot itself is touched but what the object takes the place of (`--replaces`: the
volume that marked its zone), which the file then lacks; what the object's file carries only
for context (the fences, a neighbour's strip) is left out by name (`--skip`; `--left-out`
is the same for a name the file may no longer have). An object that already stands on the
plot under that building gives way to its new file: what the file kept is known by its id,
the rest reads as taken away or as new.
"""

import argparse

import ifcopenshell
import ifcopenshell.api.aggregate
import ifcopenshell.api.material
import ifcopenshell.api.root
import ifcopenshell.api.spatial
import ifcopenshell.api.style
import ifcopenshell.geom
import ifcopenshell.util.element as el
import numpy as np


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("plot")
    parser.add_argument("object")
    parser.add_argument("out")
    parser.add_argument("building")
    parser.add_argument("--skip", action="append", default=[], metavar="NAME")
    parser.add_argument("--left-out", action="append", default=[], metavar="NAME")
    parser.add_argument("--replaces", action="append", default=[], metavar="NAME")
    args = parser.parse_args()

    f, obj = ifcopenshell.open(args.plot), ifcopenshell.open(args.object)
    names = {e.Name for e in obj.by_type("IfcElement")}
    if unknown := set(args.skip) - names:
        raise SystemExit(f"no such element in the object's file: {sorted(unknown)}")
    for name in args.replaces:
        stood = [e for e in f.by_type("IfcElement") if e.Name == name]
        if len(stood) != 1:
            raise SystemExit(f"{len(stood)} objects of the plot are called «{name}»")
        ifcopenshell.api.root.remove_product(f, product=stood[0])
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    context = f.by_type("IfcElement")[0].Representation.Representations[0].ContextOfItems
    left_out = {*args.skip, *args.left_out}
    groups: dict[str, object] = {}
    building = next((b for b in f.by_type("IfcBuilding") if b.Name == args.building), None)
    if building is None:
        building = ifcopenshell.api.root.create_entity(
            f, ifc_class="IfcBuilding", name=args.building
        )
        ifcopenshell.api.aggregate.assign_object(
            f, products=[building], relating_object=f.by_type("IfcSite")[0]
        )
    else:  # the object as it stood gives way to its file
        for part in el.get_decomposition(building):
            if part.is_a("IfcBuildingStorey"):
                groups[part.Name] = part
            elif part.is_a("IfcElement"):
                ifcopenshell.api.root.remove_product(f, product=part)
    styles: dict[int, object] = {}
    materials = {m.Name: m for m in f.by_type("IfcMaterial")}

    def style_of(shading) -> object:
        """The object's own style, written once: its name, colour and transparency."""
        if shading.id() not in styles:
            holder = next(h for h in obj.get_inverse(shading) if h.is_a("IfcSurfaceStyle"))
            c = shading.SurfaceColour
            s = ifcopenshell.api.style.add_style(f, name=holder.Name)
            ifcopenshell.api.style.add_surface_style(
                f,
                style=s,
                ifc_class="IfcSurfaceStyleShading",
                attributes={
                    "SurfaceColour": {"Name": None, "Red": c.Red, "Green": c.Green, "Blue": c.Blue},
                    "Transparency": shading.Transparency or 0.0,
                },
            )
            styles[shading.id()] = s
        return styles[shading.id()]

    taken = 0
    for e in obj.by_type("IfcElement"):
        if e.Name in left_out or not e.Representation:
            continue
        g = ifcopenshell.geom.create_shape(settings, e).geometry
        verts, faces = np.array(g.verts).reshape(-1, 3), np.array(g.faces).reshape(-1, 3)
        ids = np.array(g.material_ids)
        items = []
        for m in sorted(set(ids.tolist())):
            corners = np.round(verts[faces[ids == m]].reshape(-1, 3), 6)
            points, index = np.unique(corners, axis=0, return_inverse=True)
            index = index.reshape(-1, 3)
            index = index[[len(set(t)) == 3 for t in index.tolist()]]
            item = f.createIfcTriangulatedFaceSet(
                f.createIfcCartesianPointList3D([tuple(map(float, p)) for p in points]),
                None,
                False,
                [tuple(int(i) + 1 for i in t) for t in index],
                None,
            )
            if m >= 0:
                shading = obj.by_id(int(g.materials[m].name.rsplit("-", 1)[-1]))
                ifcopenshell.api.style.assign_item_style(f, item=item, style=style_of(shading))
            items.append(item)
        n = ifcopenshell.api.root.create_entity(f, ifc_class=e.is_a(), name=e.Name)
        n.GlobalId = e.GlobalId  # the object's own: its next file is known by it
        n.ObjectPlacement = f.createIfcLocalPlacement(
            None, f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, 0.0)))
        )
        body = f.createIfcShapeRepresentation(context, "Body", "Tessellation", items)
        n.Representation = f.createIfcProductDefinitionShape(None, None, [body])
        holder = el.get_container(e)  # an editor may leave a thing outside every group
        group = (holder.Name if holder is not None else "") or "Без группы"
        if group not in groups:
            groups[group] = ifcopenshell.api.root.create_entity(
                f, ifc_class="IfcBuildingStorey", name=group
            )
            ifcopenshell.api.aggregate.assign_object(
                f, products=[groups[group]], relating_object=building
            )
        ifcopenshell.api.spatial.assign_container(f, products=[n], relating_structure=groups[group])
        if material := el.get_material(e):
            name = material.Name
            if name not in materials:
                materials[name] = ifcopenshell.api.material.add_material(f, name=name)
            ifcopenshell.api.material.assign_material(f, products=[n], material=materials[name])
        taken += 1
    f.write(args.out)
    print(
        f"{taken} elements of «{args.building}» in {len(groups)} groups, {len(left_out)} left out"
    )


if __name__ == "__main__":
    main()
