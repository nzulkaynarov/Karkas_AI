"""The plan of the house the sections, the views and the finishes read."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from karkas_ai.services import base_plan, site_freshness

REPO = Path(__file__).resolve().parents[1]
CAD_PYTHON = Path("/data/luna-cad/runtime/freecad/usr/bin/python")


def test_a_missing_or_broken_plan_says_what_to_do(tmp_path: Path) -> None:
    with pytest.raises(base_plan.BasePlanError, match="нужна пересборка"):
        base_plan.load(tmp_path)
    path = tmp_path / base_plan.PLAN
    path.parent.mkdir(parents=True)
    path.write_text("{not json", "utf-8")
    with pytest.raises(base_plan.BasePlanError, match="не читается"):
        base_plan.load(tmp_path)
    path.write_text(json.dumps({"rooms": []}), "utf-8")
    with pytest.raises(base_plan.BasePlanError, match="нет помещений"):
        base_plan.load(tmp_path)


def test_openings_count_for_the_room_they_open_into() -> None:
    room = {"rect": [420, 420, 4420, 3420]}
    wall = {
        "axis": "x",
        "rect": [0, 0, 9000, 420],
        "openings": [
            {"rect": [1000, 0, 2200, 420], "width": 1200, "height": 1500},  # this room's
            {"rect": [6000, 0, 7000, 420], "width": 1000, "height": 2100},  # the next room's
        ],
    }
    assert base_plan.room_openings_m2({"walls": [wall]}, room) == pytest.approx(1.8)


@pytest.mark.skipif(not CAD_PYTHON.is_file(), reason="needs the CAD runtime Python")
def test_the_plan_is_built_from_the_table_of_sizes_and_records_its_sources(tmp_path: Path) -> None:
    shutil.copytree(REPO / base_plan.ENGINE, tmp_path / base_plan.ENGINE)
    base = tmp_path / "01_BASE_GEOMETRY"
    base.mkdir()
    (base / "dream_home.ifc").write_text("ISO-10303-21;", "utf-8")
    plan = base_plan.build(tmp_path, CAD_PYTHON)
    assert base_plan.load(tmp_path) == plan
    assert [r["number"] for r in base_plan.rooms(plan)] == list(range(1, len(plan["rooms"]) + 1))
    assert all(r["name"] and r["area_m2"] > 0 for r in plan["rooms"])
    assert any(w["openings"] for w in plan["walls"]) and plan["wall_section"]
    # fresh while the base model is the one it was built with, stale after it changes
    assert "план дома для разделов" not in site_freshness.stale_site_artifacts(tmp_path)
    (base / "dream_home.ifc").write_text("ISO-10303-21; changed", "utf-8")
    assert "план дома для разделов" in site_freshness.stale_site_artifacts(tmp_path)
