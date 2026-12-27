"""Cut the sheet of the ground out from under a thing sunk into it, and redraw the plot.

    uv run python scripts/plot_sheet_cut.py <sheet> <place> <name> [--root <repo root>]

    uv run python scripts/plot_sheet_cut.py ST_GR_Lawn_01 \\
        "Бассейный комплекс · Фундамент" "Чаша: стены"

The base geometry is locked: run this only on the word of the one who leads the object. The
site model as it was goes to `99_ARCHIVE`; the plot's model, its views and the files given
out are made anew in one transaction (a failed step leaves everything as it was). The old
house and the packages are not touched.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO_ROOT / "src"), str(REPO_ROOT)]

from karkas_ai.config import get_settings  # noqa: E402
from karkas_ai.services import base_export  # noqa: E402
from karkas_ai.services.eh_table_service import refresh_plot_artifacts  # noqa: E402
from scripts.run_dh_engine import resolve_freecad_python  # noqa: E402

WORKER = Path(__file__).resolve().with_name("plot_sheet_cut_worker.py")


def cut(root: Path, cad_python: Path, sheet: str, place: str, name: str) -> str:
    """The cut into the site model; the model as it was goes to the archive."""
    site = root / base_export.SITE
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "site.ifc"
        done = subprocess.run(  # noqa: S603 — our own worker, fixed arguments
            [str(cad_python), str(WORKER), str(site), str(out), sheet, place, name],
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
        )
        if done.returncode != 0 or not out.is_file():
            raise RuntimeError((done.stdout or done.stderr).strip()[-300:])
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        kept = root / "99_ARCHIVE/01_BASE_GEOMETRY" / f"{stamp}_plot_edit"
        kept.mkdir(parents=True)
        shutil.copy2(site, kept / site.name)
        shutil.copyfile(out, site)
    return done.stdout.strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("sheet")
    parser.add_argument("place")
    parser.add_argument("name")
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    args = parser.parse_args()
    cfg = get_settings()
    cad_python = resolve_freecad_python(cfg.freecad_cmd)
    try:
        refresh_plot_artifacts(
            args.root,
            cfg.freecad_cmd,
            cfg.blender_cmd,
            before_rebuild=lambda: print(
                cut(args.root, cad_python, args.sheet, args.place, args.name), flush=True
            ),
            progress_cb=lambda pct, msg: print(f"{pct:3d}% {msg}", flush=True),
        )
    except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
        print(exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
