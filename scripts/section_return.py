"""A section back from its specialist: compare, then write it in.

    uv run python scripts/section_return.py receive <points.xlsx|csv> [<plan.dxf>]
        [--section electrics|water] [--by NAME]
    uv run python scripts/section_return.py apply <number> [--remove] [--by NAME]

`receive` keeps the files with their difference and changes nothing. `apply` writes the table
and rebuilds the sheets and the section's package in one transaction, on the word of the one
who leads the object; `--remove` also takes away the points the drawing does not have.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO_ROOT / "src"), str(REPO_ROOT)]

from karkas_ai.config import get_settings  # noqa: E402
from karkas_ai.services import section_return, sections  # noqa: E402
from karkas_ai.services.eh_table_service import refresh_eh_derived_artifacts  # noqa: E402
from karkas_ai.services.section_files import SectionFileError  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    commands = parser.add_subparsers(dest="command", required=True)
    receive = commands.add_parser("receive")
    receive.add_argument("files", nargs="+", type=Path)
    receive.add_argument("--by", default="ГИП")
    receive.add_argument("--section", default="electrics", choices=[s.key for s in sections.PARTS])
    write = commands.add_parser("apply")
    write.add_argument("number", type=int)
    write.add_argument("--remove", action="store_true")
    write.add_argument("--by", default="ГИП")
    args = parser.parse_args()
    try:
        if args.command == "receive":
            record = section_return.receive(
                args.root, args.files, args.by, sections.by_key(args.section)
            )
            print(f"Возврат {record['number']}")
            print(section_return.text(record["difference"]))
            return 0
        cfg = get_settings()
        section = sections.by_key(section_return.load(args.root, args.number)["section"])
        result = section_return.apply(
            args.root,
            args.number,
            args.by,
            lambda before: refresh_eh_derived_artifacts(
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
