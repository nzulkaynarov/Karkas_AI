"""WireViz harness/terminal rendering service reusing host Graphviz runtime."""

from __future__ import annotations

import csv
import os
import shutil
from pathlib import Path
from typing import Any

FALLBACK_DOT_DIR = Path("/data/luna-cad/runtime/freecad/usr/bin")
# Harnesses live in D02 (electrical) and are issued with the electrical contractor package.
WIREVIZ_PACKAGE = "PKG_01_Electrical"


def ensure_graphviz_in_path() -> str | None:
    """Return path to Graphviz `dot`, prepending FreeCAD's bundled binary dir if needed."""
    existing = shutil.which("dot")
    if existing:
        return existing
    candidate = FALLBACK_DOT_DIR / "dot"
    if candidate.is_file() and os.access(candidate, os.X_OK):
        current_path = os.environ.get("PATH", "")
        os.environ["PATH"] = (
            f"{FALLBACK_DOT_DIR}:{current_path}" if current_path else str(FALLBACK_DOT_DIR)
        )
        return str(candidate)
    return None


def is_wireviz_available() -> bool:
    """Check whether both the wireviz Python package and Graphviz dot binary are available."""
    try:
        import wireviz  # noqa: F401
    except ImportError:
        return False
    return ensure_graphviz_in_path() is not None


def _read_bom_tsv(tsv_path: Path) -> list[dict[str, str]]:
    if not tsv_path.is_file():
        return []
    rows: list[dict[str, str]] = []
    with tsv_path.open("r", encoding="utf-8", errors="replace", newline="") as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        for row in reader:
            cleaned = {str(k).strip(): str(v or "").strip() for k, v in row.items() if k}
            if any(cleaned.values()):
                rows.append(cleaned)
    return rows


def render_wireviz_yaml(yaml_path: Path, out_dir: Path | None = None) -> dict[str, Path]:
    """Render a WireViz YAML harness file into SVG and BOM TSV using bundled Graphviz."""
    dot_path = ensure_graphviz_in_path()
    if dot_path is None:
        raise RuntimeError(
            "Graphviz `dot` executable not found in PATH or /data/luna-cad/runtime/freecad/usr/bin."
        )
    if not yaml_path.is_file():
        raise FileNotFoundError(f"WireViz YAML not found: {yaml_path}")

    target_dir = out_dir or yaml_path.parent
    target_dir.mkdir(parents=True, exist_ok=True)
    stem = yaml_path.stem

    # Call wireviz Python API directly so output formats and names stay deterministic
    from wireviz.wireviz import parse

    parse(
        str(yaml_path.resolve()),
        output_formats=("svg", "tsv"),
        output_dir=str(target_dir.resolve()),
        output_name=stem,
    )

    svg_path = target_dir / f"{stem}.svg"
    tsv_path = target_dir / f"{stem}.bom.tsv"
    if not tsv_path.is_file():
        alt_tsv = target_dir / f"{stem}.tsv"
        if alt_tsv.is_file():
            tsv_path = alt_tsv

    if not svg_path.is_file():
        raise RuntimeError(f"WireViz failed to produce SVG for {yaml_path.name}.")

    return {"svg": svg_path, "bom_tsv": tsv_path}


def _extract_title(yaml_path: Path) -> str:
    try:
        for line in yaml_path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped.startswith("title:"):
                return stripped.split(":", 1)[1].strip().strip("\"'")
    except OSError:
        pass
    return yaml_path.stem


def list_wireviz_diagrams(wip_dir: Path) -> list[dict[str, Any]]:
    """List WireViz diagrams in D02_Electrical_Automation, rendering missing/stale SVGs."""
    d02_dir = wip_dir / "D02_Electrical_Automation"
    if not d02_dir.is_dir():
        return []

    items: list[dict[str, Any]] = []
    for yml in sorted(d02_dir.glob("*.wireviz.yml")):
        stem = yml.stem  # e.g., vru_boiler_ups.wireviz
        svg_path = d02_dir / f"{stem}.svg"
        tsv_path = d02_dir / f"{stem}.bom.tsv"
        needs_render = not svg_path.is_file() or svg_path.stat().st_mtime < yml.stat().st_mtime
        if needs_render:
            try:
                rendered = render_wireviz_yaml(yml, d02_dir)
                svg_path = rendered["svg"]
                tsv_path = rendered["bom_tsv"]
            except Exception as exc:
                items.append(
                    {
                        "stem": stem,
                        "pkg": WIREVIZ_PACKAGE,
                        "title": _extract_title(yml),
                        "yaml_name": yml.name,
                        "svg_url": None,
                        "bom_rows": [],
                        "error": str(exc),
                    }
                )
                continue

        items.append(
            {
                "stem": stem,
                "pkg": WIREVIZ_PACKAGE,
                "title": _extract_title(yml),
                "yaml_name": yml.name,
                "svg_url": f"/api/wireviz/{stem}.svg" if svg_path.is_file() else None,
                "bom_rows": _read_bom_tsv(tsv_path),
                "error": None,
            }
        )
    return items
