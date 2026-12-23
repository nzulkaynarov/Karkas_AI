"""The house for a person's 3D editor: plain names, one solid body per element.

Runs in the CAD runtime Python (ifcopenshell, shapely, numpy):
    /data/luna-cad/runtime/freecad/usr/bin/python scripts/base_export_worker.py \
        <dream_home.ifc> <base_plan.json> <out.ifc> [<yangibazar.ifc> <plot.ifc>]

With the last two it also writes the whole plot: the same house and around it every other
object of the site model (`scripts/plot_export_worker.py`).

The base model is written for programs: codes for names, a wall as three layers, the floor
as twenty boxes, the holes as separate bodies. An editor such as SketchUp shows each of
those as a nameless component, and a hole has to be moved in every layer. Here the same
geometry is written for a person: `Дверь 03 · Котельная — улица`, a wall as one body with its
holes cut, a floor per zone, a ceiling per room, no opening or room volumes. An element that
stands for one element of the base keeps its GlobalId and carries the base's name in `Tag`,
so a returned file is matched whatever the person renamed (`services/base_return.py`).
"""

import json
import sys
import uuid

import ifcopenshell
import ifcopenshell.api.aggregate
import ifcopenshell.api.context
import ifcopenshell.api.geometry
import ifcopenshell.api.project
import ifcopenshell.api.root
import ifcopenshell.api.spatial
import ifcopenshell.api.style
import ifcopenshell.api.unit
import ifcopenshell.geom
import ifcopenshell.guid
import ifcopenshell.util.element as el
import numpy as np
from base_return_worker import read
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

M = 0.001
STAMP = "2000-01-01T00:00:00"  # a constant date: the same base gives the same file
STOREYS = {"EH_F0": "Фундамент", "EH_E1": "1 этаж", "EH_R": "Крыша"}
#: name → (red, green, blue, transparency)
COLOURS = {
    "Стена несущая": (0.86, 0.80, 0.70, 0.0),
    "Перегородка": (0.93, 0.93, 0.90, 0.0),
    "Фундамент": (0.62, 0.62, 0.60, 0.0),
    "Пол": (0.78, 0.77, 0.74, 0.0),
    "Потолок": (0.95, 0.95, 0.93, 0.0),
    "Перекрытие": (0.70, 0.70, 0.68, 0.0),
    "Окно": (0.60, 0.78, 0.88, 0.5),
    "Дверь": (0.55, 0.40, 0.28, 0.0),
    "Кровля": (0.55, 0.55, 0.55, 0.0),
}


class Out:
    """The file being written."""

    def __init__(self) -> None:
        self.f = f = ifcopenshell.api.project.create_file(version="IFC4")
        self.project = ifcopenshell.api.root.create_entity(
            f, ifc_class="IfcProject", name="Янгибазар"
        )
        units = [
            ifcopenshell.api.unit.add_si_unit(f, unit_type=t)
            for t in ("LENGTHUNIT", "AREAUNIT", "VOLUMEUNIT")
        ]
        ifcopenshell.api.unit.assign_unit(f, units=units)
        model = ifcopenshell.api.context.add_context(f, context_type="Model")
        self.body = ifcopenshell.api.context.add_context(
            f,
            context_type="Model",
            context_identifier="Body",
            target_view="MODEL_VIEW",
            parent=model,
        )
        self.site = self.part("IfcSite", "Участок", self.project)
        self.building = self.part("IfcBuilding", "Старый дом", self.site)
        self.storeys: dict = {}
        self.styles: dict = {}
        for name, (r, g, b, t) in COLOURS.items():
            style = ifcopenshell.api.style.add_style(f, name=name)
            ifcopenshell.api.style.add_surface_style(
                f,
                style=style,
                ifc_class="IfcSurfaceStyleShading",
                attributes={
                    "SurfaceColour": {"Name": None, "Red": r, "Green": g, "Blue": b},
                    "Transparency": t,
                },
            )
            self.styles[name] = style

    def part(self, cls: str, name: str, whole):
        e = ifcopenshell.api.root.create_entity(self.f, ifc_class=cls, name=name)
        ifcopenshell.api.aggregate.assign_object(self.f, products=[e], relating_object=whole)
        return e

    def add(self, cls: str, name: str, storey: str, item, colour: str, source) -> None:
        """One element with one body. `source` is the base's element, or the code of a part."""
        f = self.f
        e = ifcopenshell.api.root.create_entity(f, ifc_class=cls, name=name)
        if isinstance(source, str):
            e.Tag = source
        else:
            e.GlobalId, e.Tag, e.Description = source.GlobalId, source.Name, source.Description
        ifcopenshell.api.geometry.edit_object_placement(f, product=e)
        kind = "SweptSolid" if item.is_a("IfcExtrudedAreaSolid") else "Tessellation"
        rep = f.createIfcShapeRepresentation(self.body, "Body", kind, [item])
        ifcopenshell.api.style.assign_item_style(f, item=item, style=self.styles[colour])
        ifcopenshell.api.geometry.assign_representation(f, product=e, representation=rep)
        ifcopenshell.api.spatial.assign_container(
            f, products=[e], relating_structure=self.storeys[storey]
        )

    def extrude(self, shape: Polygon, origin, axis, ref, depth: float):
        """A flat outline with holes pushed out by `depth`, all in mm."""
        f = self.f

        def line(ring):
            pts = [f.createIfcCartesianPoint((x * M, y * M)) for x, y in list(ring.coords)[:-1]]
            return f.createIfcPolyline([*pts, pts[0]])

        outer = line(shape.exterior)
        if shape.interiors:
            profile = f.createIfcArbitraryProfileDefWithVoids(
                "AREA", None, outer, [line(r) for r in shape.interiors]
            )
        else:
            profile = f.createIfcArbitraryClosedProfileDef("AREA", None, outer)
        place = f.createIfcAxis2Placement3D(
            f.createIfcCartesianPoint(tuple(float(v) * M for v in origin)),
            f.createIfcDirection(axis),
            f.createIfcDirection(ref),
        )
        return f.createIfcExtrudedAreaSolid(
            profile, place, f.createIfcDirection((0.0, 0.0, 1.0)), depth * M
        )

    def standing(self, b, along: str, holes=()):
        """A box seen from its long side, the holes [from, to, bottom, top] cut through."""
        a = "xy".index(along)
        side = box(b[a], b[2], b[a + 3], b[5])
        if holes:
            side = side.difference(unary_union([box(h[0], h[2], h[1], h[3]) for h in holes]))
        if side.geom_type != "Polygon":
            raise ValueError(f"the holes cut the body into {side.geom_type}")
        side = side.simplify(0)
        if along == "x":
            return self.extrude(side, (0, b[4], 0), (0.0, -1.0, 0.0), (1.0, 0.0, 0.0), b[4] - b[1])
        return self.extrude(side, (b[0], 0, 0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), b[3] - b[0])

    def lying(self, shape: Polygon, z0: float, z1: float):
        """An outline of the plan from z0 up to z1."""
        return self.extrude(shape, (0, 0, z0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0), z1 - z0)

    def mesh(self, verts, faces):
        points = self.f.createIfcCartesianPointList3D([tuple(map(float, p)) for p in verts])
        index = [tuple(int(i) + 1 for i in face) for face in faces]
        return self.f.createIfcTriangulatedFaceSet(points, None, False, index, None)


class Plan:
    """Where an element stands, in words."""

    def __init__(self, data: dict) -> None:
        self.rooms = sorted(data["rooms"], key=lambda r: r["number"])
        self.walls = {w["name"]: w for w in data["walls"]}
        self.outline = data["outline"]

    def touching(self, x0, y0, x1, y1, pad: float = 30) -> list[str]:
        zone = box(x0 - pad, y0 - pad, x1 + pad, y1 + pad)
        return [
            r["name"]
            for r in self.rooms
            if Polygon(r["outline"]).intersection(zone).area > pad * pad
        ]

    def beside(self, name: str, a0: float | None = None, a1: float | None = None):
        """Rooms on the low and on the high side of a wall, or of a stretch of it."""
        w = self.walls[name]
        x0, y0, x1, y1 = w["rect"]
        if w["axis"] == "x":
            p, q = (x0 if a0 is None else a0), (x1 if a1 is None else a1)
            return self.touching(p + 31, y0 - 60, q - 31, y0), self.touching(
                p + 31, y1, q - 31, y1 + 60
            )
        p, q = (y0 if a0 is None else a0), (y1 if a1 is None else a1)
        return self.touching(x0 - 60, p + 31, x0, q - 31), self.touching(
            x1, p + 31, x1 + 60, q - 31
        )

    def side(self, name: str) -> str:
        """The side of the house an outer wall stands on."""
        w = self.walls[name]
        x0, y0, x1, y1 = w["rect"]
        if w["axis"] == "x":
            return "юг" if y0 - self.outline[1] < self.outline[3] - y1 else "север"
        return "запад" if x0 - self.outline[0] < self.outline[2] - x1 else "восток"

    def wall(self, name: str) -> str:
        w = self.walls[name]
        if w["outer"]:
            return f"наружная, {self.side(name)}"
        low, high = self.beside(name)
        low, high = [r for r in low if r not in high], [r for r in high if r not in low]
        if len(low) + len(high) <= 3:
            return f"{', '.join(low)} — {', '.join(high)}"
        if len(high) == 1:
            return f"{high[0]}, {'юг' if w['axis'] == 'x' else 'запад'}"
        if len(low) == 1:
            return f"{low[0]}, {'север' if w['axis'] == 'x' else 'восток'}"
        return "внутренняя"

    def opening(self, name: str) -> str:
        for w in self.walls.values():
            for o in w["openings"]:
                if o["name"] != name:
                    continue
                k = 0 if w["axis"] == "x" else 1
                low, high = self.beside(w["name"], o["rect"][k], o["rect"][k + 2])
                rooms = [*low, *high]
                if o["kind"] == "window":
                    return f"{', '.join(rooms)}, {self.side(w['name'])}"
                return " — ".join(rooms if not w["outer"] else [*rooms, "улица"])
        return ""


def number(name: str) -> str:
    return name[-2:]


def solid_of(settings, e):
    g = ifcopenshell.geom.create_shape(settings, e).geometry
    return np.array(g.verts).reshape(-1, 3), np.array(g.faces).reshape(-1, 3)


def add_house(out: Out, src: str, plan_path: str) -> None:
    base = ifcopenshell.open(src)
    boxes = {e["name"]: e for e in read(src)["elements"] if "box" in e}
    with open(plan_path, encoding="utf-8") as fh:
        plan = Plan(json.load(fh))
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    for s in base.by_type("IfcBuildingStorey"):
        out.storeys[s.Name] = out.part("IfcBuildingStorey", STOREYS[s.Name], out.building)
        out.storeys[s.Name].Elevation = s.Elevation
    wall_of_footing = {}
    for e in base.by_type("IfcFooting"):
        b = boxes[e.Name]["box"]
        strip = box(b[0], b[1], b[3], b[4])
        wall_of_footing[e.Name] = max(
            plan.walls, key=lambda n: strip.intersection(box(*plan.walls[n]["rect"])).area
        )
    for e in sorted(base.by_type("IfcElement"), key=lambda e: e.Name):
        if e.is_a("IfcOpeningElement"):
            continue
        storey = el.get_container(e).Name
        r = boxes[e.Name]
        b, n = r["box"], number(e.Name)

        def add(name, item, colour, source=e, storey=storey):
            out.add(e.is_a(), name, storey, item, colour, source)  # noqa: B023 — called at once

        if e.is_a("IfcWall") and storey == "EH_E1":
            axis = plan.walls[e.Name]["axis"]
            thin = "_Partition_" in e.Name
            add(
                f"{'Перегородка' if thin else 'Стена'} {n} · {plan.wall(e.Name)}",
                out.standing(b, axis, r["holes"]),
                "Перегородка" if thin else "Стена несущая",
            )
        elif e.is_a("IfcFooting"):
            wall = wall_of_footing[e.Name]
            under = "перегородкой" if "_Partition_" in wall else "стеной"
            add(
                f"Фундамент {n} · под {under} {number(wall)}",
                out.standing(b, plan.walls[wall]["axis"], r["holes"]),
                "Фундамент",
            )
        elif e.is_a("IfcWindow") or e.is_a("IfcDoor"):
            kind = "Окно" if e.is_a("IfcWindow") else "Дверь"
            host = next(
                w for w in plan.walls.values() if any(o["name"] == e.Name for o in w["openings"])
            )
            glazed = kind == "Окно" or len(el.get_materials(e)) > 1
            add(
                f"{kind} {n} · {plan.opening(e.Name)}",
                out.standing(b, host["axis"]),
                "Окно" if glazed else "Дверь",
            )
        elif e.Name == "EH_E1_Slab_01":
            for i, p in enumerate(r["parts"], 1):
                where = ", ".join(plan.touching(p[0] + 31, p[1] + 31, p[3] - 31, p[4] - 31))
                item = out.lying(box(p[0], p[1], p[3], p[4]), p[2], p[5])
                add(f"Пол {i:02d} · {where}", item, "Пол", f"{e.Name}/{i:02d}")
        elif e.Name == "EH_E1_Ceiling_01":
            for room in plan.rooms:
                item = out.lying(Polygon(room["outline"]), b[2], b[5])
                name = f"Потолок {room['number']:02d} · {room['name']}"
                add(name, item, "Потолок", f"{e.Name}/{room['number']:02d}")
        elif e.is_a("IfcSlab"):
            add("Перекрытие", out.lying(box(b[0], b[1], b[3], b[4]), b[2], b[5]), "Перекрытие")
        else:  # the roof's shapes come from the owner's model as they are
            names = {"IfcRoof": "Кровля", "IfcCovering": "Подшивка карниза"}
            name = names.get(e.is_a()) or f"Стенка под кровлей {n} · {roof_side(b, plan.outline)}"
            add(name, out.mesh(*solid_of(settings, e)), "Кровля")


def roof_side(b, outline) -> str:
    x0, y0, x1, y1 = outline
    if b[3] - b[0] > b[4] - b[1]:
        return "юг" if b[1] - y0 < y1 - b[4] else "север"
    return "запад" if b[0] - x0 < x1 - b[3] else "восток"


def seal(f, target: str) -> None:
    """Constant ids and date, then write: an unchanged base gives an unchanged file."""
    for i, e in enumerate(f.by_type("IfcRoot")):
        if e.is_a("IfcElement") and "/" not in (e.Tag or "/"):
            continue  # the base's own id
        key = (getattr(e, "Tag", None) or e.Name) if e.is_a("IfcProduct") else f"{e.is_a()}{i}"
        if e.is_a("IfcBuildingStorey") and el.get_aggregate(e).Name != "Старый дом":
            key = f"{el.get_aggregate(e).Name}/{e.Name}"  # every building has a roof of its own
        e.GlobalId = ifcopenshell.guid.compress(
            uuid.uuid5(uuid.NAMESPACE_URL, f"karkas/base/{e.is_a()}/{key}").hex
        )
    header = f.header.file_name
    header.name, header.time_stamp = target.rsplit("/", 1)[-1], STAMP
    f.write(target)


if __name__ == "__main__":
    ifc, plan_json, house_ifc, *plot = sys.argv[1:]
    house = Out()
    add_house(house, ifc, plan_json)
    seal(house.f, house_ifc)
    if plot:
        from plot_export_worker import add_plot

        whole = Out()
        add_house(whole, ifc, plan_json)
        add_plot(whole, plot[0])
        seal(whole.f, plot[1])
