"""One standard of materials and doors for every building of the plot (the owner's word, 27.12).

`material_standard.csv` beside this folder is the standard; the rules here say what of an
object's own file it takes the place of. Furniture, equipment, textile, plants and the like keep
their own. With `--doors` the doors of the new house are remade: a leaf of 900 × 2000 between
rooms and of 700 for wet rooms, stores and the dressing room (openings 1000 and 800 × 2100, frames of 50), the
entrance and the boiler room in glazed aluminium with a thermal break, as in the old house.
Run in the CAD runtime Python: unify.py <object.ifc> <out.ifc> [--doors | --yard]
"""

from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

import ifcopenshell
import ifcopenshell.api.material
import ifcopenshell.api.style
import ifcopenshell.geom
import ifcopenshell.util.element as el
import ifcopenshell.util.unit
import numpy as np

STANDARD = Path(__file__).resolve().parents[1] / "material_standard.csv"
#: (the material in the file, what the element is called) → key; the first that fits is taken
RULES: list[tuple[str, str, str]] = [
    (r"", r"^(Светильник|Низкая подсветка|Люверс|Газовый котёл|Бойлер|Телевизор)", "-"),
    (r"(бронзовое|Песчано|Стяжка|печной|Мозаика)", r"", "-"),
    (r"^(Железобетон|Бетон( \d)?)$", r"", "rc"),
    (r"^Кладка", r"", "brick"),
    (r"^Деревянный каркас с обшивкой", r"", "frame_light"),
    (r"^Каркасная панель", r"^(Стена|Простенок)", "frame"),
    (r"^(Каркасная панель|Гипсокартон)", r"", "gkl"),
    (r"^(Базальтовая|Проходной узел)", r"", "wool"),
    (r"^Фальцевая", r"", "roof"),
    (r"мембрана", r"", "flat"),
    (r"^Стекло закалённое матовое", r"", "frost"),
    (r"^(Стекло закалённое|Триплекс|Стекло$)", r"", "glass"),
    (r"^Поликарбонат", r"", "poly"),
    (r"^Дверное полотно", r"", "door"),
    (r"^Травертин", r"^Облицовка травертином", "facade"),
    (r"^Травертин", r"", "stone"),
    (r"^Штукатурка минеральная", r"графит за рейкой", "steel_paint"),
    (r"^(Штукатурка минеральная|Штукатурка под травертин)", r"(под травертин|Облицовка очага)", "facade"),
    (r"^Штукатурка минеральная", r"", "paint"),
    (r"^Керамогранит", r"^Столешница", "slab"),
    (r"^Керамогранит", r"(парной|хозблока)", "tech"),
    (r"^Керамогранит", r"", "tile"),
    (r"^Кварцевый", r"", "slab"),
    (r"^Термоясень|^Настил из термоясеня", r"^(Настил|Доска|Ступень)", "deck"),
    (r"^(Термоясень|Термососна)", r"", "slat"),
    (r"^(Дуб|Бук|Дерево светлое)", r"", "oak"),
    (r"^(Штукатурка белая|Белый$)", r"веранды", "facade"),
    (r"^Металл тёмный", r"", "steel"),
    (r"^МДФ", r"санузлов", "oak_mdf"),
    (r"^МДФ", r"", "mdf"),
    (r"^(Абаш|Липа)", r"", "steam"),
    (r"^Термоосина", r"", "steamwall"),
    (r"^Нержавеющая", r"(Излив|Мойка со|Планка|Полотенцесушитель|Уличный душ)", "steel"),
    (r"^Нержавеющая", r"", "inox"),
    (r"^Латунь", r"", "steel"),
    (r"^Сталь чёрная", r"", "hot"),
    (r"^Сталь", r"^Печь", "hot"),
    (r"^Сталь", r"(Стеллаж|Полки и панель|ступени)", "zinc"),
    (r"^Сталь", r"", "steel"),
    (r"^Алюминий", r"^Лаги", "zinc"),
    (r"^Алюминий", r"", "alu"),
    (r"^Фиброцементная", r"", "steel_paint"),
]  # fmt: skip
#: The shades of the standard on another base: the name of the one, the colour of the other.
SHADES = {
    "steel_paint": ("Штукатурка минеральная, графит RAL 7016", "steel"),
    "frame_light": ("Стальной каркас с утеплителем, светлый", "facade"),
    "oak_mdf": ("МДФ влагостойкий под дуб", "oak"),
}
#: of the file of the whole plot only what has no file of its own (`--yard`): the old house takes
#: its colours from the script that builds it, every object from its own file
YARD = ("Участок", "Веранда", "Двор и ограда")
FRAME, HEAD = 50.0, 2100.0
G, M = 500.0, 3700.0  # the floors of the ground floor and of the attic
#: name: axis along the wall, the opening as it is and as it will be, across the wall, floor, head
DOORS: dict[str, tuple[int, tuple[float, float], tuple[float, float], tuple[float, float], float, float]] = {
    "Дверь спальни №1": (0, (9600, 10400), (9560, 10560), (21400, 21600), G, 2100),
    "Дверь санузла №5": (0, (8690, 9390), (8590, 9390), (21400, 21600), G, 2100),
    "Дверь общего санузла": (1, (18800, 19500), (18800, 19600), (9350, 9550), G, 2100),
    "Дверь восточной спальни": (1, (18240, 19040), (18090, 19090), (10520, 10720), M, 2100),
    "Дверь западного блока": (0, (9740, 10540), (9560, 10560), (19100, 19300), M, 2100),
    "Дверь западной спальни": (0, (9740, 10540), (9560, 10560), (21330, 21510), M, 2100),
    "Дверь западного санузла": (1, (19800, 20500), (19750, 20550), (8900, 9100), M, 2050),
    "Дверь кладовой": (1, (18300, 19000), (18300, 19100), (8400, 8560), M, 2000),
    "Дверь гардеробной": (0, (10940, 11740), (10940, 11740), (21300, 21500), M, 2100),
    "Дверь восточного санузла": (1, (22600, 23300), (22600, 23400), (12040, 12240), M, 2100),
}  # fmt: skip
WALLS = ("Перегородки первого этажа", "Перегородки мансарды")
FRAMES = ("Рамы окон и дверей первого этажа", "Рамы окон и дверей мансарды")
f = ifcopenshell.open(sys.argv[1])
UNIT = ifcopenshell.util.unit.calculate_unit_scale(f) * 1000
settings = ifcopenshell.geom.settings()
settings.set("use-world-coords", True)
with STANDARD.open(encoding="utf-8") as fh:
    KIND = {r["ключ"]: r for r in csv.DictReader(fh, delimiter=";")}
styles: dict[str, object] = {}
materials: dict[str, object] = {}


def standard(key: str) -> tuple[str, str]:
    name, shade = SHADES.get(key, (KIND[key]["материал"] if key in KIND else "", key))
    return name, shade


def style(key: str) -> object:
    if key not in styles:
        name, shade = standard(key)
        r, g, b = (int(v) / 255 for v in KIND[shade]["цвет"].split(","))
        styles[key] = ifcopenshell.api.style.add_style(f, name=name)
        colour = {"Name": None, "Red": r, "Green": g, "Blue": b}
        ifcopenshell.api.style.add_surface_style(
            f, style=styles[key], ifc_class="IfcSurfaceStyleShading",
            attributes={"SurfaceColour": colour, "Transparency": float(KIND[shade]["прозрачность"])},
        )  # fmt: skip
    return styles[key]


def material(e, key: str) -> None:  # noqa: ANN001
    name = standard(key)[0]
    if name not in materials:
        materials[name] = ifcopenshell.api.material.add_material(f, name=name)
    ifcopenshell.api.material.assign_material(f, products=[e], material=materials[name])


def rule(was: str, name: str, colour: tuple[int, ...]) -> str | None:
    for key in (*KIND, *SHADES):  # done already: a second pass changes nothing
        called, shade = standard(key)
        if was == called and ",".join(map(str, colour)) == KIND[shade]["цвет"]:
            return key
    for of, called, key in RULES:
        if re.search(of, was) and re.search(called, name):
            return None if key == "-" else key
    return None


def mesh(e) -> tuple[np.ndarray, np.ndarray]:  # noqa: ANN001
    g = ifcopenshell.geom.create_shape(settings, e).geometry
    v, t = np.array(g.verts).reshape(-1, 3) * 1000, np.array(g.faces).reshape(-1, 3)
    v, index = np.unique(v.round(2), axis=0, return_inverse=True)
    return v, index.reshape(-1)[t]


def building(e) -> str:  # noqa: ANN001
    held = el.get_container(e)
    over = el.get_aggregate(held) if held is not None else None
    return (over.Name or "") if over is not None else ""


def solid(v: np.ndarray, t: np.ndarray) -> tuple[float, float]:
    """Volume in m³ and area in m² of a closed body."""
    a, b, c = v[t[:, 0]], v[t[:, 1]], v[t[:, 2]]
    n = np.cross(b - a, c - a)
    return float((a * n).sum() / 6e9), float(np.linalg.norm(n, axis=1).sum() / 2e6)


def write(e, bodies: list[tuple[np.ndarray, np.ndarray, object]]) -> None:  # noqa: ANN001
    context = e.Representation.Representations[0].ContextOfItems
    items = []
    for v, t, st in bodies:
        points = f.createIfcCartesianPointList3D([[float(c) / UNIT for c in p] for p in v])
        item = f.createIfcTriangulatedFaceSet(
            points, None, True, [[int(i) + 1 for i in x] for x in t], None
        )
        ifcopenshell.api.style.assign_item_style(f, item=item, style=st)
        items.append(item)
    body = f.createIfcShapeRepresentation(context, "Body", "Tessellation", items)
    e.Representation = f.createIfcProductDefinitionShape(None, None, [body])
    zero = f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, 0.0)))
    e.ObjectPlacement = f.createIfcLocalPlacement(None, zero)


def boxes(rows: list[tuple[float, float, float, float, float, float]]) -> tuple[np.ndarray, np.ndarray]:  # fmt: skip
    v: list[tuple[float, float, float]] = []
    t: list[list[int]] = []
    quads = ((0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7))  # fmt: skip
    for x0, y0, z0, x1, y1, z1 in rows:
        o = len(v)
        v += [(x, y, z) for z in (z0, z1) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
        t += [[o + i for i in q] for q in quads]
    return np.array(v, float), np.array(t)


def one(name: str):  # noqa: ANN201
    return next(e for e in f.by_type("IfcElement") if e.Name == name)


def styled(e) -> object:  # noqa: ANN001
    items = (i for r in e.Representation.Representations for i in r.Items)
    return next(st for i in items for s in i.StyledByItem for st in s.Styles)


def doors() -> None:
    """The jambs and the heads go to their new places: the walls stay whole, nothing is cut."""
    for names, is_frame in ((WALLS, False), (FRAMES, True)):
        for name in names:
            e = one(name)
            v, t = mesh(e)
            was, st = solid(v, t), styled(e)
            for ax, (a, b), (a1, b1), (c0, c1), floor, head in DOORS.values():
                across = v[:, 1 - ax]
                here = (across > c0) & (across < c1) & (v[:, 2] > floor - 5)
                here &= v[:, 2] < floor + head + 5
                moves = [(a, a1), (b, b1)]
                if is_frame:
                    moves += [(a + 60, a1 + FRAME), (b - 60, b1 - FRAME)]
                along, z = v[:, ax].copy(), v[:, 2].copy()
                for old, new in moves:
                    v[here & (abs(along - old) < 1), ax] = new
                heads = [(floor + head, floor + HEAD)]
                if is_frame:
                    heads += [(floor + head - 60, floor + HEAD - FRAME)]
                inside = here & (along > a - 1) & (along < b + 1)
                for old, new in heads:
                    v[inside & (abs(z - old) < 1), 2] = new
            now = solid(v, t)
            print(f"{name}: {was[0]:.3f} → {now[0]:.3f} m³, {was[1]:.2f} → {now[1]:.2f} m²")
            write(e, [(v, t, st)])
    for name, (ax, _, (a1, b1), _, floor, _) in DOORS.items():
        e = one(name)
        v, t = mesh(e)
        st = styled(e)
        for col, lo, hi in ((ax, a1 + FRAME + 3, b1 - FRAME - 3), (2, floor + 8, floor + HEAD - FRAME - 3)):  # fmt: skip
            x, y = v[:, col].min(), v[:, col].max()
            v[:, col] = lo + (v[:, col] - x) / (y - x) * (hi - lo)
        write(e, [(v, t, st)])
    # the two cupboards of the attic passage reach into the wider openings: 500 deep, not 600
    e = one("Шкафы и тумбы мансарды")
    v, t = mesh(e)
    reach = (v[:, 0] > 9560) & (v[:, 0] < 9720) & (v[:, 1] > 19200) & (v[:, 1] < 21400)
    v[reach, 0] -= 100.0
    write(e, [(v, t, styled(e))])
    # the two outer doors: a frame of aluminium round one pane, a blind panel below at the boiler
    for name, panel in (("Входная дверь", 0.0), ("Дверь котельной", 900.0)):
        e = one(name)
        v, _ = mesh(e)
        (x0, y0, z0), (x1, y1, z1) = v.min(0), v.max(0)
        rail, mid = 90.0, (x0 + x1) / 2
        low = z0 + max(panel, rail + 60)
        x0, x1 = mid - 35, mid + 35
        bars = [(x0, y0, z0, x1, y0 + rail, z1), (x0, y1 - rail, z0, x1, y1, z1)]
        bars += [(x0, y0 + rail, z0, x1, y1 - rail, low), (x0, y0 + rail, z1 - rail, x1, y1 - rail, z1)]  # fmt: skip
        pane = [(mid - 16, y0 + rail, low, mid + 16, y1 - rail, z1 - rail)]
        write(e, [(*boxes(bars), style("alu")), (*boxes(pane), style("glass"))])
        material(e, "alu")


def main() -> None:
    kinds: set[tuple[str, str]] = set()
    after: set[str] = set()
    for e in f.by_type("IfcElement"):
        if not e.Representation or ("--yard" in sys.argv and building(e) not in YARD):
            continue
        of = [m.Name for m in el.get_materials(e)]
        several = {
            s.Styles[0].Name
            for r in e.Representation.Representations
            for item in r.Items
            for s in item.StyledByItem or ()
        }
        for r in e.Representation.Representations:
            for item in r.Items:
                for s in list(getattr(item, "StyledByItem", ()) or ()):
                    said = re.sub(r" \d+$", "", s.Styles[0].Name or "")
                    was = of[0] if of and len(several) == 1 else said  # legs of steel under a table
                    c = s.Styles[0].Styles[0].SurfaceColour
                    rgb = tuple(round(v * 255) for v in (c.Red, c.Green, c.Blue))
                    key = rule(was, e.Name, rgb)
                    shade = f"{c.Red:.2f} {c.Green:.2f} {c.Blue:.2f}"
                    if key is None:
                        continue
                    kinds.add((was, shade))
                    after.add(standard(key)[0])
                    s.Styles = [style(key)]
                    if standard(key)[0].startswith("Штукатурка") and "травертином" in e.Name:
                        e.Name = "Штукатурка фасада под травертин"
                    if len(several) == 1 or was == of[0]:
                        material(e, key)
    if "--doors" in sys.argv:
        doors()
    f.write(sys.argv[2])
    print(f"building materials with their shades: {len(kinds)} → {len(after)}")


if __name__ == "__main__":
    main()
