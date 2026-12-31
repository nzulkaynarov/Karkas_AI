"""A section back from its specialist: compare, then write it in.

    uv run python scripts/section_return.py receive <points.xlsx|csv> [<plan.dxf>]
        [--section electrics|water|ceilings|electrics@<object>] [--by NAME]
    uv run python scripts/section_return.py apply <number> [--remove] [--by NAME]
    uv run python scripts/section_return.py issue --section <key>

`receive` keeps the files with their difference and changes nothing. `apply` writes the table
and rebuilds the sheets and the section's package in one transaction, on the word of the one
who leads the object; `--remove` also takes away the points the drawing does not have.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO_ROOT / "src"), str(REPO_ROOT)]

from karkas_ai.config import get_settings  # noqa: E402
from karkas_ai.services import package_bom, section_return, sections  # noqa: E402
from karkas_ai.services.eh_table_service import own_programs, refresh_eh_derived_artifacts  # noqa: E402
from karkas_ai.services.rebuild_tx import run_rebuild_transaction  # noqa: E402
from karkas_ai.services.section_files import SectionFileError  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    commands = parser.add_subparsers(dest="command", required=True)
    receive = commands.add_parser("receive")
    receive.add_argument("files", nargs="+", type=Path)
    receive.add_argument("--by", default="ГИП")
    receive.add_argument(
        "--section", default="electrics", help="electrics, water, ceilings; electrics@<объект>"
    )
    given = commands.add_parser("issue", help="make a section's files anew from its table")
    given.add_argument("--section", required=True)
    write = commands.add_parser("apply")
    write.add_argument("number", type=int)
    write.add_argument("--remove", action="store_true")
    write.add_argument("--by", default="ГИП")
    args = parser.parse_args()
    try:
        if args.command == "receive":
            record = section_return.receive(
                args.root, args.files, args.by, sections.by_key(args.section, args.root)
            )
            print(f"Возврат {record['number']}")
            print(section_return.text(record["difference"]))
            return 0
        if args.command == "issue":
            section = sections.by_key(args.section, args.root)
            if not isinstance(section, sections.Section):
                raise SectionFileError("Файлы этой части делает её собственная выдача.")
            rows = section_return.issue(args.root, section)
            out = section_return.out_of(args.root, section)
            print(f"{section.name}: {len(rows)} строк, файлы в {out}")
            return 0
        cfg = get_settings()
        section = sections.by_key(section_return.load(args.root, args.number)["section"], args.root)

        def alone(before: Callable[[], object]) -> dict[str, Any]:
            """No programs of the object's own: the table, the files and, where the part
            goes into a package, that package made anew from the tables."""
            pkg = package_bom.from_tables(args.root, section)

            def work() -> list[str]:
                before()
                if not pkg:
                    return []
                return package_bom.rebuild(args.root, cfg.status_base_url, only=pkg)

            return {"packages_rebuilt": run_rebuild_transaction(args.root, work)}

        result = section_return.apply(
            args.root,
            args.number,
            args.by,
            alone
            if not section.package or not own_programs(args.root, section.package)
            else lambda before: refresh_eh_derived_artifacts(
                repo_root=args.root,
                freecad_cmd=cfg.freecad_cmd,
                blender_cmd=cfg.blender_cmd,
                status_base_url=cfg.status_base_url,
                only_package=section.package,
                before_rebuild=before,
                bump_versions=True,
            ),
            remove=args.remove,
        )
    except SectionFileError as exc:
        print(exc)
        return 1
    print(section_return.text(result["record"]["difference"]))
    print("пакеты:", ", ".join(result["packages_rebuilt"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
