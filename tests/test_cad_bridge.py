"""Integration tests for headless CAD import (FreeCAD + Blender) and Base Geometry Lock."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from scripts.import_base_geometry import BaseGeometryLockError, import_base_geometry

FREECAD_BIN = Path("/data/luna-cad/runtime/freecad/usr/bin/freecadcmd")
BLENDER_BIN = Path("/data/luna-cad/runtime/blender/blender")


@pytest.mark.slow
@pytest.mark.skipif(
    not (FREECAD_BIN.is_file() and BLENDER_BIN.is_file()),
    reason="Host FreeCAD/Blender runtimes not available",
)
def test_import_step_base_geometry_lock_and_views(tmp_path: Path) -> None:
    """Verify STEP import, millimeter Bounding Box, 4 PNG views, GLB preview, and lock."""
    step_in = tmp_path / "house_shell.step"
    gen_script = tmp_path / "make_house.py"
    gen_script.write_text(
        f"""import Part
wall_a = Part.makeBox(6000, 250, 2800)
wall_b = Part.makeBox(250, 5000, 2800)
Part.makeCompound([wall_a, wall_b]).exportStep({str(step_in)!r})
""",
        encoding="utf-8",
    )
    subprocess.run([str(FREECAD_BIN), str(gen_script)], check=True, capture_output=True)

    base_dir = tmp_path / "01_BASE_GEOMETRY"
    archive_root = tmp_path / "99_ARCHIVE"

    report = import_base_geometry(
        input_path=step_in,
        base_dir=base_dir,
        archive_root=archive_root,
        freecad_cmd=FREECAD_BIN,
        blender_cmd=BLENDER_BIN,
    )

    assert report["bbox_mm"]["x"] == 6000.0
    assert report["bbox_mm"]["y"] == 5000.0
    assert report["bbox_mm"]["z"] == 2800.0
    assert (base_dir / "base_shell.FCStd").is_file()
    assert (base_dir / "base_shell.step").is_file()
    assert (base_dir / "preview.glb").is_file()
    for view_name in ("front.png", "top.png", "side.png", "iso.png"):
        assert (base_dir / "views" / view_name).is_file()

    # Base Geometry Lock must prevent silent overwrite
    with pytest.raises(BaseGeometryLockError):
        import_base_geometry(
            input_path=step_in,
            base_dir=base_dir,
            archive_root=archive_root,
            freecad_cmd=FREECAD_BIN,
            blender_cmd=BLENDER_BIN,
            force=False,
        )

    # With force=True, previous files must be archived first
    report_v2 = import_base_geometry(
        input_path=step_in,
        base_dir=base_dir,
        archive_root=archive_root,
        freecad_cmd=FREECAD_BIN,
        blender_cmd=BLENDER_BIN,
        force=True,
    )
    assert report_v2["archived_previous_count"] > 0
    assert list((archive_root / "01_BASE_GEOMETRY").rglob("base_shell.FCStd"))
