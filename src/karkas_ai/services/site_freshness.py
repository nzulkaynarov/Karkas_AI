"""Freshness of the site-wide artifacts derived from the base IFC models.

The whole-plot preview (``preview.glb``, the four views, ``scene_inventory.json``), the D05
renders and the plan of the house the sections work over are built from two sources: the site model
``yangibazar.ifc`` and the LiDAR-checked house model ``dream_home.ifc``. Each derived
artifact records the SHA-256 of the sources it was built from; an artifact whose recorded
hashes differ from the current files is stale. The plan of the house and the packages take
nothing from the plot: they are stale only when the house changed.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

#: Base models the site-wide artifacts are built from (file names in 01_BASE_GEOMETRY).
SITE_SOURCES = ("yangibazar.ifc", "dream_home.ifc")
HOUSE_SOURCE = "dream_home.ifc"
INVENTORY_NAME = "scene_inventory.json"
D05_MANIFEST = Path("02_WORK_IN_PROGRESS/D05_Visuals_Landscape/visuals_manifest.json")
#: The plan of the house the sections, the views and the finishes read (services/base_plan.py).
BASE_PLAN = Path("02_WORK_IN_PROGRESS/D01_Architecture_Layout/base_plan.json")
_EO_POINTS = Path("02_WORK_IN_PROGRESS/D02_Electrical_Automation/eo_points.csv")
#: Packages made from tables: the package's own table first, then the others it reads. A
#: change of any of them makes the package stale. The builder's package draws the lights of
#: the electrical table on its ceiling sheets and counts their niches, and counts the floors
#: and walls from the table of finishes.
SECTION_TABLES: dict[str, tuple[Path, ...]] = {
    "PKG_01_Electrical": (_EO_POINTS,),
    "PKG_02_MEP_HVAC": (Path("02_WORK_IN_PROGRESS/D03_MEP_HVAC_Plumbing/vk_points.csv"),),
    "PKG_04_General_Works": (
        Path("02_WORK_IN_PROGRESS/D01_Architecture_Layout/pt_ceilings.csv"),
        Path("02_WORK_IN_PROGRESS/D01_Architecture_Layout/general_works.csv"),
        Path("02_WORK_IN_PROGRESS/D05_Visuals_Landscape/room_finishes.csv"),
        _EO_POINTS,
    ),
}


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


def tables_of(repo_root: Path, pkg: str) -> tuple[Path, ...]:
    """The tables a package reads: the pilot's by what its programs read, any other object's
    by the sections that go into the package."""
    if own_programs(repo_root, pkg):
        return SECTION_TABLES.get(pkg, ())
    from karkas_ai.services import package_bom  # it reads the sections, which read this module

    # a package nothing is made from tables for keeps the tables its programs would read
    return package_bom.tables(repo_root, pkg) or SECTION_TABLES.get(pkg, ())


def readers(pkg: str) -> list[str]:
    """The other packages that read this package's own table: they are rebuilt with it."""
    own = SECTION_TABLES.get(pkg, ())[:1]
    return [p for p, tables in SECTION_TABLES.items() if p != pkg and set(own) & set(tables)]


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


def package_sources(repo_root: Path, pkg: str) -> dict[str, str]:
    """What a package is built from now: the base models and the tables it reads."""
    sources = current_sources(repo_root / "01_BASE_GEOMETRY")
    for table in tables_of(repo_root, pkg):
        if (repo_root / table).is_file():
            sources[table.name] = sha256_file(repo_root / table)
    return sources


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


def _house(sources: dict[str, str] | None) -> str | None:
    return (sources or {}).get(HOUSE_SOURCE)


def stale_site_artifacts(repo_root: Path) -> list[str]:
    """Names of the site-wide artifacts built from other versions of the base models."""
    base_dir = repo_root / "01_BASE_GEOMETRY"
    now = current_sources(base_dir)
    stale = []
    for label, path in (
        ("модель участка и её виды", base_dir / INVENTORY_NAME),
        ("виды участка", repo_root / D05_MANIFEST),
    ):
        if path.is_file() and _recorded(path) != now:
            stale.append(label)
    if (repo_root / BASE_PLAN).is_file() and _house(_recorded(repo_root / BASE_PLAN)) != _house(
        now
    ):
        stale.append("план дома для разделов")
    return stale


def stale_packages(repo_root: Path) -> list[str]:
    """Package codes whose release was built from another model of the house, or from another
    state of a table it reads (or does not say)."""
    stale = []
    for meta in sorted((repo_root / "03_DELIVERABLES").glob("PKG_*/package_meta.json")):
        recorded = _recorded(meta)
        now = package_sources(repo_root, meta.parent.name)
        now.pop(SITE_SOURCES[0], None)  # the plot is not what a package is made from
        if recorded is None or any(recorded.get(name) != now[name] for name in now):
            stale.append(meta.parent.name)
    return stale
