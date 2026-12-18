"""Import SketchUp Pro exports (IFC, DXF, DAE, OBJ, GLB, STEP, STL) into 01_BASE_GEOMETRY/.

Enforces Base Geometry Lock (archives prior files to 99_ARCHIVE/01_BASE_GEOMETRY/
only when --force is passed), computes Bounding Box in millimeters via FreeCAD
26.3.0, and generates 4 Closed-Loop PNG views + preview.glb via Blender 5.3.0.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from scripts.render_views import render_model_views

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_FREECAD_CMD = Path("/data/luna-cad/runtime/freecad/usr/bin/freecadcmd")
SUPPORTED_EXTENSIONS = {
    ".ifc",
    ".dxf",
    ".step",
    ".stp",
    ".obj",
    ".dae",
    ".stl",
    ".glb",
    ".gltf",
    ".fbx",
}

FREECAD_WORKER_TEMPLATE = """import json
import os
import sys
from pathlib import Path

import FreeCAD as App
import Mesh
import MeshPart
import Part

cfg = json.loads(Path({cfg_path!r}).read_text(encoding="utf-8"))
input_path = Path(cfg["input_path"])
fcstd_path = Path(cfg["fcstd_path"])
step_path = Path(cfg["step_path"])
render_stl_path = Path(cfg["render_stl_path"])
report_path = Path(cfg["report_path"])

doc = App.newDocument("BaseShell")
ext = input_path.suffix.lower()

if ext == ".ifc":
    import importers.importIFC as importIFC
    importIFC.insert(str(input_path), doc.Name)
elif ext == ".dxf":
    import importDXF
    importDXF.insert(str(input_path), doc.Name)
elif ext in {{".step", ".stp"}}:
    Part.insert(str(input_path), doc.Name)
elif ext in {{".obj", ".dae", ".stl"}}:
    Mesh.insert(str(input_path), doc.Name)
else:
    raise ValueError(f"Unsupported format in FreeCAD worker: {{ext}}")

doc.recompute()

xmin = ymin = zmin = float("inf")
xmax = ymax = zmax = float("-inf")
shapes = []
meshes = []
solids_count = 0
total_volume_mm3 = 0.0
total_area_mm2 = 0.0

for obj in doc.Objects:
    shape = getattr(obj, "Shape", None)
    if shape is not None and not shape.isNull():
        box = shape.BoundBox
        if box.isValid():
            xmin = min(xmin, box.XMin)
            ymin = min(ymin, box.YMin)
            zmin = min(zmin, box.ZMin)
            xmax = max(xmax, box.XMax)
            ymax = max(ymax, box.YMax)
            zmax = max(zmax, box.ZMax)
            shapes.append(shape)
            solids_count += len(getattr(shape, "Solids", []))
            try:
                total_volume_mm3 += float(shape.Volume)
                total_area_mm2 += float(shape.Area)
            except Exception:
                pass
            continue

    mesh = getattr(obj, "Mesh", None)
    if mesh is not None and getattr(mesh, "CountFacets", 0) > 0:
        box = mesh.BoundBox
        if box.isValid():
            xmin = min(xmin, box.XMin)
            ymin = min(ymin, box.YMin)
            zmin = min(zmin, box.ZMin)
            xmax = max(xmax, box.XMax)
            ymax = max(ymax, box.YMax)
            zmax = max(zmax, box.ZMax)
            meshes.append(mesh)
            try:
                total_area_mm2 += float(mesh.Area)
                if mesh.isSolid():
                    total_volume_mm3 += abs(float(mesh.Volume))
            except Exception:
                pass

if xmin == float("inf"):
    raise RuntimeError(f"No valid 3D geometry or 2D CAD shapes extracted from {{input_path.name}}")

fcstd_path.parent.mkdir(parents=True, exist_ok=True)
doc.saveAs(str(fcstd_path))

step_exported = False
if shapes:
    try:
        compound = Part.makeCompound(shapes)
        compound.exportStep(str(step_path))
        step_exported = True
    except Exception:
        step_exported = False

# Build unified renderable STL in mm for Blender 4-view verification
combined_mesh = Mesh.Mesh()
for shape in shapes:
    try:
        if len(shape.Faces) > 0:
            tess = MeshPart.meshFromShape(Shape=shape, LinearDeflection=5.0, AngularDeflection=0.35)
            combined_mesh.addMesh(tess)
    except Exception:
        pass
for m in meshes:
    combined_mesh.addMesh(m)

if combined_mesh.CountFacets > 0:
    combined_mesh.write(str(render_stl_path))
elif ext in {{".obj", ".dae", ".stl"}}:
    Mesh.export([o for o in doc.Objects if hasattr(o, "Mesh")], str(render_stl_path))

report = {{
    "objects_count": len(doc.Objects),
    "shapes_count": len(shapes),
    "meshes_count": len(meshes),
    "solids_count": solids_count,
    "step_exported": step_exported,
    "render_mesh_facets": int(combined_mesh.CountFacets),
    "bbox_mm": {{
        "x": round(xmax - xmin, 1),
        "y": round(ymax - ymin, 1),
        "z": round(zmax - zmin, 1),
        "min": [round(xmin, 1), round(ymin, 1), round(zmin, 1)],
        "max": [round(xmax, 1), round(ymax, 1), round(zmax, 1)],
    }},
    "volume_m3": round(total_volume_mm3 / 1e9, 3),
    "area_m2": round(total_area_mm2 / 1e6, 2),
}}
report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
print("FREECAD_IMPORT_OK")
"""


class BaseGeometryLockError(RuntimeError):
    """Raised when 01_BASE_GEOMETRY already exists and --force was not passed."""


def archive_base_geometry(base_dir: Path, archive_root: Path) -> list[Path]:
    """Archive existing base geometry artifacts into 99_ARCHIVE/01_BASE_GEOMETRY/."""
    if not base_dir.exists():
        return []

    items = [p for p in sorted(base_dir.iterdir()) if p.name != ".gitkeep"]
    if not items:
        return []

    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    dest_dir = archive_root / "01_BASE_GEOMETRY" / timestamp
    suffix = 1
    while dest_dir.exists():
        dest_dir = archive_root / "01_BASE_GEOMETRY" / f"{timestamp}_{suffix}"
        suffix += 1
    dest_dir.mkdir(parents=True, exist_ok=True)

    archived: list[Path] = []
    for item in items:
        target = dest_dir / item.name
        shutil.move(str(item), str(target))
        archived.append(target)
    return archived


def import_base_geometry(
    input_path: Path,
    base_dir: Path | None = None,
    archive_root: Path | None = None,
    freecad_cmd: Path | None = None,
    blender_cmd: Path | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Import an architectural/CAD export into 01_BASE_GEOMETRY/ with Closed-Loop views."""
    target_base_dir = base_dir or (REPO_ROOT / "01_BASE_GEOMETRY")
    target_archive_root = archive_root or (REPO_ROOT / "99_ARCHIVE")
    fc_bin = freecad_cmd or Path(os.environ.get("KARKAS_FREECAD_CMD", str(DEFAULT_FREECAD_CMD)))

    if not input_path.is_file():
        raise FileNotFoundError(f"Input file not found: {input_path}")

    ext = input_path.suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Unsupported extension '{ext}'. "
            "Export from SketchUp Pro as IFC, DXF, DAE, OBJ, or GLB."
        )
    if not fc_bin.is_file():
        raise FileNotFoundError(f"FreeCAD binary not found: {fc_bin}")

    fcstd_path = target_base_dir / "base_shell.FCStd"
    if fcstd_path.exists() and not force:
        raise BaseGeometryLockError(
            "01_BASE_GEOMETRY/base_shell.FCStd is locked. "
            "Pass --force (with approval) to archive and replace."
        )

    archived_paths = archive_base_geometry(target_base_dir, target_archive_root) if force else []
    target_base_dir.mkdir(parents=True, exist_ok=True)

    step_path = target_base_dir / "base_shell.step"
    render_stl_path = target_base_dir / "base_shell_render.stl"
    report_path = target_base_dir / "geometry_report.json"
    preview_glb_path = target_base_dir / "preview.glb"

    views_meta: dict[str, Any] = {}
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        cad_input = input_path

        # GLB / GLTF / FBX go through Blender first to produce a clean mm-scaled OBJ for FreeCAD
        if ext in {".glb", ".gltf", ".fbx"}:
            bridge_obj = tmp_path / "bridge_mm.obj"
            views_meta = render_model_views(
                input_path=input_path,
                output_dir=target_base_dir,
                blender_cmd=blender_cmd,
                source_unit="m",
                preview_glb=preview_glb_path,
                export_obj_mm=bridge_obj,
            )
            cad_input = bridge_obj

        worker_cfg_path = tmp_path / "freecad_cfg.json"
        worker_cfg_path.write_text(
            json.dumps(
                {
                    "input_path": str(cad_input.resolve()),
                    "fcstd_path": str(fcstd_path.resolve()),
                    "step_path": str(step_path.resolve()),
                    "render_stl_path": str(render_stl_path.resolve()),
                    "report_path": str(report_path.resolve()),
                }
            ),
            encoding="utf-8",
        )
        worker_script = tmp_path / "freecad_import_worker.py"
        worker_script.write_text(
            FREECAD_WORKER_TEMPLATE.format(cfg_path=str(worker_cfg_path)),
            encoding="utf-8",
        )

        # IMPORTANT: Call freecadcmd <script.py> directly without -c
        proc = subprocess.run(
            [str(fc_bin), str(worker_script)],
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
        if proc.returncode != 0 or not report_path.is_file():
            raise RuntimeError(
                f"FreeCAD import failed (code {proc.returncode}): "
                f"{(proc.stderr or proc.stdout).strip()[-800:]}"
            )

    report: dict[str, Any] = json.loads(report_path.read_text(encoding="utf-8"))

    # Render 4 Closed-Loop views via Blender (for non-GLB inputs or when STL was generated)
    if ext not in {".glb", ".gltf", ".fbx"}:
        render_source = render_stl_path if render_stl_path.is_file() else None
        if render_source is None and ext in {".dae", ".obj", ".stl"}:
            render_source = input_path
        if render_source is not None:
            views_meta = render_model_views(
                input_path=render_source,
                output_dir=target_base_dir,
                blender_cmd=blender_cmd,
                source_unit="mm",
                preview_glb=preview_glb_path,
            )

    report.update(
        {
            "source_file": input_path.name,
            "source_format": ext.lstrip(".").upper(),
            "imported_at": datetime.now(UTC).isoformat(),
            "archived_previous_count": len(archived_paths),
            "fcstd_file": fcstd_path.name,
            "step_file": step_path.name if step_path.is_file() else None,
            "preview_glb": preview_glb_path.name if preview_glb_path.is_file() else None,
            "views": [
                f"views/{name}"
                for name in ("front.png", "top.png", "side.png", "iso.png")
                if (target_base_dir / "views" / name).is_file()
            ],
            "blender_bounds_mm": views_meta.get("bounds_mm"),
        }
    )
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Import base building geometry from SketchUp Pro exports into 01_BASE_GEOMETRY/."
        ),
    )
    parser.add_argument(
        "--input",
        required=True,
        type=Path,
        help="Path to IFC, DXF, DAE, OBJ, GLB, STEP, or STL file.",
    )
    parser.add_argument(
        "--base-dir",
        type=Path,
        default=None,
        help="Target base geometry directory (default: 01_BASE_GEOMETRY).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Archive existing base geometry to 99_ARCHIVE/01_BASE_GEOMETRY/ and replace it.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        report = import_base_geometry(
            input_path=args.input,
            base_dir=args.base_dir,
            force=args.force,
        )
    except BaseGeometryLockError as exc:
        print(f"[LOCKED] {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
