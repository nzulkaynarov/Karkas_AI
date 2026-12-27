"""The yard made ready for the draft «Отвод воды и мощение», on a copy of the file of the plot.

The owner's word of 27.12: the south fence with its gate and wickets stands exactly 3 m from the
facade, the channel goes right after it. Everything that belongs to the street fence moves south
by one length; what ties it to the house (the beams of the two canopies, the fence along the
drive, the ground) grows by the same length; the canopies get more slats at their own pitch and
the right fence one more bay. The canopy before the new house (his next word: a car must stand under
it with ease) grows east to the old house: the bay beside the wall is 3.14 m wide and shut from
the south, the one added is 4.2 m wide and lies straight on the drive. It is for one car (his answer): its posts
stand by the walls and leave the way free. The lawns give way to the paving; the tiles take the old path's
place. Lengths in mm, z = 0 is the ground.
Run in the CAD runtime Python: fence_move.py <Весь_участок.ifc> <out.ifc>
"""

from __future__ import annotations

import re
import sys
from collections.abc import Callable

import ifcopenshell
import ifcopenshell.api.material
import ifcopenshell.api.root
import ifcopenshell.api.spatial
import ifcopenshell.api.style
import ifcopenshell.geom
import ifcopenshell.util.element as el
import ifcopenshell.util.unit
import numpy as np

INNER, WANTED = -1900.0, -3000.0  # the inner face of the fence posts: as it is and 3 m clear
SHIFT = WANTED - INNER
PITCH, MORE = 180.0, 6  # of the slats of the canopies
BY_HOUSE, FRONT_BEAM = 15030.0, 15070.0  # the posts and the beam by the wall of the new house
EAST_BEAM, TO = 9564.0, 13060.0  # the east beam of the canopy before the new house: from, to

f = ifcopenshell.open(sys.argv[1])
UNIT = ifcopenshell.util.unit.calculate_unit_scale(f) * 1000
settings = ifcopenshell.geom.settings()
settings.set("use-world-coords", True)
Change = Callable[[np.ndarray], np.ndarray]


def group(e) -> str:  # noqa: ANN001
    held = el.get_container(e)
    return (held.Name or "") if held is not None else ""


def bodies(e) -> list[tuple[np.ndarray, np.ndarray, object]]:  # noqa: ANN001
    """The body by colours: points in mm, faces, the style."""
    g = ifcopenshell.geom.create_shape(settings, e).geometry
    v = np.array(g.verts).reshape(-1, 3) * 1000
    t, ids = np.array(g.faces).reshape(-1, 3), np.array(g.material_ids)
    out = []
    for m in sorted(set(ids.tolist())):
        style = None
        if m >= 0:
            shading = f.by_id(int(g.materials[m].name.rsplit("-", 1)[-1]))
            style = next(h for h in f.get_inverse(shading) if h.is_a("IfcSurfaceStyle"))
        used, index = np.unique(t[ids == m], return_inverse=True)
        out.append((v[used], index.reshape(-1, 3), style))
    return out


def write(e, parts: list, context) -> None:  # noqa: ANN001
    items = []
    for v, t, style in parts:
        points = f.createIfcCartesianPointList3D(
            [[round(float(c) / UNIT, 6) for c in p] for p in v]
        )
        item = f.createIfcTriangulatedFaceSet(
            points, None, False, [[int(i) + 1 for i in face] for face in t], None
        )
        if style is not None:
            ifcopenshell.api.style.assign_item_style(f, item=item, style=style)
        items.append(item)
    body = f.createIfcShapeRepresentation(context, "Body", "Tessellation", items)
    e.Representation = f.createIfcProductDefinitionShape(None, None, [body])
    zero = f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, 0.0)))
    e.ObjectPlacement = f.createIfcLocalPlacement(None, zero)


def change(e, how: Change) -> None:  # noqa: ANN001
    context = e.Representation.Representations[0].ContextOfItems
    write(e, [(how(v.copy()), t, s) for v, t, s in bodies(e)], context)


def copy(e, name: str, how: Change) -> None:  # noqa: ANN001
    context = e.Representation.Representations[0].ContextOfItems
    new = ifcopenshell.api.root.create_entity(f, ifc_class=e.is_a(), name=name)
    write(new, [(how(v.copy()), t, s) for v, t, s in bodies(e)], context)
    held = el.get_container(e)
    ifcopenshell.api.spatial.assign_container(f, products=[new], relating_structure=held)
    if material := el.get_material(e):
        ifcopenshell.api.material.assign_material(f, products=[new], material=material)
    print("new:", name)


def by(dy: float) -> Change:
    def moved(v: np.ndarray) -> np.ndarray:
        v[:, 1] += dy
        return v

    return moved


def shifted(dx: float) -> Change:
    def moved(v: np.ndarray) -> np.ndarray:
        v[:, 0] += dx
        return v

    return moved


def wider(v: np.ndarray) -> np.ndarray:
    v[v[:, 0] > EAST_BEAM - 100, 0] += TO - EAST_BEAM
    return v


def longer(v: np.ndarray) -> np.ndarray:
    v[v[:, 1] < -1500, 1] += SHIFT
    return v


def sheet(name: str, polygon, high: float) -> None:  # noqa: ANN001
    """A lawn by its outline in plan, pushed up by its height."""
    from shapely import constrained_delaunay_triangles
    from shapely.geometry.polygon import orient

    (e,) = [x for x in f.by_type("IfcElement") if x.Name == name]
    style = bodies(e)[0][2]
    points: dict[tuple[float, float, float], int] = {}
    faces = []

    def p(x: float, y: float, z: float) -> int:
        return points.setdefault((x, y, z), len(points))

    for tri in constrained_delaunay_triangles(polygon).geoms:
        a, b, c = list(orient(tri).exterior.coords)[:3]
        faces.append([p(*a, high), p(*b, high), p(*c, high)])
        faces.append([p(*a, 0.0), p(*c, 0.0), p(*b, 0.0)])
    ring = list(orient(polygon).exterior.coords)
    for a, b in zip(ring, ring[1:], strict=False):
        faces.append([p(*a, 0.0), p(*b, 0.0), p(*b, high)])
        faces.append([p(*a, 0.0), p(*b, high), p(*a, high)])
    context = e.Representation.Representations[0].ContextOfItems
    write(e, [(np.array(list(points)), np.array(faces), style)], context)


def main() -> None:
    from shapely.geometry import Polygon, box

    fence, canopy, right = "Уличное ограждение и ворота", "Навес над въездом", "Правый забор"
    every = {(group(e), e.Name): e for e in f.by_type("IfcElement") if e.Representation}
    slats = [int(n.split()[1]) for g, n in every if g == canopy and re.fullmatch(r"Ламель \d+", n)]
    moved = grown = 0
    for (g, name), e in every.items():
        if g == fence and name == "Дорожка от калитки к дому":
            ifcopenshell.api.root.remove_product(f, product=e)
        elif (g == fence and "до пилона проезда" in name) or (
            g == canopy and name.startswith("Продольная балка")
        ):
            change(e, longer)
            grown += 1
        elif g == fence or (
            g == canopy
            and (
                re.fullmatch(r"Поперечная балка у ворот 0[12]", name)
                or re.fullmatch(r"Столб ворот и навеса 20 × 22 0[1256]", name)
            )
        ):
            change(e, by(SHIFT))
            moved += 1
    wide = "Поперечная балка у ворот 03", "Поперечная балка на обеих стенах проезда 03"
    for (g, name), e in every.items():
        slat = re.fullmatch(r"Ламель \d+", name) and bodies(e)[0][0][:, 1].min() > 7000
        if g == canopy and (name in wide or slat):
            change(e, wider)
    long = "Продольная балка: столб – пилон – поперечная балка "

    def to_house(v: np.ndarray) -> np.ndarray:  # the roof goes on up to the new house
        v[v[:, 1] > 14900, 1] += FRONT_BEAM - 14187.0 - 688.0
        return v

    change(every[canopy, wide[1]], by(FRONT_BEAM - 14187.0))
    for n in ("05", "06"):
        change(every[canopy, long + n], to_house)
    change(every[canopy, long + "06"], shifted(TO - EAST_BEAM))
    copy(every[canopy, long + "05"], long + "07", shifted(8654.0 - 5304.0))  # over the old posts
    # the posts stand by the walls (the owner's word: out of the way): two by the new house, west
    # of its step, two by the old one; nothing stands in the yard between the car and the porch
    post = "Столб ворот и навеса 20 × 22 "
    change(every[canopy, post + "12"], by(BY_HOUSE - 14148.0))
    copy(every[canopy, post + "12"], post + "13", shifted(10610.0 - 8624.0))

    # the corner by the porch rests before the house's own column, where nobody walks
    def by_porch(v: np.ndarray) -> np.ndarray:  # 10 clear of the railing of the balcony
        return v + np.array([14300.0 - 8624.0, -30.0, 0.0])

    copy(every[canopy, post + "12"], post + "14", by_porch)

    def corner(v: np.ndarray) -> np.ndarray:  # the front beam goes on to that post
        west = v[:, 0] < 9000
        v[west, 0], v[~west, 0] = 13200.0, 14480.0
        return v

    copy(every[canopy, wide[1]], "Поперечная балка у крыльца", corner)

    def flat(dy: float) -> Change:  # 100 wide, by the wall of the old house, not tied to it
        def moved(v: np.ndarray) -> np.ndarray:
            v[:, 0] = 13100.0 + (v[:, 0] - 8624.0) / 2
            v[:, 1] += dy
            return v

        return moved

    copy(every[canopy, post + "10"], "Столб навеса 10 × 22 у стены старого дома 01", flat(0.0))
    copy(every[canopy, post + "10"], "Столб навеса 10 × 22 у стены старого дома 02", flat(1780.0))
    change(every["Основание участка", "Газон участка, подложка"], longer)
    number = max(slats)
    for first in ("Ламель 11", "Ламель 42"):  # the most southern slat of either canopy
        for k in range(1, MORE + 1):
            number += 1
            copy(every[canopy, first], f"Ламель {number}", by(-PITCH * k))
    copy(every[right, "Столб 10 × 10 01"], "Столб 10 × 10 14", by(SHIFT))

    def bay(v: np.ndarray) -> np.ndarray:  # the 1000 between the new post and the first one
        lo, hi = v[:, 1].min(), v[:, 1].max()
        v[:, 1] = -2900.0 + (v[:, 1] - lo) / (hi - lo) * 1000.0
        return v

    copy(every[right, "Глухая панель 01"], "Глухая панель 13", bay)
    sheet("Газон перед домом", box(13314.0, WANTED, 27075.0, -1060.0), 70.0)
    garden = Polygon(
        [(6250, 15600), (4131, 15600), (297, 27850), (15275, 27850), (15274, 25900), (6250, 25900)]
    )
    for r in ((5740, 15000, 6300, 25950), (5440, 16015, 6300, 18135)):  # the channel and the slabs
        garden = garden.difference(box(*r))
    sheet("Газон: сад и лужайка", garden, 70.0)
    f.write(sys.argv[2])
    print(
        f"{moved} moved by {SHIFT:.0f}, {grown} made longer; the garden {garden.area / 1e6:.1f} m2"
    )


if __name__ == "__main__":
    main()
