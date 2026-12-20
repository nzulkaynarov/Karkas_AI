"""The furnish page's scene, built on the server from the current models.

`web/dist-server/furnish-base.mjs` (Node; the page's own adapter code, see
`web/server/furnishBase.ts`) converts `dream_home.ifc` with Pascal's IFC converter, adapts it
to the house as the model holds it and adds the whole plot from `yangibazar.ifc`. The result
is a derived draft in `02_WORK_IN_PROGRESS/D01_Architecture_Layout/furnishing/base/scene.json`
(outside Git) that records the SHA-256 of every source. The EH rebuild builds it with the
other derived artifacts; the API rebuilds it on request when any source changed, so the page
never shows a house older than the model.
"""

from __future__ import annotations

import fcntl
import gzip
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from karkas_ai.services.eh_table_service import eh_table_path, list_eh_openings

BASE_DIR = Path("02_WORK_IN_PROGRESS") / "D01_Architecture_Layout" / "furnishing" / "base"
SCENE_NAME = "scene.json"
BUNDLE = Path("web") / "dist-server" / "furnish-base.mjs"
WASM_DIR = Path("web") / "node_modules" / "web-ifc"
SECTION = Path("02_WORK_IN_PROGRESS") / "D02_Electrical_Automation" / "eh_section_1200.json"
_RESULT_PREFIX = "FURNISH_BASE_RESULT "


class FurnishBaseError(RuntimeError):
    pass


def source_paths(repo_root: Path) -> dict[str, Path]:
    """Everything the scene is built from: models, plan section, opening table."""
    return {
        "dream_home.ifc": repo_root / "01_BASE_GEOMETRY" / "dream_home.ifc",
        "yangibazar.ifc": repo_root / "01_BASE_GEOMETRY" / "yangibazar.ifc",
        "eh_section_1200.json": repo_root / SECTION,
        "eh_table.csv": eh_table_path(repo_root),
    }


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def current_sources(repo_root: Path) -> dict[str, str]:
    return {name: _sha256(path) for name, path in source_paths(repo_root).items() if path.is_file()}


def scene_path(repo_root: Path) -> Path:
    return repo_root / BASE_DIR / SCENE_NAME


def recorded_sources(repo_root: Path) -> dict[str, str] | None:
    path = scene_path(repo_root)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    sources = data.get("sources")
    return sources if isinstance(sources, dict) else None


def is_fresh(repo_root: Path) -> bool:
    recorded = recorded_sources(repo_root)
    return recorded is not None and recorded == current_sources(repo_root)


def resolve_node(node_cmd: Path | None = None) -> Path | None:
    """The configured Node, else the one on PATH, else the newest under ~/.nvm."""
    if node_cmd is not None and str(node_cmd) not in ("", "."):
        return node_cmd if node_cmd.is_file() else None
    found = shutil.which("node")
    if found:
        return Path(found)
    nvm = Path.home() / ".nvm" / "versions" / "node"
    candidates = sorted(
        (p for p in nvm.glob("*/bin/node") if p.is_file()),
        key=lambda p: [
            int(x) if x.isdigit() else 0 for x in p.parent.parent.name.lstrip("v").split(".")
        ],
    )
    return candidates[-1] if candidates else None


def can_build(repo_root: Path, node_cmd: Path | None = None) -> bool:
    return (
        resolve_node(node_cmd) is not None
        and (repo_root / BUNDLE).is_file()
        and (repo_root / WASM_DIR).is_dir()
        and all(p.is_file() for p in source_paths(repo_root).values())
    )


def build_furnish_base(repo_root: Path, node_cmd: Path | None = None) -> dict[str, Any]:
    """Build scene.json from the current sources; returns the builder's report."""
    node = resolve_node(node_cmd)
    if node is None:
        raise FurnishBaseError("Нет Node.js на сервере: укажите KARKAS_NODE_CMD.")
    if not (repo_root / BUNDLE).is_file():
        raise FurnishBaseError("Сборщик сцены не собран: выполните pnpm --dir web build.")
    missing = [name for name, path in source_paths(repo_root).items() if not path.is_file()]
    if missing:
        raise FurnishBaseError(f"Нет исходных файлов сцены: {', '.join(missing)}.")
    out = scene_path(repo_root)
    out.parent.mkdir(parents=True, exist_ok=True)
    sources = current_sources(repo_root)
    with tempfile.TemporaryDirectory(prefix="karkas_furnish_") as tmp:
        openings = Path(tmp) / "openings.json"
        openings.write_text(
            json.dumps([o.model_dump() for o in list_eh_openings(repo_root)], ensure_ascii=False),
            encoding="utf-8",
        )
        paths = source_paths(repo_root)
        request = Path(tmp) / "request.json"
        request.write_text(
            json.dumps(
                {
                    "house_ifc": str(paths["dream_home.ifc"]),
                    "site_ifc": str(paths["yangibazar.ifc"]),
                    "section_json": str(paths["eh_section_1200.json"]),
                    "openings_json": str(openings),
                    "wasm_dir": str((repo_root / WASM_DIR).resolve()),
                    "out_json": str(out),
                    "sources": sources,
                }
            ),
            encoding="utf-8",
        )
        proc = subprocess.run(
            [str(node), str(repo_root / BUNDLE), str(request)],
            cwd=str(repo_root / "web"),
            capture_output=True,
            text=True,
            timeout=180,
            env={**os.environ, "NODE_NO_WARNINGS": "1"},
        )
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout).strip().splitlines()[-3:]
        raise FurnishBaseError("Сцена «Обставить» не собралась: " + " | ".join(tail))
    for line in proc.stdout.splitlines():
        if line.startswith(_RESULT_PREFIX):
            return json.loads(line[len(_RESULT_PREFIX) :])
    return {}


def ensure_furnish_base(repo_root: Path, node_cmd: Path | None = None) -> Path:
    """The scene for the current models, gzipped for the page: rebuilt first when any source
    changed. Returns the `.json.gz` file."""
    out = scene_path(repo_root)
    packed = out.with_name(out.name + ".gz")
    out.parent.mkdir(parents=True, exist_ok=True)
    with (out.parent / ".build.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not is_fresh(repo_root):
            build_furnish_base(repo_root, node_cmd)
        if not packed.is_file() or packed.stat().st_mtime < out.stat().st_mtime:
            tmp = packed.with_suffix(".tmp")
            tmp.write_bytes(gzip.compress(out.read_bytes(), compresslevel=6))
            os.replace(tmp, packed)
    return packed
