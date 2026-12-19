"""Headless Closed-Loop CAD manufacturing pipeline for PKG_03_Fabrication (KRK-001).

Generates via host FreeCAD 26.3 (`freecadcmd`), ezdxf (AutoCAD R2018), and Blender 5.3:
  - cad/KH1_Kitchen_Assembly.step (parametric B-rep kitchen assembly in mm)
  - cad/KM1_Collector_Shroud.step (parametric sheet-metal shroud for ШК-1 in mm)
  - cad/KM1_FlatPattern_1to1.dxf (pure 1:1 CNC laser flat pattern: CUT_OUTER, CUT_INNER, BEND_LINES)
  - cad/KH1_Countertop_Cutouts_1to1.dxf (pure 1:1 countertop CNC cutouts)
  - cad/views/{front,top,side,iso}.png + cad/preview_kh1.glb (4 Closed-Loop views)
  - cad/cad_verification.json (numeric Bounding Boxes, volumes, and sanity checks)
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import ezdxf

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.render_views import render_model_views  # noqa: E402

WIP_D04 = REPO_ROOT / "02_WORK_IN_PROGRESS" / "D04_Custom_Fabrication"
SUMMARY_PATH = WIP_D04 / "fabrication_summary.json"
CAD_DIR = WIP_D04 / "cad"
DEFAULT_FREECAD_CMD = Path("/data/luna-cad/runtime/freecad/usr/bin/freecadcmd")
DEFAULT_BLENDER_CMD = Path("/data/luna-cad/runtime/blender/blender")


def _build_freecad_worker_source(
    kitchen_len_mm: float,
    countertop_h_mm: float,
    km1_w: float,
    km1_d: float,
    km1_h: float,
    km1_t: float,
    kh1_step_out: Path,
    kh1_stl_out: Path,
    km1_step_out: Path,
) -> str:
    return f"""import json
import Part
import Mesh

kitchen_len = {kitchen_len_mm!r}
countertop_h = {countertop_h_mm!r}
run_len = kitchen_len - 600.0
plinth_h = 100.0
top_t = 38.0
base_h = countertop_h - plinth_h - top_t

# 1. Kitchen assembly KH-1 (all dimensions in mm)
plinth = Part.makeBox(kitchen_len, 550.0, plinth_h)
tall_col = Part.makeBox(600.0, 600.0, 2220.0)

# Base cabinet run with visual vertical module grooves
base_run = Part.makeBox(run_len, 580.0, base_h)
base_run.translate(FreeCAD.Vector(600.0, 0.0, plinth_h))
groove_xs = [1400.0, 2000.0, 2600.0, 3200.0]
for gx in groove_xs:
    if 650.0 < gx < kitchen_len - 50.0:
        groove = Part.makeBox(6.0, 12.0, base_h - 4.0)
        groove.translate(FreeCAD.Vector(gx - 3.0, -1.0, plinth_h + 2.0))
        base_run = base_run.cut(groove)

# Countertop with boolean cutouts for sink (720x440) and hob (560x490)
countertop = Part.makeBox(run_len, 600.0, top_t)
countertop.translate(FreeCAD.Vector(600.0, 0.0, countertop_h - top_t))
sink_cut = Part.makeBox(720.0, 440.0, top_t + 4.0)
sink_cut.translate(FreeCAD.Vector(640.0, 80.0, countertop_h - top_t - 2.0))
hob_x = min(600.0 + run_len - 620.0, 2620.0)
hob_cut = Part.makeBox(560.0, 490.0, top_t + 4.0)
hob_cut.translate(FreeCAD.Vector(hob_x, 55.0, countertop_h - top_t - 2.0))
countertop = countertop.cut(sink_cut).cut(hob_cut)

# Upper wall cabinets (rear-aligned against Y=600 mm wall face)
upper = Part.makeBox(run_len, 340.0, 820.0)
upper.translate(FreeCAD.Vector(600.0, 260.0, countertop_h + 500.0))

kh1 = Part.makeCompound([plinth, tall_col, base_run, countertop, upper])
kh1.exportStep({str(kh1_step_out)!r})

# Export tessellated STL for Blender 4-view Closed-Loop inspection
verts, facets = kh1.tessellate(1.5)
tris = []
for f in facets:
    tris.append([verts[f[0]], verts[f[1]], verts[f[2]]])
mesh = Mesh.Mesh(tris)
mesh.write({str(kh1_stl_out)!r})

# 2. Sheet-metal protective shroud KM-1 for collector cabinet ШК-1
outer = Part.makeBox({km1_w!r}, {km1_d!r}, {km1_h!r})
inner = Part.makeBox({km1_w - 2 * km1_t!r}, {km1_d - km1_t!r}, {km1_h - 2 * km1_t!r})
inner.translate(FreeCAD.Vector({km1_t!r}, {km1_t!r}, {km1_t!r}))
km1 = outer.cut(inner)
for z_slot in (540.0, 580.0, 620.0):
    slot = Part.makeBox(520.0, {km1_t + 4.0!r}, 16.0)
    slot.translate(FreeCAD.Vector(({km1_w!r} - 520.0) / 2.0, -2.0, z_slot))
    km1 = km1.cut(slot)
km1.exportStep({str(km1_step_out)!r})

kh1_bb = kh1.BoundBox
km1_bb = km1.BoundBox
summary = {{
    "kh1_bbox_mm": {{
        "x": round(kh1_bb.XLength, 2),
        "y": round(kh1_bb.YLength, 2),
        "z": round(kh1_bb.ZLength, 2),
        "min": [round(kh1_bb.XMin, 2), round(kh1_bb.YMin, 2), round(kh1_bb.ZMin, 2)],
        "max": [round(kh1_bb.XMax, 2), round(kh1_bb.YMax, 2), round(kh1_bb.ZMax, 2)],
    }},
    "kh1_volume_m3": round(kh1.Volume / 1e9, 4),
    "km1_bbox_mm": {{
        "x": round(km1_bb.XLength, 2),
        "y": round(km1_bb.YLength, 2),
        "z": round(km1_bb.ZLength, 2),
        "min": [round(km1_bb.XMin, 2), round(km1_bb.YMin, 2), round(km1_bb.ZMin, 2)],
        "max": [round(km1_bb.XMax, 2), round(km1_bb.YMax, 2), round(km1_bb.ZMax, 2)],
    }},
    "km1_volume_cm3": round(km1.Volume / 1e3, 2),
}}
print("FREECAD_CAD_SUMMARY:" + json.dumps(summary))
"""


def _write_km1_flat_pattern_dxf(out_path: Path, w: float, d: float, h: float) -> None:
    """Write a pure 1:1 CNC laser flat pattern DXF (no frames, text, or dimensions)."""
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 4  # millimeters
    doc.linetypes.add("DASHED_BEND", pattern=[12.0, 8.0, -4.0])
    doc.layers.add("CUT_OUTER", color=1)
    doc.layers.add("CUT_INNER", color=5)
    doc.layers.add("BEND_LINES", color=3, linetype="DASHED_BEND")
    msp = doc.modelspace()

    # Cruciform flat pattern: (W + 2D) x (H + 2D) with 4 corner reliefs of D x D
    outer_pts = [
        (d, 0.0),
        (d + w, 0.0),
        (d + w, d),
        (d + w + d, d),
        (d + w + d, d + h),
        (d + w, d + h),
        (d + w, d + h + d),
        (d, d + h + d),
        (d, d + h),
        (0.0, d + h),
        (0.0, d),
        (d, d),
    ]
    msp.add_lwpolyline(outer_pts, close=True, dxfattribs={"layer": "CUT_OUTER"})

    # 3 ventilation louver cutouts inside the front panel region
    slot_w = 520.0
    slot_h = 16.0
    sx0 = d + (w - slot_w) / 2.0
    for z_slot in (540.0, 580.0, 620.0):
        sy0 = d + z_slot
        pts = [
            (sx0, sy0),
            (sx0 + slot_w, sy0),
            (sx0 + slot_w, sy0 + slot_h),
            (sx0, sy0 + slot_h),
        ]
        msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": "CUT_INNER"})

    # 4 mounting holes Ø8.5 mm on side flanges
    hole_r = 4.25
    for cx, cy in (
        (d / 2.0, d + 80.0),
        (d / 2.0, d + h - 80.0),
        (d + w + d / 2.0, d + 80.0),
        (d + w + d / 2.0, d + h - 80.0),
    ):
        msp.add_circle((cx, cy), radius=hole_r, dxfattribs={"layer": "CUT_INNER"})

    # 4 dashed bend lines marking inner rectangle (W x H)
    bend_segments = [
        ((d, d), (d + w, d)),
        ((d + w, d), (d + w, d + h)),
        ((d + w, d + h), (d, d + h)),
        ((d, d + h), (d, d)),
    ]
    for p1, p2 in bend_segments:
        msp.add_line(p1, p2, dxfattribs={"layer": "BEND_LINES"})

    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.saveas(out_path)


def _write_kh1_countertop_dxf(out_path: Path, run_len_mm: float) -> None:
    """Write a pure 1:1 CNC countertop cutout DXF (no frames, text, or dimensions)."""
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 4  # millimeters
    doc.layers.add("CUT_OUTER", color=1)
    doc.layers.add("CUT_INNER", color=5)
    msp = doc.modelspace()

    depth = 600.0
    msp.add_lwpolyline(
        [(0.0, 0.0), (run_len_mm, 0.0), (run_len_mm, depth), (0.0, depth)],
        close=True,
        dxfattribs={"layer": "CUT_OUTER"},
    )

    # Sink cutout (720 x 440 mm) with 10 mm corner chamfers
    c = 10.0
    sx, sy, sw, sh = 40.0, 80.0, 720.0, 440.0
    sink_pts = [
        (sx + c, sy),
        (sx + sw - c, sy),
        (sx + sw, sy + c),
        (sx + sw, sy + sh - c),
        (sx + sw - c, sy + sh),
        (sx + c, sy + sh),
        (sx, sy + sh - c),
        (sx, sy + c),
    ]
    msp.add_lwpolyline(sink_pts, close=True, dxfattribs={"layer": "CUT_INNER"})

    # Faucet hole Ø35 mm centered behind sink
    msp.add_circle((sx + sw / 2.0, sy + sh + 40.0), radius=17.5, dxfattribs={"layer": "CUT_INNER"})

    # Induction hob cutout (560 x 490 mm)
    hx = min(run_len_mm - 620.0, 2020.0)
    hy, hw, hh = 55.0, 560.0, 490.0
    hob_pts = [
        (hx + c, hy),
        (hx + hw - c, hy),
        (hx + hw, hy + c),
        (hx + hw, hy + hh - c),
        (hx + hw - c, hy + hh),
        (hx + c, hy + hh),
        (hx, hy + hh - c),
        (hx, hy + c),
    ]
    msp.add_lwpolyline(hob_pts, close=True, dxfattribs={"layer": "CUT_INNER"})

    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.saveas(out_path)


def build_cad_artifacts(
    freecad_cmd: Path = DEFAULT_FREECAD_CMD,
    blender_cmd: Path = DEFAULT_BLENDER_CMD,
) -> dict[str, Any]:
    if not SUMMARY_PATH.is_file():
        calc_script = WIP_D04 / "calc_fabrication_yangibazar.py"
        subprocess.run([sys.executable, str(calc_script)], cwd=str(REPO_ROOT), check=True)

    summary = json.loads(SUMMARY_PATH.read_text(encoding="utf-8"))
    kitchen_len = float(summary["kitchen_length_mm"])
    countertop_h = float(summary["countertop_height_mm"])
    km1_dims = summary["km1_dims_mm"]
    km1_w = float(km1_dims["width_mm"])
    km1_d = float(km1_dims["depth_mm"])
    km1_h = float(km1_dims["height_mm"])
    km1_t = float(km1_dims["sheet_mm"])

    CAD_DIR.mkdir(parents=True, exist_ok=True)
    kh1_step = CAD_DIR / "KH1_Kitchen_Assembly.step"
    km1_step = CAD_DIR / "KM1_Collector_Shroud.step"
    km1_dxf = CAD_DIR / "KM1_FlatPattern_1to1.dxf"
    kh1_dxf = CAD_DIR / "KH1_Countertop_Cutouts_1to1.dxf"
    preview_glb = CAD_DIR / "preview_kh1.glb"

    with tempfile.TemporaryDirectory(prefix="karkas_pkg03_cad_") as tmpdir:
        tmp = Path(tmpdir)
        kh1_stl = tmp / "kh1_assembly.stl"
        worker_py = tmp / "gen_pkg03_step.py"
        worker_src = _build_freecad_worker_source(
            kitchen_len_mm=kitchen_len,
            countertop_h_mm=countertop_h,
            km1_w=km1_w,
            km1_d=km1_d,
            km1_h=km1_h,
            km1_t=km1_t,
            kh1_step_out=kh1_step,
            kh1_stl_out=kh1_stl,
            km1_step_out=km1_step,
        )
        # Ensure FreeCAD module is imported explicitly inside freecadcmd script
        worker_py.write_text("import FreeCAD\n" + worker_src, encoding="utf-8")

        proc = subprocess.run(
            [str(freecad_cmd), str(worker_py)],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"freecadcmd failed (rc={proc.returncode}):\n{(proc.stdout + proc.stderr)[-1200:]}"
            )
        cad_meta: dict[str, Any] | None = None
        for line in proc.stdout.splitlines():
            if line.startswith("FREECAD_CAD_SUMMARY:"):
                cad_meta = json.loads(line.split("FREECAD_CAD_SUMMARY:", 1)[1].strip())
                break
        if cad_meta is None:
            raise RuntimeError("freecadcmd finished without FREECAD_CAD_SUMMARY output.")

        assert kh1_step.is_file() and km1_step.is_file() and kh1_stl.is_file()

        _write_km1_flat_pattern_dxf(km1_dxf, km1_w, km1_d, km1_h)
        _write_kh1_countertop_dxf(kh1_dxf, kitchen_len - 600.0)

        # Render 4 Closed-Loop views via Blender (temporary STL cleaned up with TemporaryDirectory)
        render_model_views(
            input_path=kh1_stl,
            output_dir=CAD_DIR,
            source_unit="mm",
            preview_glb=preview_glb,
            blender_cmd=blender_cmd,
        )

    views_generated = [
        name
        for name in ("front.png", "top.png", "side.png", "iso.png")
        if (CAD_DIR / "views" / name).is_file()
    ]
    verification: dict[str, Any] = {
        **cad_meta,
        "room8_clearance_ok": bool(summary["room8_clearance_ok"]),
        "step_files": [kh1_step.name, km1_step.name],
        "dxf_files": [km1_dxf.name, kh1_dxf.name],
        "preview_glb": preview_glb.name if preview_glb.is_file() else None,
        "views_generated": views_generated,
        "dxf_standard": "AutoCAD R2018 ($INSUNITS=4 mm, 1:1, CUT_OUTER/CUT_INNER/BEND_LINES)",
    }
    ver_path = CAD_DIR / "cad_verification.json"
    ver_path.write_text(json.dumps(verification, ensure_ascii=False, indent=2), encoding="utf-8")
    return verification


def main() -> int:
    ver = build_cad_artifacts()
    print(
        f"[PKG_03 CAD OK] KH1={ver['kh1_bbox_mm']['x']}x{ver['kh1_bbox_mm']['y']}x"
        f"{ver['kh1_bbox_mm']['z']}mm | KM1={ver['km1_bbox_mm']['x']}x{ver['km1_bbox_mm']['y']}x"
        f"{ver['km1_bbox_mm']['z']}mm | views={ver['views_generated']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
