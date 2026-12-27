"""Everything on the plot but the old house, for a person's 3D editor.

Called by `base_export_worker.py` (CAD runtime Python). The site model keeps for every
element the name and the group it had in the owner's own model; here they come back as the
names and the groups of the file, in place of codes: building «Новый дом», group «Мебель
1 этажа», «Столовая: стул 03». An element keeps its GlobalId and carries the code in `Tag`.

The old house of the site model is left out, it stands in the file as measured: its shell,
its facade trim, and the furniture and the boiler room placed along the old walls. Its
veranda and its gutters stay.
"""

import collections
import re

import ifcopenshell
import ifcopenshell.api.style
import ifcopenshell.geom
import ifcopenshell.util.element as el
import numpy as np

BUILDINGS = {"NH": "Новый дом", "SB": "Сауна и хозблок", "ST": "Двор и ограда"}
#: Where an element of no group of its own goes.
LOOSE = {
    "NH_F0": "Фундамент", "NH_E1": "Плиты и лестница", "NH_E2": "Плиты и лестница",
    "NH_R": "Крыша", "SB_E1": "Плиты и лестница", "SB_R": "Крыша", "ST": "Основание участка",
    "EH_E1": "Веранда",
}  # fmt: skip
#: The owner's groups whose names are a description: how they start → a short name.
SHORT = {
    "Веранда 3,5 м: раздвижное": "Веранда: остекление",
    "Веранда 3,5 м: лёгкая": "Веранда: кровля",
    "Сауна 4,2": "Стены, окна и двери",
    "Новый дом: тепловой насос": "Тепловой насос и конвекторы",
    "Новый дом: терраса": "Терраса и крыльцо",
    "Новый дом: пергола": "Пергола террасы",
    "Новый дом: балкон": "Балкон",
    "Отмостка": "Отмостка",
    "Баскетбольное кольцо": "Баскетбольное кольцо",
    "Освещение": "Освещение",
    "Уличное ограждение": "Уличное ограждение и ворота",
    "Бассейн": "Бассейн и терраса",
    "Озеленение": "Озеленение",
    "Навес": "Навес над въездом",
    "Правый забор": "Правый забор",
    "Барбекю": "Барбекю-павильон",
    "Новое мощение": "Мощение",
}
#: Groups of the old house that are not the house itself.
AROUND_HOUSE = ("Веранда", "group_1", "Старый дом: желоба")
OF_BUILDING = re.compile(r"^(Новый дом|Старый дом|Сауна)(?=[ :])[ :]*")


def said(text: str) -> str:
    """A name without the building it already stands in and without the import's remarks."""
    text = re.sub(r"\s*\(опознано\)", "", text)
    text = re.sub(r", тег «\d+»", "", text)
    rest = OF_BUILDING.sub("", text)
    return rest[:1].upper() + rest[1:] if rest else text


def group_said(group: str) -> str:
    return next((short for start, short in SHORT.items() if group.startswith(start)), said(group))


ADDED = "Добавлено владельцем"  # the group of what came after the import, until it is named


def given(e, part: int = 1) -> tuple[str, str]:
    """Place and name the owner gave an element (its part) in their own editor, if any."""
    said_so = el.get_psets(e)["DH_Source"]
    n = f" {part}" if part > 1 else ""
    return said_so.get(f"OwnerPlace{n}") or "", said_so.get(f"OwnerName{n}") or ""


def place_of(e, part: int = 1) -> tuple[str, str, str]:
    """Building, group and name of an element, in the owner's own words."""
    building, group, name = imported_place(e)
    place, own = given(e, part)
    if part > 1 and not place and group == ADDED:
        # a thing that came by its author's file is of one group: its second material too
        place, own = given(e)[0], own or given(e)[1]
    if place:
        building, _, group = place.partition(" · ")
    return building, group, own or name


def imported_place(e) -> tuple[str, str, str]:
    storey = el.get_container(e).Name
    group, *rest = el.get_psets(e)["DH_Source"]["SketchUpPath"].split(" / ")
    code = storey.split("_")[0]
    name = said(e.Description or group)
    if group.startswith("Мебель: "):  # a heavy model replaced by its box: the group is its name
        return BUILDINGS[code], "Мебель 2 этажа", said(group.removeprefix("Мебель: "))
    if code == "EH":
        if group.startswith("Старый дом: мебель"):
            return "Старый дом", "Веранда: мебель", said(name.removeprefix("Веранда: "))
        return "Старый дом", group_said(group) if rest else LOOSE[storey], name
    if "кровля" in group:
        return BUILDINGS[code], "Крыша", name
    return BUILDINGS[code], group_said(group) if rest else LOOSE[storey], name


def on_plot(e) -> bool:
    if e.is_a("IfcVirtualElement") or not e.Representation:
        return False
    group = el.get_psets(e)["DH_Source"]["SketchUpPath"]
    if not e.Name.startswith("EH_") or group.startswith(AROUND_HOUSE):
        return True
    return group.startswith("Старый дом: мебель") and e.Description.startswith("Веранда")


def style_of(out, site, material, made: dict) -> str:
    """The material an element had in the owner's model, under its own name."""
    shading = site.by_id(int(material.name.rsplit("-", 1)[-1]))
    given = next(s for s in site.get_inverse(shading) if s.is_a("IfcSurfaceStyle"))
    if given.id() not in made:
        name = given.Name if given.Name not in out.styles else f"{given.Name} (участок)"
        c = shading.SurfaceColour
        style = ifcopenshell.api.style.add_style(out.f, name=name)
        ifcopenshell.api.style.add_surface_style(
            out.f,
            style=style,
            ifc_class="IfcSurfaceStyleShading",
            attributes={
                "SurfaceColour": {"Name": None, "Red": c.Red, "Green": c.Green, "Blue": c.Blue},
                "Transparency": shading.Transparency or 0.0,
            },
        )
        out.styles[name] = style
        made[given.id()] = name
    return made[given.id()]


def add_plot(out, site_path: str) -> None:
    site = ifcopenshell.open(site_path)
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    elements = sorted((e for e in site.by_type("IfcElement") if on_plot(e)), key=lambda e: e.Name)
    shapes = {}
    for e in elements:
        g = ifcopenshell.geom.create_shape(settings, e).geometry
        shapes[e.id()] = g, sorted(set(np.array(g.material_ids).tolist()))

    def places(e) -> list[tuple[str, str, str]]:
        """One place for an element, or one per part when the owner named the parts apart."""
        parts = range(1, len(shapes[e.id()][1]) + 1)
        return [place_of(e, n) for n in parts]

    # an element counts once under a name, its parts are told apart by «часть»
    of_name = collections.Counter(p for e in elements for p in dict.fromkeys(places(e)))
    taken: collections.Counter = collections.Counter()
    buildings = {"Старый дом": out.building}
    colours: dict = {}
    for e in elements:
        g, used = shapes[e.id()]
        verts, faces = np.array(g.verts).reshape(-1, 3), np.array(g.faces).reshape(-1, 3)
        of_face = np.array(g.material_ids)
        mine = places(e)
        numbered = {}
        for place in dict.fromkeys(mine):
            building, group, name = place
            if of_name[place] > 1:
                taken[place] += 1
                name = f"{name} {taken[place]:02d}"
            numbered[place] = name
        for i, m in enumerate(used):
            # an element of several materials comes as a body for each: in one element an
            # editor would show them as nameless components
            building, group, _ = mine[i]
            if building not in buildings:
                buildings[building] = out.part("IfcBuilding", building, out.site)
            # a group of the measured house is one with the owner's group of that name
            key = group if building == "Старый дом" and group in out.storeys else None
            key = key or f"{building}/{group}"
            if key not in out.storeys:
                out.storeys[key] = out.part("IfcBuildingStorey", group, buildings[building])
            f = faces[of_face == m]
            ids, index = np.unique(f, return_inverse=True)
            item = out.mesh(verts[ids], index.reshape(-1, 3))
            colour = style_of(out, site, g.materials[m], colours) if m >= 0 else "Стена несущая"
            name = numbered[mine[i]]
            if mine.count(mine[i]) > 1:
                name = f"{name}, часть {i + 1}"
            source = e if i == 0 else f"{e.Name}/{i + 1:02d}"
            out.add(e.is_a(), name, key, item, colour, source)
