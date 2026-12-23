"""Freshness of the site-wide artifacts derived from the base IFC models.

The whole-plot preview (``preview.glb``, the four views, ``scene_inventory.json``), the D05
renders and the plan of the house the sections work over are built from two sources: the site model
``yangibazar.ifc`` and the LiDAR-checked house model ``dream_home.ifc``. Each derived
artifact records the SHA-256 of the sources it was built from; an artifact whose recorded
hashes differ from the current files is stale.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

#: Base models the site-wide artifacts are built from (file names in 01_BASE_GEOMETRY).
SITE_SOURCES = ("yangibazar.ifc", "dream_home.ifc")
INVENTORY_NAME = "scene_inventory.json"
D05_MANIFEST = Path("02_WORK_IN_PROGRESS/D05_Visuals_Landscape/visuals_manifest.json")
#: The plan of the house the sections, the views and the finishes read (services/base_plan.py).
BASE_PLAN = Path("02_WORK_IN_PROGRESS/D01_Architecture_Layout/base_plan.json")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def current_sources(base_dir: Path) -> dict[str, str]:
    """SHA-256 of each source model that exists now."""
    return {
        name: sha256_file(base_dir / name) for name in SITE_SOURCES if (base_dir / name).is_file()
    }


def _recorded(path: Path) -> dict[str, str] | None:
    if not path.is_file():
        return None
    try:
        data: Any = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return None
    if isinstance(data, list):  # the D05 manifest is a list of renders sharing one source set
        data = data[0] if data and isinstance(data[0], dict) else {}
    sources = data.get("sources") if isinstance(data, dict) else None
    return sources if isinstance(sources, dict) else None


def stale_site_artifacts(repo_root: Path) -> list[str]:
    """Names of the site-wide artifacts built from other versions of the base models."""
    base_dir = repo_root / "01_BASE_GEOMETRY"
    now = current_sources(base_dir)
    stale = []
    for label, path in (
        ("модель участка и её виды", base_dir / INVENTORY_NAME),
        ("виды участка", repo_root / D05_MANIFEST),
        ("план дома для разделов", repo_root / BASE_PLAN),
    ):
        if path.is_file() and _recorded(path) != now:
            stale.append(label)
    return stale


def stale_packages(repo_root: Path) -> list[str]:
    """Package codes whose release was built from other base models (or does not say)."""
    base = current_sources(repo_root / "01_BASE_GEOMETRY")
    stale = []
    for meta in sorted((repo_root / "03_DELIVERABLES").glob("PKG_*/package_meta.json")):
        if _recorded(meta) != base:
            stale.append(meta.parent.name)
    return stale
