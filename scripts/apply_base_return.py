"""Write a returned base file's changes into the table of sizes and rebuild the house.

    uv run python scripts/apply_base_return.py <number> [--windows] [--root <repo root>]

The base geometry is locked: run this only on the word of the one who leads the object.
`--windows` also adds the windows the comparison proposed for free holes. The file is first
compared anew, so what is written is what the portal shows. One transaction: a failed
rebuild leaves everything as it was.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO_ROOT / "src"), str(REPO_ROOT)]

from karkas_ai.config import get_settings  # noqa: E402
from karkas_ai.services import base_return  # noqa: E402
from scripts.run_dh_engine import resolve_freecad_python  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("number", type=int)
    parser.add_argument("--windows", action="store_true")
    parser.add_argument("--by", default="ГИП")
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    args = parser.parse_args()
    cfg = get_settings()
    try:
        record = base_return.compare_again(
            args.root, resolve_freecad_python(cfg.freecad_cmd), args.number
        )
        if record.get("applied"):
            print(f"Возврат {args.number} уже внесён: {record['applied']['at']}")
            return 1
        print(base_return.text(record), "\n")
        result = base_return.apply(
            args.root,
            cfg.freecad_cmd,
            cfg.blender_cmd,
            cfg.status_base_url,
            args.number,
            args.by,
            with_new_openings=args.windows,
            progress_cb=lambda pct, msg: print(f"{pct:3d}% {msg}", flush=True),
        )
    except base_return.BaseReturnError as exc:
        print(exc)
        return 1
    print("пакеты:", ", ".join(result["packages_rebuilt"]))
    for line in result.get("points_off", []):
        print("точка электрики:", line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
