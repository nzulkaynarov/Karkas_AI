"""Releases by hand: make one, list them, check one, compare two.

uv run python scripts/release.py make --note "Перед электромонтажом"
uv run python scripts/release.py list
uv run python scripts/release.py verify 3
uv run python scripts/release.py compare 2 3
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
for folder in (REPO_ROOT, REPO_ROOT / "src"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

from karkas_ai.services import release  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("make")
    make.add_argument("--by", default="ГИП")
    make.add_argument("--note", default="")
    commands.add_parser("list")
    commands.add_parser("verify").add_argument("number", type=int)
    two = commands.add_parser("compare")
    two.add_argument("a", type=int)
    two.add_argument("b", type=int)
    args = parser.parse_args()
    try:
        if args.command == "make":
            record = release.make(args.root, args.by, args.note)
            print(f"Выпуск {record['number']}: файлов {len(record['files'])}, {record['packages']}")
            for line in record["clashes"]:
                print(f"  Пересечение: {line}")
        elif args.command == "list":
            for r in release.listing(args.root):
                print(f"{r['number']:>3}  {r['at'][:16]}  {r['by']}  {r['note']}  {r['packages']}")
        elif args.command == "verify":
            broken = release.verify(args.root, args.number)
            print("\n".join(broken) or "Все файлы на месте и совпадают с отпечатками.")
            return 1 if broken else 0
        else:
            says = release.compare(args.root, args.a, args.b)
            for f in says["files"]:
                print(f"{f['change']:>8}  {f['path']}")
            for line in says["lines"]:
                print(
                    f"{line['package']}: {line['name']}: {line['was']:g} → {line['now']:g}, "
                    f"{line['money']:+.2f} USD"
                )
            print(f"Разница сметы по строкам: {says['money']:+.2f} USD")
    except release.ReleaseError as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
