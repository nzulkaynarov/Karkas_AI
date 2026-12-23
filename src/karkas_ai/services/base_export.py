"""The house as a file for a person's 3D editor: plain names, one solid body per element.

The house alone and the whole plot with it. Derived from the base model, the site model and
the plan of the house by `scripts/base_export_worker.py`
(CAD runtime Python), the last step of the full rebuild. The author of the base opens it in
their own program, edits and returns it (`services/base_return.py`).
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from karkas_ai.services import base_plan

EXPORT = Path("02_WORK_IN_PROGRESS/package_standard/Старый_дом.ifc")
#: The same house with everything around it: the other buildings, the yard, the fences.
PLOT = Path("02_WORK_IN_PROGRESS/package_standard/Весь_участок.ifc")
SITE = Path("01_BASE_GEOMETRY/yangibazar.ifc")
BASE = Path("01_BASE_GEOMETRY/dream_home.ifc")
WORKER = Path(__file__).resolve().parents[3] / "scripts" / "base_export_worker.py"


class BaseExportError(RuntimeError):
    """The file was not made; the text is for the person at the screen."""


def build(repo_root: Path, cad_python: Path, timeout_s: int = 120) -> Path:
    out = repo_root / EXPORT
    out.parent.mkdir(parents=True, exist_ok=True)
    plot = [str(repo_root / SITE), str(repo_root / PLOT)] if (repo_root / SITE).is_file() else []
    try:
        subprocess.run(  # noqa: S603 — our own worker, fixed arguments
            [
                str(cad_python),
                str(WORKER),
                str(repo_root / BASE),
                str(repo_root / base_plan.PLAN),
                str(out),
                *plot,
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        detail = getattr(exc, "stderr", "") or str(exc)
        raise BaseExportError(f"Файл дома не собрался: {detail.strip()[-300:]}") from exc
    return out
