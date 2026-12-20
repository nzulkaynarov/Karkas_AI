"""Mirror the Pascal editor's runtime assets so the furnish page needs no external CDN.

Collects every asset the installed editor packages reference:
- catalog items (thumbnail, model.glb, floor-plan.png) from the public item storage;
- material textures (`/material/**`), UI icons (`/icons/*.webp|png|svg`) and sound
  effects (`/audios/sfx/*.mp3`) from the editor's asset host;
- Iconify icons used by the editor (one JSON with the needed icons only);
- Draco/Basis decoders and the web-ifc wasm, copied from installed node packages.

Files that already exist are kept, so re-running only fetches what is missing. The mirror
is outside Git (vendor assets); the portal serves it at /pascal-assets and /icons.

Usage: uv run python scripts/mirror_pascal_assets.py [--dest DIR] [--web web]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import shutil
from datetime import UTC, datetime
from pathlib import Path

import httpx

ITEM_STORAGE = "https://byrpxoiotywskoojsrzd.supabase.co/storage/v1/object/public/"
ICONS_HOST = "https://editor.pascal.app"
ICONIFY_API = "https://api.iconify.design"
USER_AGENT = "karkas-desk-asset-mirror/1.0"

_ITEM_RE = re.compile(re.escape(ITEM_STORAGE) + r"([A-Za-z0-9_./-]+)")
_ICON_RE = re.compile(r"/icons/([A-Za-z0-9_-]+\.(?:webp|png|svg))")
_MATERIAL_RE = re.compile(r"['\"]/(material/[A-Za-z0-9_/.-]+\.(?:ktx2|webp|png|jpg))['\"]")
_SFX_RE = re.compile(r"['\"`/]([a-z0-9_]+\.mp3)")
_VIEWER_ICON_RE = re.compile(r"iconUrl\(['\"]([a-z0-9-]+)['\"]\)")
# Any quoted "prefix:name" of the icon sets the editor uses (attributes, maps, templates).
_ICONIFY_RE = re.compile(
    r"['\"`](lucide|mdi|ph|carbon|qlementine-icons|tabler|material-symbols):([a-z0-9][a-z0-9-]*)['\"`]"
)


def _package_dir(web: Path, name: str) -> Path:
    return (web / "node_modules" / name).resolve()


def _sources(web: Path) -> list[Path]:
    roots = [
        _package_dir(web, "@pascal-app/editor") / "src",
        _package_dir(web, "@pascal-app/nodes") / "dist",
        _package_dir(web, "@pascal-app/viewer") / "dist",
        _package_dir(web, "@pascal-app/core") / "dist",
    ]
    return [
        p
        for root in roots
        for p in root.rglob("*")
        if p.suffix in {".ts", ".tsx", ".js"} and p.is_file() and ".test." not in p.name
    ]


def collect(web: Path) -> dict[str, set[str]]:
    """Asset references by kind: items, icons, materials, sounds; `iconify:<prefix>` names."""
    found: dict[str, set[str]] = {k: set() for k in ("items", "icons", "materials", "sounds")}
    for path in _sources(web):
        text = path.read_text(encoding="utf-8", errors="ignore")
        found["items"].update(_ITEM_RE.findall(text))
        found["icons"].update(_ICON_RE.findall(text))
        found["icons"].update(f"{name}.webp" for name in _VIEWER_ICON_RE.findall(text))
        found["materials"].update(_MATERIAL_RE.findall(text))
        found["sounds"].update(_SFX_RE.findall(text))
        for prefix, name in _ICONIFY_RE.findall(text):
            found.setdefault(f"iconify:{prefix}", set()).add(name)
    return found


async def _fetch(client: httpx.AsyncClient, url: str, dest: Path, failures: list[str]) -> bool:
    if dest.is_file() and dest.stat().st_size > 0:
        return False
    try:
        resp = await client.get(url)
        resp.raise_for_status()
    except httpx.HTTPError as exc:
        failures.append(f"{url}: {exc}")
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    tmp.write_bytes(resp.content)
    tmp.replace(dest)
    return True


async def mirror(dest: Path, web: Path, concurrency: int = 8) -> dict[str, object]:
    found = collect(web)
    iconify = {k.split(":", 1)[1]: v for k, v in found.items() if k.startswith("iconify:")}
    failures: list[str] = []
    jobs: list[tuple[str, Path]] = [
        (ITEM_STORAGE + p, dest / "items" / p.removeprefix("items/")) for p in found["items"]
    ]
    jobs += [(f"{ICONS_HOST}/icons/{name}", dest / "icons" / name) for name in found["icons"]]
    # Material textures resolve against the asset base: /pascal-assets/material/...
    jobs += [(f"{ICONS_HOST}/{rel}", dest / rel) for rel in found["materials"]]
    jobs += [(f"{ICONS_HOST}/audios/sfx/{name}", dest / "sfx" / name) for name in found["sounds"]]

    limit = asyncio.Semaphore(concurrency)
    headers = {"User-Agent": USER_AGENT}
    async with httpx.AsyncClient(timeout=60, follow_redirects=True, headers=headers) as client:

        async def one(url: str, path: Path) -> bool:
            async with limit:
                return await _fetch(client, url, path, failures)

        fetched = sum(await asyncio.gather(*(one(u, p) for u, p in jobs)))

        collections = []
        for prefix, names in sorted(iconify.items()):
            try:
                resp = await client.get(
                    f"{ICONIFY_API}/{prefix}.json", params={"icons": ",".join(sorted(names))}
                )
                resp.raise_for_status()
                collections.append(resp.json())
            except httpx.HTTPError as exc:
                failures.append(f"iconify {prefix}: {exc}")
        (dest / "iconify.json").write_text(json.dumps(collections), encoding="utf-8")

    three_libs = _package_dir(web, "three") / "examples" / "jsm" / "libs"
    for sub in ("draco", "basis"):
        src = three_libs / sub
        if src.is_dir():
            shutil.copytree(src, dest / sub, dirs_exist_ok=True)
    web_ifc = _package_dir(web, "@pascal-app/ifc-converter").parent.parent / "web-ifc"
    for wasm in web_ifc.glob("web-ifc*.wasm"):
        (dest / "web-ifc").mkdir(parents=True, exist_ok=True)
        shutil.copy2(wasm, dest / "web-ifc" / wasm.name)

    manifest = {
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        **{kind: len(found[kind]) for kind in ("items", "icons", "materials", "sounds")},
        "iconify_icons": sum(len(v) for v in iconify.values()),
        "fetched_now": fetched,
        "failures": failures,
    }
    (dest / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def main() -> None:
    repo = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dest", type=Path, default=repo / ".cache" / "pascal-assets")
    parser.add_argument("--web", type=Path, default=repo / "web")
    args = parser.parse_args()
    manifest = asyncio.run(mirror(args.dest, args.web))
    print(json.dumps({k: v for k, v in manifest.items() if k != "failures"}, ensure_ascii=False))
    for line in manifest["failures"]:  # type: ignore[union-attr]
        print("FAILED", line)


if __name__ == "__main__":
    main()
