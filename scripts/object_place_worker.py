"""An object's file moved from its own frame to its place on the plot.

Runs in the CAD runtime Python:
    /data/luna-cad/runtime/freecad/usr/bin/python object_place_worker.py \\
        <in.ifc> <out.ifc> <x mm> <y mm> [<turn, degrees counter-clockwise>]

An author's program may keep the object around its own zero. Every element keeps its id, its
name and its body: only the placements that hang on nothing are turned about the file's zero
and then shifted, so the whole file moves as one piece. The shift is given in millimetres and
written in the file's own units.
"""

import math
import sys

import ifcopenshell
import ifcopenshell.util.unit


def main() -> None:
    source, out, x, y = sys.argv[1], sys.argv[2], float(sys.argv[3]), float(sys.argv[4])
    turn = math.radians(float(sys.argv[5])) if len(sys.argv) > 5 else 0.0
    f = ifcopenshell.open(source)
    per_mm = 0.001 / ifcopenshell.util.unit.calculate_unit_scale(f)
    dx, dy, c, s = x * per_mm, y * per_mm, math.cos(turn), math.sin(turn)

    def turned(v: tuple[float, ...]) -> tuple[float, float, float]:
        v = (*v, 0.0, 0.0, 0.0)[:3]
        return (c * v[0] - s * v[1], s * v[0] + c * v[1], v[2])

    def placed(was: object | None) -> object:
        if was is not None and not was.is_a("IfcAxis2Placement3D"):
            raise SystemExit("Файл ставит предметы плоской привязкой: такой файл не передвинуть.")
        at = turned(was.Location.Coordinates if was else (0.0, 0.0, 0.0))
        up = turned(was.Axis.DirectionRatios if was and was.Axis else (0.0, 0.0, 1.0))
        along = turned(
            was.RefDirection.DirectionRatios if was and was.RefDirection else (1.0, 0.0, 0.0)
        )
        return f.createIfcAxis2Placement3D(
            f.createIfcCartesianPoint((at[0] + dx, at[1] + dy, at[2])),
            f.createIfcDirection(up),
            f.createIfcDirection(along),
        )

    roots = [p for p in f.by_type("IfcLocalPlacement") if p.PlacementRelTo is None]
    for placement in roots:
        placement.RelativePlacement = placed(placement.RelativePlacement)
    bare = [p for p in f.by_type("IfcProduct") if p.Representation and not p.ObjectPlacement]
    if bare:  # bodies drawn straight in the file's frame move by one placement of their own
        shared = f.createIfcLocalPlacement(None, placed(None))
        for product in bare:
            product.ObjectPlacement = shared
    f.write(out)
    print(f"{len(roots)} placements moved, {len(bare)} products placed")


if __name__ == "__main__":
    main()
