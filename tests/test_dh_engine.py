"""Integration tests for isolated Python 3.13 dh_engine via FreeCAD Python."""

from __future__ import annotations

import pytest

from scripts.run_dh_engine import REPO_ROOT, resolve_freecad_python, run_dh_pipeline

FREECAD_PY = resolve_freecad_python()


@pytest.mark.slow
@pytest.mark.skipif(not FREECAD_PY.is_file(), reason="FreeCAD embedded Python not installed")
def test_dh_engine_check_and_sheets() -> None:
    """Verify dh_engine parameter/module checks and 1:50 plan/survey sheet generation."""
    check_res = run_dh_pipeline(mode="check", repo_root=REPO_ROOT, freecad_python=FREECAD_PY)
    assert check_res["scripts/freecad/check_params.py"] > 0
    assert check_res["scripts/freecad/check_modules.py"] > 0

    sheets_res = run_dh_pipeline(mode="sheets", repo_root=REPO_ROOT, freecad_python=FREECAD_PY)
    assert sheets_res["scripts/freecad/sheet_plan.py"] > 0
    assert sheets_res["scripts/freecad/survey_sheet.py"] > 0

    engine_dir = REPO_ROOT / "02_WORK_IN_PROGRESS" / "D01_Architecture_Layout" / "dh_engine"
    assert (engine_dir / "out" / "sheets" / "plan_e1.pdf").is_file()
    assert (engine_dir / "out" / "survey" / "survey_eh.pdf").is_file()
    assert (engine_dir / "out" / "survey" / "survey_eh.csv").is_file()
