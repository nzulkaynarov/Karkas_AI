"""Compare a base file returned from an editor with the base as it stands; store nothing.

uv run python scripts/check_base_return.py <returned.ifc> [--json]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from karkas_ai.services import base_return  # noqa: E402

CAD_PYTHON = Path("/data/luna-cad/runtime/freecad/usr/bin/python")


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    try:
        difference = base_return.check(REPO_ROOT, CAD_PYTHON, Path(argv[0]))
    except base_return.BaseReturnError as exc:
        print(exc)
        return 1
    if "--json" in argv:
        print(json.dumps(difference, ensure_ascii=False, indent=1))
    else:
        print(base_return.text(difference))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
