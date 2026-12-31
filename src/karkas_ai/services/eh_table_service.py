"""Service for reading, validating, updating, and rebuilding EH geometry from eh_table.csv."""

from __future__ import annotations

import csv
import io
import json
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from karkas_ai.models import EhOpeningItem
from karkas_ai.services import site_freshness
from karkas_ai.services.deliverables_service import build_package_pdfs
from karkas_ai.services.rebuild_tx import run_rebuild_transaction
from scripts.build_site_composite import build_site_composite
from scripts.run_dh_engine import resolve_freecad_python, run_dh_pipeline

EH_VALID_STATUSES = {"замер", "решение", "предварительно", "sketchup", "неизвестно"}

# Room-to-openings mapping (iPhone LiDAR RoomPlan survey 2026-12-19):
# twin windows О1+О10, О2+О11, О4+О12 replace single 2400 mm SketchUp blocks; О6 absent on site.
ROOM_OPENINGS_MAP: dict[int, list[str]] = {
    1: ["EH_E1_Window_01", "EH_E1_Window_10", "EH_E1_Door_05"],
    2: ["EH_E1_Door_06"],
    3: ["EH_E1_Window_04", "EH_E1_Window_12", "EH_E1_Door_06", "EH_E1_Door_07"],
    4: ["EH_E1_Door_05", "EH_E1_Door_07"],
    5: ["EH_E1_Window_02", "EH_E1_Window_11", "EH_E1_Window_05", "EH_E1_Door_01"],
    6: ["EH_E1_Window_03", "EH_E1_Window_13", "EH_E1_Door_03"],
    7: ["EH_E1_Window_07", "EH_E1_Door_04"],
    8: ["EH_E1_Window_08", "EH_E1_Window_09", "EH_E1_Door_02", "EH_E1_Door_04"],
}

MARK_TO_ELEMENT: dict[str, str] = {
    **{f"О{i}": f"EH_E1_Window_{i:02d}" for i in range(1, 14)},
    **{f"Д{i}": f"EH_E1_Door_{i:02d}" for i in range(1, 8)},
}

ELEMENT_TO_MARK: dict[str, str] = {v: k for k, v in MARK_TO_ELEMENT.items()}


def eh_table_path(repo_root: Path) -> Path:
    return (
        repo_root
        / "02_WORK_IN_PROGRESS"
        / "D01_Architecture_Layout"
        / "dh_engine"
        / "scripts"
        / "freecad"
        / "eh_table.csv"
    )


def _rooms_for_element(element_name: str | None) -> list[int]:
    if not element_name:
        return []
    return [num for num, elems in ROOM_OPENINGS_MAP.items() if element_name in elems]


def _parse_rows(text: str) -> list[list[str]]:
    rows: list[list[str]] = []
    reader = csv.reader(io.StringIO(text), delimiter=";")
    for row in reader:
        rows.append(row)
    return rows


def _dump_rows(rows: list[list[str]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";", lineterminator="\n")
    for row in rows:
        writer.writerow(row)
    return buf.getvalue()


def _format_mm(val: float) -> str:
    if abs(val - round(val)) < 1e-6:
        return str(int(round(val)))
    return f"{val:.1f}"


def compute_eh_status_summary(repo_root: Path) -> dict[str, int]:
    """Count provenance statuses in eh_table.csv (and params.py if readable)."""
    counts: dict[str, int] = {}
    csv_path = eh_table_path(repo_root)
    if csv_path.is_file():
        rows = _parse_rows(csv_path.read_text(encoding="utf-8"))
        for row in rows[1:]:
            if len(row) >= 4 and row[0].strip():
                st = row[3].strip()
                if st:
                    counts[st] = counts.get(st, 0) + 1
    return counts


def list_eh_openings(repo_root: Path) -> list[EhOpeningItem]:
    """Parse all opening records from eh_table.csv into structured items."""
    csv_path = eh_table_path(repo_root)
    if not csv_path.is_file():
        return []

    rows = _parse_rows(csv_path.read_text(encoding="utf-8"))
    grouped: dict[str, dict[str, list[str]]] = {}
    for row in rows[1:]:
        if len(row) < 6 or not row[0].strip():
            continue
        rec_id, field = row[0].strip(), row[1].strip()
        if "_Opening_" not in rec_id:
            continue
        grouped.setdefault(rec_id, {})[field] = row

    items: list[EhOpeningItem] = []
    for rec_id, fields in grouped.items():
        wall_id = rec_id.split("_Opening_")[0]
        elem = fields.get("элемент", [""] * 6)[2].strip() or None
        mark = ELEMENT_TO_MARK.get(elem or "", rec_id.split("_Opening_")[-1])
        if elem is None:
            mark = f"ПР-{wall_id[-2:]}"

        def _num(name: str, row_map: dict[str, list[str]] = fields) -> float:
            raw = row_map.get(name, ["", "", "0", "", "", ""])[2].strip()
            try:
                return float(raw.replace(",", "."))
            except ValueError:
                return 0.0

        width_row = fields.get("ширина", ["", "", "0", "sketchup", "", ""])
        sill_row = fields.get("низ", ["", "", "0", "sketchup", "", ""])
        height_row = fields.get("высота", ["", "", "0", "sketchup", "", ""])
        fill_kind = fields.get("заполнение", ["", "", "", "", "", ""])[2].strip()

        # Worst/least-certain status across core dimensions reflects verification state
        statuses = {width_row[3].strip(), height_row[3].strip(), sill_row[3].strip()}
        if statuses == {"замер"}:
            status = "замер"
        elif "sketchup" in statuses:
            status = "sketchup"
        elif "предварительно" in statuses:
            status = "предварительно"
        else:
            status = width_row[3].strip() or "sketchup"

        source = width_row[4].strip() or sill_row[4].strip()
        note = width_row[5].strip() or sill_row[5].strip()

        items.append(
            EhOpeningItem(
                record_id=rec_id,
                element_name=elem,
                mark=mark,
                wall_id=wall_id,
                room_nums=_rooms_for_element(elem),
                fill_kind=fill_kind,
                offset_mm=_num("привязка"),
                width_mm=_num("ширина"),
                height_mm=_num("высота"),
                sill_mm=_num("низ"),
                status=status,
                source=source,
                note=note,
            )
        )
    return items


def resolve_opening_record_id(repo_root: Path, identifier: str) -> str | None:
    """Resolve short mark ('О8'), element name ('EH_E1_Window_08'), or record ID."""
    norm = identifier.strip()
    upper = norm.upper().replace("O", "О").replace("D", "Д")
    target_elem = MARK_TO_ELEMENT.get(upper)
    for item in list_eh_openings(repo_root):
        if item.record_id == norm or item.element_name == norm:
            return item.record_id
        if target_elem and item.element_name == target_elem:
            return item.record_id
        if item.mark.upper() == upper:
            return item.record_id
    return None


def update_eh_openings(
    repo_root: Path,
    updates: list[dict[str, Any]],
    run_check: bool = True,
) -> list[dict[str, Any]]:
    """Update fields in eh_table.csv with atomic backup and dh_engine check rollback.

    Each update dict supports:
      record_id (or mark/element_name), width_mm, height_mm, sill_mm, offset_mm,
      status (must be in EH_VALID_STATUSES), source, note.
    """
    csv_path = eh_table_path(repo_root)
    if not csv_path.is_file():
        raise FileNotFoundError(f"eh_table.csv not found: {csv_path}")

    original_bytes = csv_path.read_bytes()
    rows = _parse_rows(original_bytes.decode("utf-8"))
    field_map = {
        "width_mm": "ширина",
        "height_mm": "высота",
        "sill_mm": "низ",
        "offset_mm": "привязка",
    }

    applied_diffs: list[dict[str, Any]] = []
    for upd in updates:
        raw_id = str(
            upd.get("record_id") or upd.get("element_name") or upd.get("mark") or ""
        ).strip()
        rec_id = resolve_opening_record_id(repo_root, raw_id)
        if not rec_id:
            raise ValueError(f"Unknown EH opening identifier: {raw_id}")

        status = str(upd.get("status") or "замер").strip()
        if status not in EH_VALID_STATUSES:
            raise ValueError(
                f"Invalid eh_table status '{status}'. Allowed: {sorted(EH_VALID_STATUSES)}"
            )
        source = str(upd.get("source") or "Замер / Karkas Desk v0.2").strip()
        note = str(upd.get("note") or "").strip()

        for key, csv_field in field_map.items():
            if upd.get(key) is None:
                continue
            new_val = float(upd[key])
            if key in {"width_mm", "height_mm"} and new_val <= 0:
                raise ValueError(f"{rec_id} {csv_field} must be > 0 (got {new_val}).")
            if key in {"sill_mm", "offset_mm"} and new_val < 0:
                raise ValueError(f"{rec_id} {csv_field} must be >= 0 (got {new_val}).")

            matched = False
            for row in rows[1:]:
                if len(row) >= 6 and row[0].strip() == rec_id and row[1].strip() == csv_field:
                    before_val = row[2].strip()
                    before_status = row[3].strip()
                    row[2] = _format_mm(new_val)
                    row[3] = status
                    row[4] = source
                    if note:
                        row[5] = note
                    applied_diffs.append(
                        {
                            "record_id": rec_id,
                            "mark": ELEMENT_TO_MARK.get(
                                str(upd.get("element_name") or ""),
                                raw_id,
                            ),
                            "field": csv_field,
                            "before": before_val,
                            "after": row[2],
                            "before_status": before_status,
                            "after_status": status,
                            "source": source,
                        }
                    )
                    matched = True
                    break
            if not matched:
                raise ValueError(f"Field '{csv_field}' not found for record '{rec_id}'.")

    if not applied_diffs:
        return []

    csv_path.write_text(_dump_rows(rows), encoding="utf-8")
    if run_check:
        try:
            run_dh_pipeline(mode="check", repo_root=repo_root)
        except Exception as exc:
            csv_path.write_bytes(original_bytes)
            raise ValueError(f"dh_engine invariant check failed; reverted changes: {exc}") from exc

    return applied_diffs


def _reslice_eh_section_1200(repo_root: Path, freecad_cmd: Path) -> None:
    """Re-slice 01_BASE_GEOMETRY/dream_home.ifc at +1200mm into D02/eh_section_1200.json."""
    fc_py = resolve_freecad_python(freecad_cmd)
    engine_dir = repo_root / "02_WORK_IN_PROGRESS" / "D01_Architecture_Layout" / "dh_engine"
    ifc_path = repo_root / "01_BASE_GEOMETRY" / "dream_home.ifc"
    out_json = (
        repo_root / "02_WORK_IN_PROGRESS" / "D02_Electrical_Automation" / "eh_section_1200.json"
    )
    if not fc_py.is_file() or not ifc_path.is_file():
        return

    code = r"""
import json, os, sys
import ifcopenshell
import ifcopenshell.util.placement as up
import numpy as np
import shapely

engine_dir = os.environ["ENGINE_DIR"]
ifc_path = os.environ["IFC_PATH"]
out_json = os.environ["OUT_JSON"]
sys.path.insert(0, os.path.join(engine_dir, "scripts"))
sys.path.insert(0, os.path.join(engine_dir, "scripts", "freecad"))
import ifc_section as S
import plan_rooms
import plan_table as T
import eh_wall_types as WT

f = ifcopenshell.open(ifc_path)
walls = [e for e in f.by_type("IfcWall")]
wins = [e for e in f.by_type("IfcWindow")]
doors = [e for e in f.by_type("IfcDoor")]

wall_bodies = S.bodies(f, walls)
cut_z = 1200.0
pieces = S.cut(wall_bodies, cut_z)
merged = S.merge([pc.shape for pc in pieces])
polys = []
for p in shapely.get_parts(merged):
    if p.geom_type == "Polygon" and not p.is_empty:
        ext = [[round(x, 1), round(y, 1)] for x, y in p.exterior.coords]
        holes = [[[round(x, 1), round(y, 1)] for x, y in r.coords] for r in p.interiors]
        polys.append({"ext": ext, "holes": holes})

openings = []
for elem in wins + doors:
    bs = S.bodies(f, [elem])
    if not bs:
        continue
    pts = np.concatenate([b.tri.reshape(-1, 3) for b in bs], axis=0)
    x0, y0 = float(pts[:, 0].min()), float(pts[:, 1].min())
    x1, y1 = float(pts[:, 0].max()), float(pts[:, 1].max())
    openings.append({
        "name": elem.Name,
        "kind": elem.is_a(),
        "bbox": [round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1)],
    })

# Openings with no window or door (arches, open passages): their own geometry, and the wall
# they cut. A separate key: `openings` stays the windows and doors the packages count.
passages = []
for op in f.by_type("IfcOpeningElement"):
    if op.HasFillings:
        continue
    bs = S.bodies(f, [op])
    if not bs:
        continue
    pts = np.concatenate([b.tri.reshape(-1, 3) for b in bs], axis=0)
    x0, y0 = float(pts[:, 0].min()), float(pts[:, 1].min())
    x1, y1 = float(pts[:, 0].max()), float(pts[:, 1].max())
    hosts = [r.RelatingBuildingElement.Name for r in op.VoidsElements]
    passages.append({
        "name": op.Name,
        "kind": op.is_a(),
        "wall": hosts[0] if hosts else None,
        "bbox": [round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1)],
    })

records, _ = T.load("EH")
twalls, _ = T.resolve(records, "EH", WT.wall_thickness)
# Room names live in the IFC (IfcSpace.LongName, from the project passport)
space_names = {sp.Name: sp.LongName for sp in f.by_type("IfcSpace")}
rooms = []
for rm in plan_rooms.rooms(twalls, 1.0):
    cx, cy = rm.center()
    rooms.append({
        "num": rm.number,
        "name": space_names.get("EH_E1_Space_%02d" % rm.number),
        "bounds": [round(rm.x0, 1), round(rm.y0, 1), round(rm.x1, 1), round(rm.y1, 1)],
        "center": [round(cx, 1), round(cy, 1)],
        "area_m2": round(rm.area / 1e6, 2),
    })

b = merged.bounds
data = {
    "bounds_mm": [round(v, 1) for v in b],
    "wall_polys": polys,
    "openings": openings,
    "passages": passages,
    "rooms": rooms,
}
with open(out_json, "w", encoding="utf-8") as fh:
    json.dump(data, fh, ensure_ascii=False, indent=2)
"""
    env = {
        **os.environ,
        "DH_ROOT": str(engine_dir.resolve()),
        "ENGINE_DIR": str(engine_dir.resolve()),
        "IFC_PATH": str(ifc_path.resolve()),
        "OUT_JSON": str(out_json.resolve()),
    }
    subprocess.run(
        [str(fc_py), "-c", code], env=env, capture_output=True, text=True, timeout=90, check=True
    )


def _refresh_preview_eh_glb(repo_root: Path, freecad_cmd: Path, blender_cmd: Path) -> bool:
    """Re-export Draco-compressed 01_BASE_GEOMETRY/preview_eh.glb from dream_home.ifc."""
    fc_py = resolve_freecad_python(freecad_cmd)
    ifc_path = repo_root / "01_BASE_GEOMETRY" / "dream_home.ifc"
    glb_out = repo_root / "01_BASE_GEOMETRY" / "preview_eh.glb"
    if not fc_py.is_file() or not blender_cmd.is_file() or not ifc_path.is_file():
        return False

    # The IFC goes to glTF through ifcopenshell's own serializer (materials kept, glTF Y-up
    # axes); Blender only re-exports it with Draco. (An OBJ hop lost the materials and laid
    # the house on its side.)
    with tempfile.TemporaryDirectory() as tmp:
        raw_glb = Path(tmp) / "eh_raw.glb"
        mesh_code = r"""
import multiprocessing, os
import ifcopenshell, ifcopenshell.geom as geom
f = ifcopenshell.open(os.environ["IFC_PATH"])
skip = ("IfcSpace", "IfcOpeningElement", "IfcVirtualElement")
elements = [
    e for e in f.by_type("IfcProduct")
    if e.Representation and not any(e.is_a(c) for c in skip)
]
settings = geom.settings()
ser = geom.serializers.glb(os.environ["GLB_RAW"], settings)
ser.setFile(f)
ser.writeHeader()
it = geom.iterator(settings, f, multiprocessing.cpu_count(), include=elements)
if it.initialize():
    while True:
        ser.write(it.get())
        if not it.next():
            break
ser.finalize()
"""
        res1 = subprocess.run(
            [str(fc_py), "-c", mesh_code],
            env={**os.environ, "IFC_PATH": str(ifc_path), "GLB_RAW": str(raw_glb)},
            capture_output=True,
            text=True,
            timeout=90,
            check=False,
        )
        if res1.returncode != 0 or not raw_glb.is_file() or raw_glb.stat().st_size == 0:
            return False

        blender_code = (
            "import bpy, os\n"
            "bpy.ops.wm.read_factory_settings(use_empty=True)\n"
            "bpy.ops.import_scene.gltf(filepath=os.environ['GLB_IN'])\n"
            "bpy.ops.export_scene.gltf(filepath=os.environ['GLB_OUT'], "
            "export_format='GLB', export_draco_mesh_compression_enable=True)\n"
        )
        res2 = subprocess.run(
            [str(blender_cmd), "--background", "--factory-startup", "--python-expr", blender_code],
            env={**os.environ, "GLB_IN": str(raw_glb), "GLB_OUT": str(glb_out)},
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        return res2.returncode == 0 and glb_out.is_file()


def _current_draft_version(repo_root: Path, pkg: str, default_ver: str) -> str:
    meta_path = repo_root / "03_DELIVERABLES" / pkg / "package_meta.json"
    if meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            ver = meta.get("draft_version") or meta.get("current_version")
            if isinstance(ver, str) and ver.startswith("v"):
                return ver
        except (OSError, ValueError):
            pass
    return default_ver


def next_minor_version(version: str) -> str:
    """`v1.3` -> `v1.4`; anything else is returned unchanged."""
    m = re.fullmatch(r"v(\d+)\.(\d+)", version)
    return f"v{m.group(1)}.{int(m.group(2)) + 1}" if m else version


def _bump_draft_versions(repo_root: Path, pkgs: list[str]) -> None:
    """Record the next draft version before the build scripts read it for sheet stamps."""
    for pkg in pkgs:
        meta_path = repo_root / "03_DELIVERABLES" / pkg / "package_meta.json"
        if not meta_path.is_file():
            continue
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        meta["draft_version"] = next_minor_version(_current_draft_version(repo_root, pkg, "v1.0"))
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")


#: The programs written for the pilot's house, kept among its data: they count its packages.
_PROGRAMS = {
    "PKG_01_Electrical": ("D02_Electrical_Automation", "calc_electrical", "build_pkg01"),
    "PKG_02_MEP_HVAC": ("D03_MEP_HVAC_Plumbing", "calc_mep", "build_pkg02"),
    "PKG_03_Fabrication": ("D04_Custom_Fabrication", "calc_fabrication", "build_pkg03"),
    "PKG_04_General_Works": ("D01_Architecture_Layout", "build_pkg04"),
}


def own_programs(repo_root: Path, pkg: str) -> bool:
    """Whether this object counts the package by programs of its own.

    Only the pilot does. Any other object has none: what its sections take is counted from
    their tables, and an edit of a table remakes the section's files alone.
    """
    folder, *names = _PROGRAMS.get(pkg, ("", ""))
    wip = repo_root / "02_WORK_IN_PROGRESS" / folder
    return bool(folder) and all((wip / f"{name}_yangibazar.py").is_file() for name in names)


def refresh_eh_derived_artifacts(
    repo_root: Path,
    freecad_cmd: Path,
    blender_cmd: Path,
    status_base_url: str,
    packages_only: bool = False,
    electrics_only: bool = False,
    progress_cb: Callable[[int, str], None] | None = None,
    before_rebuild: Callable[[], object] | None = None,
    bump_versions: bool = False,
    only_package: str = "",
) -> dict[str, Any]:
    """Rebuild all derived artifacts atomically: restore the previous state on any failure.

    `before_rebuild` runs inside the same transaction (e.g. an eh_table.csv edit), so a
    failed rebuild also undoes that edit. `bump_versions` issues the rebuilt packages as
    the next draft (v1.3 -> v1.4) because their content changed: QR codes on sheets
    printed earlier then report the old version as no longer current. `only_package`
    rebuilds one package: a change of a section's table touches no other (`electrics_only`
    is the same for «Электрика»).
    """
    only = only_package or ("PKG_01_Electrical" if electrics_only else "")

    def _run() -> dict[str, Any]:
        if before_rebuild is not None:
            before_rebuild()
        return _refresh_eh_derived_artifacts_unlocked(
            repo_root=repo_root,
            freecad_cmd=freecad_cmd,
            blender_cmd=blender_cmd,
            status_base_url=status_base_url,
            packages_only=packages_only or bool(only),
            only_package=only,
            progress_cb=progress_cb,
            bump_versions=bump_versions,
        )

    return run_rebuild_transaction(repo_root, _run)


def refresh_plot_artifacts(
    repo_root: Path,
    freecad_cmd: Path,
    blender_cmd: Path,
    before_rebuild: Callable[[], object] | None = None,
    progress_cb: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """After an edit around the house: the plot's model, its views and the files given out.

    The house and the packages are not touched: nothing in them comes from the yard. One
    transaction, like the full rebuild.
    """
    from karkas_ai.services import base_export

    def step(pct: int, msg: str) -> None:
        if progress_cb is not None:
            progress_cb(pct, msg)

    def _run() -> dict[str, Any]:
        if before_rebuild is not None:
            step(5, "Правки в модель участка...")
            before_rebuild()
        step(20, "Модель участка и виды...")
        built_at = _redraw_plot(repo_root, freecad_cmd, blender_cmd)
        step(90, "Файл участка для 3D-программы...")
        base_export.build(repo_root, resolve_freecad_python(freecad_cmd))
        step(100, "Пересборка завершена")
        return {"packages_rebuilt": [], "site_composite_built_at": built_at}

    return run_rebuild_transaction(repo_root, _run)


def _redraw_plot(repo_root: Path, freecad_cmd: Path, blender_cmd: Path) -> str:
    """The whole-plot model with its four views, then the renders made from it."""
    site = build_site_composite(repo_root, freecad_cmd, blender_cmd)
    d05 = repo_root / "02_WORK_IN_PROGRESS" / "D05_Visuals_Landscape" / "render_d05_visuals.py"
    if d05.is_file():
        subprocess.run(
            [sys.executable, str(d05)],
            cwd=str(repo_root),
            env={**os.environ, "KARKAS_BLENDER_CMD": str(blender_cmd)},
            check=True,
            timeout=300,
        )
    return str(site["built_at"])


def _reseat_points(repo_root: Path, before: dict[str, Any], plan: dict[str, Any]) -> list[str]:
    """The points of every section follow their walls; returns the ones that need a look."""
    from karkas_ai.services import section_files, sections

    off: list[str] = []
    for section in sections.ALL:
        path = repo_root / section.table
        if not path.is_file():
            continue
        was = section_files.parse_csv(path.read_text("utf-8"))
        rows, away = section_files.reseat(was, before, plan)
        path.write_text(section_files.rows_csv(rows), encoding="utf-8")
        off += away if section is sections.ELECTRICS else [f"{section.name}: {x}" for x in away]
    return off


def _refresh_eh_derived_artifacts_unlocked(
    repo_root: Path,
    freecad_cmd: Path,
    blender_cmd: Path,
    status_base_url: str,
    packages_only: bool = False,
    only_package: str = "",
    progress_cb: Callable[[int, str], None] | None = None,
    bump_versions: bool = False,
) -> dict[str, Any]:
    """Rebuild IFC, section JSON, preview GLB, calcs, packages, budget and the plan of the house."""

    def step(pct: int, msg: str) -> None:
        if progress_cb is not None:
            progress_cb(pct, msg)

    summary: dict[str, Any] = {"packages_rebuilt": []}
    wip = repo_root / "02_WORK_IN_PROGRESS"
    only = only_package
    # a package that reads the table of the one asked for is rebuilt with it
    with_it = [only, *site_freshness.readers(only)] if only else []
    general = "PKG_04_General_Works" in with_it if only else not packages_only
    rebuilt = ["PKG_04_General_Works"] if general else []
    rebuilt.append("PKG_01_Electrical")
    if (
        not only
        and (wip / "D03_MEP_HVAC_Plumbing" / "calc_mep_yangibazar.py").is_file()
        and (wip / "D03_MEP_HVAC_Plumbing" / "build_pkg02_yangibazar.py").is_file()
    ):
        rebuilt.append("PKG_02_MEP_HVAC")
    if (
        not only
        and (wip / "D04_Custom_Fabrication" / "calc_fabrication_yangibazar.py").is_file()
        and (wip / "D04_Custom_Fabrication" / "build_pkg03_yangibazar.py").is_file()
    ):
        rebuilt.append("PKG_03_Fabrication")
    if bump_versions:
        _bump_draft_versions(repo_root, with_it if only else rebuilt)

    if not packages_only:
        step(15, "Сборка dream_home.ifc и листов обмера через dh_engine...")
        fc_py = resolve_freecad_python(freecad_cmd)
        dh_res = run_dh_pipeline(
            mode="build",
            sync_base=True,
            repo_root=repo_root,
            freecad_python=fc_py,
        )
        summary["dh_engine_checks"] = sum(dh_res.values())

        step(40, "Сечение на отметке +1200 мм и статусы размеров...")
        _reslice_eh_section_1200(repo_root, freecad_cmd)
        report_path = repo_root / "01_BASE_GEOMETRY" / "geometry_report.json"
        if report_path.is_file():
            rep = json.loads(report_path.read_text(encoding="utf-8"))
            rep["eh_status_summary"] = compute_eh_status_summary(repo_root)
            report_path.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")

        if fc_py.is_file():
            # before the packages: the electrical one is counted from this plan and table
            step(50, "План дома для разделов и точки электрики на новых местах...")
            from karkas_ai.services import base_plan, section_return, sections

            try:
                before = base_plan.load(repo_root)
            except base_plan.BasePlanError:
                before = {}  # the first plan of this checkout: the points stay as they are
            plan = base_plan.build(repo_root, fc_py)
            summary["base_plan"] = {"rooms": len(plan["rooms"]), "walls": len(plan["walls"])}
            summary["points_off"] = _reseat_points(repo_root, before, plan)
            section_return.issue_plan(repo_root)
            for section in sections.ALL:
                if (repo_root / section.table).is_file():
                    section_return.issue(repo_root, section)
            for table in sections.TABLES:  # after the sections: it draws their points
                if (repo_root / table.table).is_file():
                    table.issue(repo_root)

        step(58, "Пересборка 3D Draco-превью Старого дома (preview_eh.glb)...")
        summary["preview_eh_glb_refreshed"] = _refresh_preview_eh_glb(
            repo_root, freecad_cmd, blender_cmd
        )

        if blender_cmd.is_file() and resolve_freecad_python(freecad_cmd).is_file():
            step(62, "Модель участка со Старым домом по обмеру и виды...")
            summary["site_composite_built_at"] = _redraw_plot(repo_root, freecad_cmd, blender_cmd)

    electrics = only in ("", "PKG_01_Electrical")
    if electrics:
        step(72, "Пересчёт электрики и ведомости материалов...")
        calc_script = (
            repo_root
            / "02_WORK_IN_PROGRESS"
            / "D02_Electrical_Automation"
            / "calc_electrical_yangibazar.py"
        )
        subprocess.run(
            [sys.executable, str(calc_script)], cwd=str(repo_root), check=True, timeout=60
        )

    if general:
        step(82, "Пересборка пакета «Общестрой»...")
        pkg04_script = (
            repo_root
            / "02_WORK_IN_PROGRESS"
            / "D01_Architecture_Layout"
            / "build_pkg04_yangibazar.py"
        )
        subprocess.run(
            [sys.executable, str(pkg04_script)], cwd=str(repo_root), check=True, timeout=120
        )
        ver04 = _current_draft_version(repo_root, "PKG_04_General_Works", "v1.0")
        build_package_pdfs(
            deliverables_dir=repo_root / "03_DELIVERABLES",
            archive_dir=repo_root / "99_ARCHIVE",
            master_context_dir=repo_root / "00_MASTER_CONTEXT",
            status_base_url=status_base_url,
            pkg="PKG_04_General_Works",
            version=ver04,
            approved=False,
        )
        summary["packages_rebuilt"].append(f"PKG_04_General_Works ({ver04})")

    if electrics:
        step(92, "Пересборка пакета «Электрика»...")
        pkg01_script = (
            repo_root
            / "02_WORK_IN_PROGRESS"
            / "D02_Electrical_Automation"
            / "build_pkg01_yangibazar.py"
        )
        subprocess.run(
            [sys.executable, str(pkg01_script)], cwd=str(repo_root), check=True, timeout=120
        )
        ver01 = _current_draft_version(repo_root, "PKG_01_Electrical", "v1.1")
        build_package_pdfs(
            deliverables_dir=repo_root / "03_DELIVERABLES",
            archive_dir=repo_root / "99_ARCHIVE",
            master_context_dir=repo_root / "00_MASTER_CONTEXT",
            status_base_url=status_base_url,
            pkg="PKG_01_Electrical",
            version=ver01,
            approved=False,
        )
        summary["packages_rebuilt"].append(f"PKG_01_Electrical ({ver01})")

    d03_calc = (
        repo_root / "02_WORK_IN_PROGRESS" / "D03_MEP_HVAC_Plumbing" / "calc_mep_yangibazar.py"
    )
    d03_build = (
        repo_root / "02_WORK_IN_PROGRESS" / "D03_MEP_HVAC_Plumbing" / "build_pkg02_yangibazar.py"
    )
    if only in ("", "PKG_02_MEP_HVAC") and d03_calc.is_file() and d03_build.is_file():
        step(95, "Пересборка пакета «Отопление и вода»...")
        subprocess.run([sys.executable, str(d03_calc)], cwd=str(repo_root), check=True, timeout=60)
        subprocess.run(
            [sys.executable, str(d03_build)], cwd=str(repo_root), check=True, timeout=120
        )
        ver02 = _current_draft_version(repo_root, "PKG_02_MEP_HVAC", "v1.0")
        build_package_pdfs(
            deliverables_dir=repo_root / "03_DELIVERABLES",
            archive_dir=repo_root / "99_ARCHIVE",
            master_context_dir=repo_root / "00_MASTER_CONTEXT",
            status_base_url=status_base_url,
            pkg="PKG_02_MEP_HVAC",
            version=ver02,
            approved=False,
        )
        summary["packages_rebuilt"].append(f"PKG_02_MEP_HVAC ({ver02})")

    d04_calc = (
        repo_root
        / "02_WORK_IN_PROGRESS"
        / "D04_Custom_Fabrication"
        / "calc_fabrication_yangibazar.py"
    )
    d04_cad = repo_root / "02_WORK_IN_PROGRESS" / "D04_Custom_Fabrication" / "build_cad_pkg03.py"
    d04_build = (
        repo_root / "02_WORK_IN_PROGRESS" / "D04_Custom_Fabrication" / "build_pkg03_yangibazar.py"
    )
    if not only and d04_calc.is_file() and d04_build.is_file():
        step(97, "Пересборка пакета «Изделия и мебель» и файлов для цеха...")
        subprocess.run([sys.executable, str(d04_calc)], cwd=str(repo_root), check=True, timeout=60)
        if d04_cad.is_file() and freecad_cmd.is_file() and blender_cmd.is_file():
            subprocess.run(
                [sys.executable, str(d04_cad)], cwd=str(repo_root), check=True, timeout=180
            )
        subprocess.run(
            [sys.executable, str(d04_build)], cwd=str(repo_root), check=True, timeout=120
        )
        ver03 = _current_draft_version(repo_root, "PKG_03_Fabrication", "v1.0")
        build_package_pdfs(
            deliverables_dir=repo_root / "03_DELIVERABLES",
            archive_dir=repo_root / "99_ARCHIVE",
            master_context_dir=repo_root / "00_MASTER_CONTEXT",
            status_base_url=status_base_url,
            pkg="PKG_03_Fabrication",
            version=ver03,
            approved=False,
        )
        summary["packages_rebuilt"].append(f"PKG_03_Fabrication ({ver03})")

    budget_script = repo_root / "scripts" / "build_master_budget.py"
    if budget_script.is_file():
        step(99, "Пересчёт сводной сметы 04_BUDGET_AND_PROCUREMENT...")
        from scripts.build_master_budget import build_master_budget

        build_master_budget(repo_root)

    if not packages_only and resolve_freecad_python(freecad_cmd).is_file():
        step(99, "Файл дома для 3D-программы...")
        from karkas_ai.services import base_export

        base_export.build(repo_root, resolve_freecad_python(freecad_cmd))

    step(100, "Пересборка завершена")
    return summary
