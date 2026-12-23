"""Site-wide artifacts must be built from the current base models (no silent stale previews)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from karkas_ai.services.site_freshness import (
    BASE_PLAN,
    D05_MANIFEST,
    INVENTORY_NAME,
    current_sources,
    stale_packages,
    stale_site_artifacts,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
FC_PYTHON = Path("/data/luna-cad/runtime/freecad/usr/bin/python")


def _fake_repo(tmp_path: Path) -> Path:
    base = tmp_path / "01_BASE_GEOMETRY"
    base.mkdir()
    (base / "yangibazar.ifc").write_text("site v1", encoding="utf-8")
    (base / "dream_home.ifc").write_text("house v1", encoding="utf-8")
    sources = current_sources(base)
    (base / INVENTORY_NAME).write_text(json.dumps({"sources": sources}), encoding="utf-8")
    manifest = tmp_path / D05_MANIFEST
    manifest.parent.mkdir(parents=True)
    manifest.write_text(json.dumps([{"id": "a", "sources": sources}]), encoding="utf-8")
    return tmp_path


def test_fresh_when_sources_match(tmp_path: Path) -> None:
    assert stale_site_artifacts(_fake_repo(tmp_path)) == []


def test_house_model_change_marks_preview_and_renders_stale(tmp_path: Path) -> None:
    repo = _fake_repo(tmp_path)
    (repo / "01_BASE_GEOMETRY" / "dream_home.ifc").write_text(
        "house v2 after LiDAR", encoding="utf-8"
    )
    stale = stale_site_artifacts(repo)
    assert len(stale) == 2
    assert "модель участка и её виды" in stale
    assert "виды участка" in stale


def test_an_edit_of_the_yard_leaves_the_packages_and_the_plan_of_the_house(tmp_path: Path) -> None:
    repo = _fake_repo(tmp_path)
    base = repo / "01_BASE_GEOMETRY"
    record = json.dumps({"sources": current_sources(base)})
    meta = repo / "03_DELIVERABLES" / "PKG_01_Electrical" / "package_meta.json"
    for path in (meta, repo / BASE_PLAN):
        path.parent.mkdir(parents=True)
        path.write_text(record, encoding="utf-8")
    (base / "yangibazar.ifc").write_text("site v2, the bench moved", encoding="utf-8")
    assert stale_packages(repo) == []
    assert stale_site_artifacts(repo) == ["модель участка и её виды", "виды участка"]
    (base / "dream_home.ifc").write_text("house v2", encoding="utf-8")
    assert stale_packages(repo) == ["PKG_01_Electrical"]
    assert "план дома для разделов" in stale_site_artifacts(repo)
    meta.write_text("{}", encoding="utf-8")
    assert stale_packages(repo) == ["PKG_01_Electrical"]


def test_artifact_without_recorded_sources_is_stale(tmp_path: Path) -> None:
    repo = _fake_repo(tmp_path)
    (repo / D05_MANIFEST).write_text(json.dumps([{"id": "a"}]), encoding="utf-8")
    assert stale_site_artifacts(repo) == ["виды участка"]


def test_repository_site_artifacts_are_fresh() -> None:
    """The committed inventory and D05 manifest match the committed base models."""
    assert stale_site_artifacts(REPO_ROOT) == []
    inventory = json.loads((REPO_ROOT / "01_BASE_GEOMETRY" / INVENTORY_NAME).read_text("utf-8"))
    assert inventory["kind"] == "site_composite"
    # The old EH of the site model never shows next to the measured one.
    assert inventory["replaced_in_site_model"]["EH"]
    assert "EH" in inventory["from_house_model"]


@pytest.mark.slow
@pytest.mark.skipif(not FC_PYTHON.is_file(), reason="CAD runtime Python not on this host")
def test_composite_worker_swaps_the_house(tmp_path: Path) -> None:
    base = REPO_ROOT / "01_BASE_GEOMETRY"
    cfg = tmp_path / "cfg.json"
    cfg.write_text(
        json.dumps(
            {
                "site_ifc": str(base / "yangibazar.ifc"),
                "house_ifc": str(base / "dream_home.ifc"),
                "house_building": "EH",
                "out_glb": str(tmp_path / "c.glb"),
                "out_inventory": str(tmp_path / "inv.json"),
            }
        ),
        encoding="utf-8",
    )
    worker = REPO_ROOT / "scripts" / "site_composite_worker.py"
    proc = subprocess.run(
        [str(FC_PYTHON), str(worker), str(cfg)], capture_output=True, text=True, timeout=300
    )
    assert proc.returncode == 0, proc.stderr[-500:]
    assert (tmp_path / "c.glb").read_bytes()[:4] == b"glTF"
    inv = json.loads((tmp_path / "inv.json").read_text(encoding="utf-8"))
    kept_eh = inv["from_site_model"].get("EH", {})
    # Inside the measured footprint nothing of the old EH is kept: no second set of walls.
    assert "IfcWall" not in kept_eh
    # Nor its doors, which stood open beside the measured ones (the two are the veranda's); the
    # gutters and their pipes stay.
    assert kept_eh["IfcDoor"] == 2
    assert kept_eh["IfcPipeSegment"] == 8
    assert inv["from_house_model"]["EH"]["IfcWall"] >= 4
    assert "NH" in inv["from_site_model"]
