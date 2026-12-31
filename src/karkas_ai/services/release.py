"""A release: the set of versions the ГИП approved, kept as files with their fingerprints.

A release copies what the object is made of at that moment — the base, the tables of the
parts, the files given out, the objects of the plot with their sections, the contractors'
packages, the budget, the views — into
`02_WORK_IN_PROGRESS/releases/<N>/` (outside Git, in the daily records backup) and writes
`release.json` with the SHA-256 of every file. Nothing rewrites a release: `verify` reads the
copies again and names a file that no longer matches. Two releases are compared file by
file and by the lines of the packages' lists of materials.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

from karkas_ai.services import clashes, object_plan, object_purchase, sections
from karkas_ai.services.base_plan import BasePlanError

RELEASES = Path("02_WORK_IN_PROGRESS/releases")
GIVEN = Path("02_WORK_IN_PROGRESS/package_standard")
PACKAGES = Path("03_DELIVERABLES")
BASE = (
    Path("01_BASE_GEOMETRY/dream_home.ifc"),
    Path("01_BASE_GEOMETRY/yangibazar.ifc"),
    Path("02_WORK_IN_PROGRESS/D01_Architecture_Layout/base_plan.json"),
)
VIEWS = (
    Path("01_BASE_GEOMETRY/preview.glb"),
    Path("01_BASE_GEOMETRY/preview_eh.glb"),
    *(Path(f"01_BASE_GEOMETRY/views/{name}.png") for name in ("front", "top", "side", "iso")),
)
BUDGET = (
    Path("04_BUDGET_AND_PROCUREMENT/Master_Budget_KRK001.xlsx"),
    Path("04_BUDGET_AND_PROCUREMENT/budget_summary.json"),
)
OBJECTS = "Объекты участка"
FINISHES = Path("02_WORK_IN_PROGRESS/D05_Visuals_Landscape/room_finishes.csv")
RENDERS = Path("02_WORK_IN_PROGRESS/D05_Visuals_Landscape/renders")
RENDER_TITLES = Path("02_WORK_IN_PROGRESS/D05_Visuals_Landscape/visuals_manifest.json")
MODEL = Path("01_BASE_GEOMETRY/preview.glb")  # the whole plot, readable without a decoder
PLAN = BASE[2]
SUMMARY = BUDGET[1]
PACKAGE_TITLES = {
    "PKG_01_Electrical": "Электрика",
    "PKG_02_MEP_HVAC": "Отопление и вода",
    "PKG_03_Fabrication": "Изделия",
    "PKG_04_General_Works": "Общестрой",
}


class ReleaseError(ValueError):
    """The release cannot be made or read; the text is for the person at the screen."""


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _objects(repo_root: Path) -> list[tuple[str, Path]]:
    """The objects of the plot that stand by their own files: the author's file, what was made
    from it, and the tables, rules and files of the sections that lie over each."""
    out: list[tuple[str, Path]] = []
    for name in object_plan.standing(repo_root):
        home, state = GIVEN / object_plan.slug(name), object_plan.record(repo_root, name)
        own = [state.get("file", ""), *state.get("made", []), object_purchase.file(name)]
        out += [(OBJECTS, home / file) for file in own if file]
        for section in sections.objects(repo_root, name):
            folder = repo_root / section.table.parent
            out += [("Таблицы", p.relative_to(repo_root)) for p in sorted(folder.iterdir())]
            out += [(OBJECTS, home / file) for file in section.files]
    return out


def contents(repo_root: Path) -> list[tuple[str, Path]]:
    """What a release holds now: the group each file belongs to and its place in the object."""
    out: list[tuple[str, Path]] = [("Основа", p) for p in BASE]
    out += [("Таблицы", part.table) for part in sections.PARTS]
    out.append(("Таблицы", FINISHES))
    out += [
        ("Файлы для работы", GIVEN / name)
        for name in ("Старый_дом.ifc", "Весь_участок.ifc", "План_дома.dxf")
    ]
    out += [("Файлы для работы", GIVEN / n) for part in sections.PARTS for n in part.files]
    out += _objects(repo_root)
    for folder in sorted((repo_root / PACKAGES).glob("PKG_*")):
        out += [
            ("Пакеты", p.relative_to(repo_root))
            for p in sorted(folder.iterdir())
            if p.is_file() and p.suffix.lower() in (".pdf", ".xlsx", ".json")
        ]
    out += [("Смета", p) for p in BUDGET]
    out += [("Виды", p) for p in VIEWS]
    renders = repo_root / RENDERS
    if renders.is_dir():
        out += [("Виды", p.relative_to(repo_root)) for p in sorted(renders.glob("*.png"))]
        out.append(("Виды", RENDER_TITLES))
    return [(group, path) for group, path in out if (repo_root / path).is_file()]


def versions(repo_root: Path) -> dict[str, str]:
    """The version of every contractor's package as its record names it."""
    out = {}
    for meta in sorted((repo_root / PACKAGES).glob("PKG_*/package_meta.json")):
        data = json.loads(meta.read_text(encoding="utf-8"))
        out[meta.parent.name] = str(data.get("current_version") or data.get("draft_version") or "")
    return out


def _folder(repo_root: Path, number: int) -> Path:
    folder = repo_root / RELEASES / str(number)
    if not (folder / "release.json").is_file():
        raise ReleaseError(f"Выпуска {number} нет.")
    return folder


def load(repo_root: Path, number: int) -> dict[str, Any]:
    text = (_folder(repo_root, number) / "release.json").read_text(encoding="utf-8")
    return dict(json.loads(text))


def listing(repo_root: Path) -> list[dict[str, Any]]:
    """The releases, the latest first."""
    root = repo_root / RELEASES
    if not root.is_dir():
        return []
    numbers = sorted((int(p.name) for p in root.iterdir() if p.name.isdigit()), reverse=True)
    return [load(repo_root, n) for n in numbers]


def make(repo_root: Path, by: str, note: str = "") -> dict[str, Any]:
    """Freeze the object as it is now; the clashes standing at that moment are written down."""
    files = contents(repo_root)
    # The house and its plan are what every release stands on; the file of the whole plot is
    # kept when the object has one (an object set up from its author's file has none yet).
    missing = [str(p) for p in (BASE[0], PLAN) if not (repo_root / p).is_file()]
    if missing:
        raise ReleaseError("Нет файлов основы: " + ", ".join(missing) + ".")
    try:
        meets = [c.text for c in clashes.everywhere(repo_root)]
    except (ValueError, KeyError, StopIteration, object_plan.ObjectPlanError, BasePlanError) as exc:
        raise ReleaseError(f"Таблицы разделов не считаются: {exc}") from exc
    root = repo_root / RELEASES
    root.mkdir(parents=True, exist_ok=True)
    number = max((int(p.name) for p in root.iterdir() if p.name.isdigit()), default=0) + 1
    folder = root / str(number)
    kept = []
    try:
        for group, path in files:
            target = folder / "files" / path
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(repo_root / path, target)
            kept.append(
                {
                    "group": group,
                    "path": path.as_posix(),
                    "sha256": _sha(target),
                    "size": target.stat().st_size,
                }  # fmt: skip
            )
        record = {
            "number": number, "by": by, "at": datetime.now(UTC).isoformat(),
            "note": note.strip(), "packages": versions(repo_root),
            "clashes": meets, "files": kept,
        }  # fmt: skip
        text = json.dumps(record, ensure_ascii=False, indent=1)
        (folder / "release.json").write_text(text, encoding="utf-8")
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)  # half a release is no release
        raise
    return record


def file_of(repo_root: Path, number: int, path: str) -> Path:
    record = load(repo_root, number)
    if path not in {f["path"] for f in record["files"]}:
        raise ReleaseError("Такого файла в выпуске нет.")
    return _folder(repo_root, number) / "files" / path


def verify(repo_root: Path, number: int) -> list[str]:
    """The files of a release that are gone or no longer match their fingerprint."""
    folder = _folder(repo_root, number) / "files"
    out = []
    for f in load(repo_root, number)["files"]:
        kept = folder / f["path"]
        if not kept.is_file():
            out.append(f"{f['path']}: файла нет")
        elif _sha(kept) != f["sha256"]:
            out.append(f"{f['path']}: изменён после выпуска")
    return out


def _column(words: list[str], *marks: str) -> int:
    return next((i for i, w in enumerate(words) if any(m in w for m in marks)), -1)


def bom_lines(path: Path) -> list[dict[str, Any]]:
    """The lines of a package's list of materials as the file names them, one per row."""
    out: list[dict[str, Any]] = []
    if not path.is_file():
        return out
    book = load_workbook(path, read_only=True)
    for sheet in book.worksheets[:1]:  # the list itself; the other sheets explain it
        at: dict[str, int] = {}
        for line in sheet.iter_rows(values_only=True):
            cells = ["" if v is None else v for v in line]
            if at.get("name", -1) < 0:
                words = [str(c).strip().lower() for c in cells]
                at = {
                    "name": _column(words, "наименование", "материал"),
                    "qty": _column(words, "кол"),
                    "price": _column(words, "цена"),
                    "code": _column(words, "артикул", "поз"),
                    "unit": next((i for i, w in enumerate(words) if w.startswith("ед")), -1),
                    "note": _column(words, "примечание", "источник"),
                    "lot": _column(words, "когда покупать"),
                }
                continue
            if max(at["name"], at["qty"]) >= len(cells) or at["qty"] < 0:
                continue

            got = {k: cells[i] if 0 <= i < len(cells) else "" for k, i in at.items()}
            name, qty, price = str(got["name"]).strip(), got["qty"], got["price"]
            if name and isinstance(qty, (int, float)):
                out.append(
                    {
                        "code": str(got["code"]).strip(),
                        "name": name,
                        "unit": str(got["unit"]).strip(),
                        "qty": float(qty),
                        "price": float(price) if isinstance(price, (int, float)) else 0.0,
                        "note": str(got["note"]).strip(),
                        "lot": str(got["lot"]).strip(),  # when it is bought, if the list says
                    }
                )
    book.close()
    return out


def _bom(path: Path) -> dict[str, tuple[float, float]]:
    """The lines of a package's list of materials: name → quantity and its money.

    The sums in the file are live formulas with no kept value, so the money is counted
    here the way the formula does: quantity by price.
    """
    out: dict[str, tuple[float, float]] = {}
    for line in bom_lines(path):
        was = out.get(line["name"], (0.0, 0.0))
        out[line["name"]] = (was[0] + line["qty"], was[1] + line["qty"] * line["price"])
    return out


def compare(repo_root: Path, a: int, b: int) -> dict[str, Any]:
    """Release `a` against the later `b`: the files that differ and the money by lines."""
    first, second = load(repo_root, a), load(repo_root, b)
    was = {f["path"]: f for f in first["files"]}
    now = {f["path"]: f for f in second["files"]}
    files = [
        {
            "path": path,
            "group": (now.get(path) or was[path])["group"],
            "change": "новый" if path not in was else "убран" if path not in now else "изменён",
        }
        for path in sorted({*was, *now})
        if was.get(path, {}).get("sha256") != now.get(path, {}).get("sha256")
    ]
    lines, total = [], 0.0
    boms = sorted(p for p in {*was, *now} if p.endswith("04_BOM_Spec.xlsx"))
    for path in boms:
        old = _bom(_folder(repo_root, a) / "files" / path) if path in was else {}
        new = _bom(_folder(repo_root, b) / "files" / path) if path in now else {}
        for name in sorted({*old, *new}):
            q0, s0 = old.get(name, (0.0, 0.0))
            q1, s1 = new.get(name, (0.0, 0.0))
            if (q0, s0) != (q1, s1):
                total += s1 - s0
                lines.append(
                    {
                        "package": Path(path).parent.name,
                        "name": name,
                        "was": q0,
                        "now": q1,
                        "money": round(s1 - s0, 2),
                    }  # fmt: skip
                )
    return {
        "a": a, "b": b, "files": files, "lines": lines, "money": round(total, 2),
        "packages": {
            pkg: [first["packages"].get(pkg, ""), second["packages"].get(pkg, "")]
            for pkg in sorted({*first["packages"], *second["packages"]})
            if first["packages"].get(pkg) != second["packages"].get(pkg)
        },
    }  # fmt: skip


def shown(repo_root: Path) -> dict[str, Any] | None:
    """The latest release as the client is shown it: views, the model, rooms, the money."""
    releases = listing(repo_root)
    if not releases:
        return None
    record = releases[0]
    number = int(record["number"])
    kept = {f["path"] for f in record["files"]}

    def read(path: Path) -> Any:
        if path.as_posix() not in kept:
            return None
        return json.loads(file_of(repo_root, number, path.as_posix()).read_text(encoding="utf-8"))

    titles = {str(v["filename"]): str(v["title"]) for v in read(RENDER_TITLES) or []}
    renders = sorted(p for p in kept if p.startswith(RENDERS.as_posix() + "/"))
    plan, budget = read(PLAN) or {}, read(SUMMARY) or {}
    rooms = sorted(plan.get("rooms", []), key=lambda r: int(r["number"]))
    return {
        "number": number,
        "at": record["at"],
        "views": [{"name": Path(p).name, "title": titles.get(Path(p).name, "")} for p in renders],
        "model": MODEL.name if MODEL.as_posix() in kept else "",
        "rooms": [
            {"number": int(r["number"]), "name": str(r["name"]), "area_m2": float(r["area_m2"])}
            for r in rooms
        ],
        "total_usd": budget.get("grand_total_usd"),
        "contingency_pct": budget.get("contingency_pct"),
    }


def shown_file(repo_root: Path, name: str) -> Path:
    """A view or the model of the latest release, by its bare name; nothing else is served."""
    releases = listing(repo_root)
    allowed = {(RENDERS / name).as_posix(), MODEL.as_posix() if name == MODEL.name else ""}
    if releases and "/" not in name:
        for f in releases[0]["files"]:
            if f["path"] in allowed and f["path"].endswith((".png", ".glb")):
                return file_of(repo_root, int(releases[0]["number"]), f["path"])
    raise ReleaseError("Такого файла в выпуске нет.")
