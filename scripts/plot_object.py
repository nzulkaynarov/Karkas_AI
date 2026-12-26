"""The objects of the plot by hand: list them, or name the file an object already stands by.

    uv run python scripts/plot_object.py list
    uv run python scripts/plot_object.py adopt "Сауна и хозблок" <file.ifc> --return 4 \
        [--left-out NAME]...

An object comes into the plot through the portal («Модель» → «Файлы для работы» → «Объекты
участка»). `adopt` is for one that was laid in by hand before that: it names the file the
object stands by (it must lie in the object's folder of `package_standard/`), the return of
the base it came with, and what of the file's setting was left out then; the quantities and
the plan are made from the file anew. Nothing of the plot changes.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "src"))

from karkas_ai.config import get_settings  # noqa: E402
from karkas_ai.services import base_return, object_takeoff, plot_objects  # noqa: E402
from scripts.run_dh_engine import resolve_freecad_python  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=REPO)
    sub = parser.add_subparsers(dest="do", required=True)
    sub.add_parser("list")
    adopt = sub.add_parser("adopt")
    adopt.add_argument("name")
    adopt.add_argument("file")
    adopt.add_argument("--return", dest="number", type=int, required=True)
    adopt.add_argument("--left-out", action="append", default=[], metavar="NAME")
    args = parser.parse_args()
    cad = resolve_freecad_python(get_settings().freecad_cmd)
    try:
        if args.do == "adopt":
            home = plot_objects.folder(args.root, args.name)
            ifc = home / Path(args.file).name
            applied = base_return.load(args.root, args.number).get("applied")
            if not applied:
                raise plot_objects.PlotObjectError(f"Возврат {args.number} не внесён.")
            data = object_takeoff.measure(args.root, ifc, cad)
            made = object_takeoff.write(data, home, plot_objects.slug(args.name), args.root)
            plot_objects.remember(
                args.root, args.name, ifc.name, made, by=applied["by"], at=applied["at"],
                number=args.number, since=applied["at"], left_out=sorted(args.left_out),
            )  # fmt: skip
        for o in plot_objects.listing(args.root, cad):
            waits = f" · ждёт решения: возврат {o['waiting']['number']}" if o["waiting"] else ""
            print(
                f"{'объект' if o['kind'] == 'object' else 'зона  '} {o['name']}: {o['note']}{waits}"
            )
    except (
        plot_objects.PlotObjectError,
        object_takeoff.TakeoffError,
        base_return.BaseReturnError,
    ) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
