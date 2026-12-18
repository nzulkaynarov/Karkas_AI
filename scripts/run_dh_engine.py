"""Subprocess adapter to execute the isolated Python 3.13 dh_engine CAD scripts.

Runs parameter checks, parametric IFC builds (dream_home.ifc), 1:50 floor plan
generation (plan_e1.pdf), and field survey sheets (survey_eh.pdf) using
FreeCAD's embedded Python runtime (which includes ifcopenshell, shapely, matplotlib).
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DH_ENGINE_DIR = REPO_ROOT / "02_WORK_IN_PROGRESS" / "D01_Architecture_Layout" / "dh_engine"
DEFAULT_FREECAD_PYTHON = Path("/data/luna-cad/runtime/freecad/usr/bin/python")


def resolve_freecad_python(freecad_cmd: Path | None = None) -> Path:
    """Locate FreeCAD's embedded Python 3.13 interpreter."""
    if freecad_cmd is not None:
        candidate = freecad_cmd.parent / "python"
        if candidate.is_file():
            return candidate
    env_fc = os.environ.get("KARKAS_FREECAD_CMD")
    if env_fc:
        candidate = Path(env_fc).parent / "python"
        if candidate.is_file():
            return candidate
    return DEFAULT_FREECAD_PYTHON


def prepare_engine_workspace(repo_root: Path = REPO_ROOT) -> Path:
    """Link master context CAD sources and seed dream_home.ifc into dh_engine."""
    engine_dir = repo_root / "02_WORK_IN_PROGRESS" / "D01_Architecture_Layout" / "dh_engine"
    exports_dir = engine_dir / "reference" / "exports"
    model_dir = engine_dir / "model"
    logs_dir = engine_dir / "out" / "logs"
    exports_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)
    logs_dir.mkdir(parents=True, exist_ok=True)

    inputs_dir = repo_root / "00_MASTER_CONTEXT" / "inputs_measurements"
    for ext in ("dae", "glb"):
        src = inputs_dir / f"План дома - янгибазар.{ext}"
        dst = exports_dir / f"yangibazar.{ext}"
        if src.is_file() and not dst.exists():
            dst.symlink_to(src.resolve())

    base_ifc = repo_root / "01_BASE_GEOMETRY" / "dream_home.ifc"
    engine_ifc = model_dir / "dream_home.ifc"
    if base_ifc.is_file() and not engine_ifc.is_file():
        shutil.copy2(base_ifc, engine_ifc)

    return engine_dir


def run_engine_script(
    script_rel: str,
    freecad_python: Path,
    engine_dir: Path,
    timeout_seconds: int = 120,
) -> tuple[int, str]:
    """Run one dh_engine script and verify RESULT: PASS in DH_LOG."""
    script_path = engine_dir / script_rel
    if not script_path.is_file():
        raise FileNotFoundError(f"dh_engine script not found: {script_path}")

    log_dir = engine_dir / "out" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / f"{script_path.stem}.log"
    log_file.write_text("", encoding="utf-8")

    env = {
        **os.environ,
        "DH_ROOT": str(engine_dir.resolve()),
        "DH_LOG": str(log_file.resolve()),
    }
    proc = subprocess.run(
        [str(freecad_python), str(script_path)],
        cwd=str(engine_dir),
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout_seconds,
        check=False,
    )
    log_text = log_file.read_text(encoding="utf-8", errors="replace")
    if proc.returncode != 0 or "RESULT: PASS" not in log_text:
        detail = (log_text + "\n" + proc.stderr).strip()[-1000:]
        raise RuntimeError(f"{script_rel} failed (rc={proc.returncode}):\n{detail}")

    checks = log_text.count("CHECK OK")
    return checks, log_text


def run_dh_pipeline(
    mode: str = "check",
    sync_base: bool = False,
    repo_root: Path = REPO_ROOT,
    freecad_python: Path | None = None,
) -> dict[str, int]:
    """Execute a dh_engine pipeline mode: check, sheets, or build."""
    fc_py = freecad_python or resolve_freecad_python()
    if not fc_py.is_file():
        raise FileNotFoundError(f"FreeCAD Python not found: {fc_py}")

    engine_dir = prepare_engine_workspace(repo_root)

    mode_scripts: dict[str, list[str]] = {
        "check": [
            "scripts/freecad/check_params.py",
            "scripts/freecad/check_modules.py",
        ],
        "sheets": [
            "scripts/freecad/sheet_plan.py",
            "scripts/freecad/survey_sheet.py",
        ],
        "build": [
            "scripts/freecad/build_eh.py",
            "scripts/freecad/sheet_plan.py",
            "scripts/freecad/survey_sheet.py",
        ],
    }
    if mode not in mode_scripts:
        raise ValueError(f"Unsupported mode '{mode}'. Choose from: {', '.join(mode_scripts)}")

    results: dict[str, int] = {}
    for rel in mode_scripts[mode]:
        checks, _ = run_engine_script(rel, fc_py, engine_dir)
        results[rel] = checks

    if sync_base and mode == "build":
        built_ifc = engine_dir / "model" / "dream_home.ifc"
        if built_ifc.is_file():
            shutil.copy2(built_ifc, repo_root / "01_BASE_GEOMETRY" / "dream_home.ifc")

    return results


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run isolated Python 3.13 dh_engine CAD scripts via FreeCAD Python.",
    )
    parser.add_argument(
        "--mode",
        choices=("check", "sheets", "build"),
        default="check",
        help="Pipeline mode to execute (default: check).",
    )
    parser.add_argument(
        "--sync-base",
        action="store_true",
        help="Sync regenerated dream_home.ifc back to 01_BASE_GEOMETRY/ when mode=build.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        summary = run_dh_pipeline(mode=args.mode, sync_base=args.sync_base)
    except Exception as exc:
        print(f"[DH_ENGINE FAILED] {exc}", file=sys.stderr)
        return 1

    total_checks = sum(summary.values())
    print(f"[DH_ENGINE OK] mode={args.mode} scripts={len(summary)} checks={total_checks}")
    for script_name, cnt in summary.items():
        print(f"  - {script_name}: {cnt} checks")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
