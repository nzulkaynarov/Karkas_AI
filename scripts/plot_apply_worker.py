"""A person's edits of the plot, written into the site model.

Runs in the CAD runtime Python:
    /data/luna-cad/runtime/freecad/usr/bin/python scripts/plot_apply_worker.py \\
        <yangibazar.ifc> <returned.ifc> <edits.json> <out.ifc>

`services/base_return.py` decides what is an edit (`compare_plot`); here the bodies go over.
An edit is one of
    {"do": "replace", "tag": <code>[/<part>], "steps": [...], "paint": bool}
    {"do": "add", "like": <code> or "", "name": <name>, "place": <building · group> or "",
     "gid": ..., "steps": [...]}
    {"do": "remove", "tag": <code>[/<part>]}
    {"do": "name", "tag": <code>[/<part>], "name": <name> or "", "place": <building · group> or ""}
where `steps` are the numbers of the elements of the returned file the body comes from. An
element nobody edited keeps its body, its colours and its GlobalId untouched.
"""

import json
import re
import sys

import ifcopenshell
import ifcopenshell.api.material
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.api.spatial
import ifcopenshell.api.style
import ifcopenshell.geom
import ifcopenshell.guid
import ifcopenshell.util.element as el
import numpy as np

ADDED = "Добавлено владельцем"
SAME_COLOUR = 0.02  # SketchUp keeps a colour in 256 steps


class Site:
    def __init__(self, path: str, returned: str) -> None:
        self.f = ifcopenshell.open(path)
        self.returned = ifcopenshell.open(returned)
        self.settings = ifcopenshell.geom.settings()
        self.settings.set("use-world-coords", True)
        self.by_code = {e.Name: e for e in self.f.by_type("IfcElement")}
        self.ids = {r.GlobalId for r in self.f.by_type("IfcRoot")}

    # --- colours ---

    def said(self, material) -> str:
        """The name the returned file gives a colour; SketchUp gives none."""
        kind, _, number = material.name.rpartition("-")
        if kind != "IfcSurfaceStyleShading" or not number.isdigit():
            return ""
        holders = self.returned.get_inverse(self.returned.by_id(int(number)))
        return next((h.Name or "" for h in holders if h.is_a("IfcSurfaceStyle")), "")

    def style(self, colour: tuple, own: list, said: str = ""):
        """The style of a colour: the element's own, any of the model, else a new one.

        A colour the file names keeps its name: the style of that name and colour, else a new
        one under it, numbered when another colour already has the name.
        """

        def fits(style) -> bool:
            s = style.Styles[0]
            c = s.SurfaceColour
            have = (c.Red, c.Green, c.Blue, s.Transparency or 0.0)
            return all(abs(a - b) <= SAME_COLOUR for a, b in zip(have, colour, strict=True))

        under = re.compile(rf"{re.escape(said)}(?: \d+)?") if said else None
        for s in [*own, *self.f.by_type("IfcSurfaceStyle")]:
            if fits(s) and (under is None or under.fullmatch(s.Name or "")):
                return s
        names = {s.Name for s in self.f.by_type("IfcSurfaceStyle")}
        if said:
            name = next(
                n for i in range(1, 10_000) if (n := said if i == 1 else f"{said} {i}") not in names
            )
        else:
            n = next(i for i in range(1, 10_000) if f"Цвет владельца {i:02d}" not in names)
            name = f"Цвет владельца {n:02d}"
        s = ifcopenshell.api.style.add_style(self.f, name=name)
        r, g, b, t = colour
        ifcopenshell.api.style.add_surface_style(
            self.f,
            style=s,
            ifc_class="IfcSurfaceStyleShading",
            attributes={
                "SurfaceColour": {"Name": None, "Red": r, "Green": g, "Blue": b},
                "Transparency": t,
            },
        )
        return s

    # --- bodies ---

    def bodies(self, steps: list[int], own: list, paint: bool) -> list:
        """The returned body, one item per colour. Without `paint` it keeps its own colour."""
        found: dict = {}
        for step in steps:
            g = ifcopenshell.geom.create_shape(self.settings, self.returned.by_id(step)).geometry
            verts, faces = np.array(g.verts).reshape(-1, 3), np.array(g.faces).reshape(-1, 3)
            ids = np.array(g.material_ids)
            for m in sorted(set(ids.tolist())):
                colour, said = (1.0, 1.0, 1.0, 0.0), ""
                if m >= 0:
                    c, t = g.materials[m].diffuse, g.materials[m].transparency
                    colour = (c.r(), c.g(), c.b(), 0.0 if t != t else t)
                    said = self.said(g.materials[m])
                style = self.style(colour, own, said) if paint or not own else own[0]
                found.setdefault(style.id(), (style, []))[1].append(verts[faces[ids == m]])
        items = []
        for style, triangles in found.values():
            corners = np.round(np.concatenate(triangles).reshape(-1, 3), 6)
            points, index = np.unique(corners, axis=0, return_inverse=True)
            index = index.reshape(-1, 3)
            index = index[[len(set(t)) == 3 for t in index.tolist()]]
            item = self.f.createIfcTriangulatedFaceSet(
                self.f.createIfcCartesianPointList3D([tuple(map(float, p)) for p in points]),
                None,
                False,
                [tuple(int(i) + 1 for i in t) for t in index],
                None,
            )
            ifcopenshell.api.style.assign_item_style(self.f, item=item, style=style)
            items.append(item)
        return items

    def part(self, tag: str):
        """An element, its representation and the item the part stands for (None: the whole).

        The parts are numbered as `plot_export_worker.add_plot` gives them out: by material,
        in the order the geometry engine lists them.
        """
        code, _, number = tag.partition("/")
        e = self.by_code[code]
        rep = e.Representation.Representations[0]
        g = ifcopenshell.geom.create_shape(self.settings, e).geometry
        used = sorted(set(np.array(g.material_ids).tolist()))
        if len(used) == 1:
            return e, rep, None
        shading = int(g.materials[used[int(number or 1) - 1]].name.rsplit("-", 1)[-1])
        item = next(i for i in rep.Items if style_of(i).Styles[0].id() == shading)
        return e, rep, item

    def replace(self, target: tuple, steps: list[int], paint: bool) -> None:
        e, rep, item = target
        old = [item] if item else list(rep.Items)
        new = self.bodies(steps, [style_of(i) for i in old], paint)
        at = list(rep.Items).index(old[0])
        rest = [i for i in rep.Items if i not in old]
        rep.Items = [*rest[:at], *new, *rest[at:]]
        self.drop(old)
        if paint:
            self.material(e)

    def remove(self, target: tuple) -> None:
        e, rep, item = target
        if item and len(rep.Items) > 1:
            rep.Items = [i for i in rep.Items if i != item]
            self.drop([item])
            return
        del self.by_code[e.Name]
        ifcopenshell.api.root.remove_product(self.f, product=e)

    def drop(self, items: list) -> None:
        for i in items:
            for styled in i.StyledByItem:
                self.f.remove(styled)
            points = i.Coordinates
            self.f.remove(i)
            if not self.f.get_inverse(points):
                self.f.remove(points)

    def material(self, e) -> None:
        """The material of an element says what its bodies are painted with."""
        names = [style_of(i).Name for i in e.Representation.Representations[0].Items]
        ifcopenshell.api.material.unassign_material(self.f, products=[e])
        have = {m.Name: m for m in self.f.by_type("IfcMaterial")}
        first = have.get(names[0]) or ifcopenshell.api.material.add_material(self.f, name=names[0])
        ifcopenshell.api.material.assign_material(self.f, products=[e], material=first)

    # --- new objects ---

    def name(self, tag: str, name: str, place: str) -> None:
        """The owner's own words for an element or a part; the import's stay beside them."""
        code, _, number = tag.partition("/")
        n = f" {int(number)}" if int(number or 1) > 1 else ""
        e = self.by_code[code]
        words = {f"OwnerName{n}": name, f"OwnerPlace{n}": place}
        self.say(e, {k: v for k, v in words.items() if v})

    def say(self, e, properties: dict) -> None:
        pset = next(
            (r.RelatingPropertyDefinition for r in e.IsDefinedBy
             if r.RelatingPropertyDefinition.Name == "DH_Source"),
            None,
        )  # fmt: skip
        pset = pset or ifcopenshell.api.pset.add_pset(self.f, product=e, name="DH_Source")
        ifcopenshell.api.pset.edit_pset(self.f, pset=pset, properties=properties)

    def add(self, like: str, name: str, place: str, gid: str, steps: list[int]) -> None:
        f = self.f
        if like:
            code, _, _ = like.partition("/")
            model = self.by_code[code]
            own = [style_of(i) for i in model.Representation.Representations[0].Items]
            cls, where, said = model.is_a(), el.get_container(model), model.Description
            path = el.get_psets(model)["DH_Source"]["SketchUpPath"]
            stem = code.rsplit("_", 1)[0]
        else:
            model = next(e for n, e in self.by_code.items() if n.startswith("ST_"))
            own, cls, where, said = [], "IfcBuildingElementProxy", el.get_container(model), name
            path, stem = f"{ADDED} / {name}", "ST_GR_Added"
        numbers = [int(m[1]) for n in self.by_code if (m := re.fullmatch(rf"{stem}_(\d+)", n))]
        e = ifcopenshell.api.root.create_entity(
            f, ifc_class=cls, name=f"{stem}_{max(numbers, default=0) + 1:02d}"
        )
        e.Description = said
        if gid and gid not in self.ids:
            e.GlobalId = gid
        self.ids.add(e.GlobalId)
        e.ObjectPlacement = f.createIfcLocalPlacement(
            None, f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, 0.0)))
        )
        context = model.Representation.Representations[0].ContextOfItems
        body = f.createIfcShapeRepresentation(
            context, "Body", "Tessellation", self.bodies(steps, own, paint=True)
        )
        e.Representation = f.createIfcProductDefinitionShape(None, None, [body])
        ifcopenshell.api.spatial.assign_container(f, products=[e], relating_structure=where)
        words = {"SketchUpPath": path, "OwnerName": name, "OwnerPlace": place}
        self.say(e, {k: v for k, v in words.items() if v})
        self.by_code[e.Name] = e
        self.material(e)


def style_of(item):
    return item.StyledByItem[0].Styles[0]


def main(site_path: str, returned: str, edits_path: str, target_path: str) -> None:
    site = Site(site_path, returned)
    with open(edits_path, encoding="utf-8") as f:
        edits = json.load(f)
    # a new or a missing item renumbers the parts of its element: find them all first
    bodies = ("replace", "remove")
    targets = [site.part(e["tag"]) if e["do"] in bodies else None for e in edits]
    for e in edits:
        if e["do"] == "add":
            site.add(e["like"], e["name"], e["place"], e["gid"], e["steps"])
        if e["do"] == "name":
            site.name(e["tag"], e["name"], e["place"])
    for e, target in zip(edits, targets, strict=True):
        if e["do"] == "replace":
            site.replace(target, e["steps"], e["paint"])
    for e, target in zip(edits, targets, strict=True):
        if e["do"] == "remove":
            site.remove(target)
    site.f.write(target_path)


if __name__ == "__main__":
    main(*sys.argv[1:5])
