"""The objects of the plot: each detailed by its author in a file of its own.

An object stands on the plot first as a zone, a volume that marks its place. Its author
details it in their own program and returns one IFC. That file is measured
(`object_takeoff`: the quantities and the plan), laid over the file of the whole plot
(`scripts/object_into_plot_worker.py`) and kept as a return of the base, so it is compared,
decided on and written in like any other return (`base_return`): receiving it changes
nothing. What the file carries only as its setting (the group «Вокруг») enters the plot on
the word of the one who leads the object, and what was left out once stays left out.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import shutil
import subprocess
import tempfile
import threading
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from karkas_ai.services import (
    base_export,
    base_return,
    object_plan,
    object_purchase,
    object_takeoff,
    section_return,
)
from karkas_ai.services.base_plan import BasePlanError
from karkas_ai.services.sections import HOUSE, plural
from scripts.run_dh_engine import resolve_freecad_python

WORKER = Path(__file__).resolve().parents[3] / "scripts" / "object_into_plot_worker.py"
PLACER = WORKER.with_name("object_place_worker.py")
#: Where the zero of an object's own file stands on the plot: `объект;x;y;поворот` (mm, the
#: frame of the plot; the turn in degrees counter-clockwise). Data, read anew.
PLACES = Path("02_WORK_IN_PROGRESS/D01_Architecture_Layout/object_places.csv")
OUT = object_takeoff.OUT
INDEX = OUT / "plot_objects.json"
RECORD = "object.json"
OWN = "object"  # the object's own files inside a kept return
ZONES = "Участок · Зоны застройки"
TOL = 20  # mm: an outline that differs by less is the same outline
_THINGS = ("предмет", "предмета", "предметов")
_SIDES = (("к западу", 0, -1), ("к югу", 1, -1), ("к востоку", 2, 1), ("к северу", 3, 1))
_LOCK = threading.Lock()


class PlotObjectError(RuntimeError):
    """The object's file cannot be taken; the text is for the person at the screen."""


def slug(name: str) -> str:
    return name.replace(" ", "_")


def folder(repo_root: Path, name: str) -> Path:
    return repo_root / OUT / slug(name)


def _n(value: float, digits: int = 1) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


def _q(value: float, unit: str) -> str:
    """A quantity as it is ordered: pieces are whole."""
    return str(round(value)) if unit == "шт" else _n(value)


def _json(path: Path) -> dict[str, Any] | None:
    try:
        data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data


def _boxes(solid: list[dict[str, Any]]) -> dict[str, list[int]]:
    """The box of every building of the plot: west, south, bottom, east, north, top."""
    out: dict[str, list[int]] = {}
    for e in solid:
        b, name = e["box"], e.get("place", "").partition(" · ")[0]
        was = out.get(name, b)
        out[name] = [
            *(int(min(p, q)) for p, q in zip(was[:3], b[:3], strict=True)),
            *(int(max(p, q)) for p, q in zip(was[3:], b[3:], strict=True)),
        ]
    return out


def index(repo_root: Path, cad_python: Path) -> dict[str, Any]:
    """The zones and the buildings of the file of the whole plot, read once per file."""
    plot = repo_root / base_export.PLOT
    if not plot.is_file():
        raise PlotObjectError("Файла участка ещё нет: он появится после пересборки участка.")
    sha = hashlib.sha256(plot.read_bytes()).hexdigest()
    path = repo_root / INDEX
    with _LOCK:
        kept = _json(path)
        if kept and kept.get("plot_sha256") == sha and "boxes" in kept:
            return kept
        try:
            reading = base_return.read(plot, cad_python)
        except base_return.BaseReturnError as exc:
            raise PlotObjectError(str(exc)) from exc
        solid = [e for e in reading["elements"] if "box" in e]
        data = {
            "plot_sha256": sha,
            "zones": [
                {"name": e["name"], "box": e["box"]} for e in solid if e.get("place") == ZONES
            ],
            "buildings": dict(Counter(e.get("place", "").partition(" · ")[0] for e in solid)),
            "boxes": _boxes(solid),
        }
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        return data


def kept(repo_root: Path, name: str) -> dict[str, Any] | None:
    """What is remembered of an object that came by its own file; None for a zone."""
    return _json(folder(repo_root, name) / RECORD)


def waiting(returns: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The latest return of every object, where nobody has decided on it (the latest first)."""
    latest: dict[str, dict[str, Any]] = {}
    for record in returns:
        own = record.get("object")
        if own:
            latest.setdefault(own["name"], record)
    return {name: r for name, r in latest.items() if not (r.get("applied") or r.get("dismissed"))}


def _about(data: dict[str, Any] | None) -> str:
    if not data:
        return "Объёмов и плана ещё нет: они появятся со следующим файлом объекта."
    own = object_takeoff.counted(data)
    groups = len({e["group"] for e in own})
    return (
        f"{plural(len(own), *_THINGS)} в {plural(groups, 'группе', 'группах', 'группах')}. "
        f"Полы и настилы {_n(object_takeoff.floor_area(data))} м²."
    )


def _note(repo_root: Path, name: str, home: Path) -> str:
    """What the object is, and what its sections take once it has any."""
    about = _about(_json(home / object_takeoff.RECORD))
    if not (home / object_purchase.file(name)).is_file():
        return about
    try:
        money = object_purchase.words(object_purchase.of(repo_root, name))
    except (ValueError, KeyError, StopIteration, object_plan.ObjectPlanError, BasePlanError):
        return about  # a table that does not count is named where it is returned
    return f"{about} {money}".strip()


def listing(repo_root: Path, cad_python: Path) -> list[dict[str, Any]]:
    """The objects that stand on the plot by their own files, then the zones that wait."""
    found = index(repo_root, cad_python)
    waits = waiting(base_return.listing(repo_root))
    out: list[dict[str, Any]] = []
    for path in sorted((repo_root / OUT).glob(f"*/{RECORD}")):
        state = _json(path)
        if not state or state["name"] not in found["buildings"]:
            continue
        files = [state["file"], *state.get("made", []), object_purchase.file(state["name"])]
        out.append(
            {
                "name": state["name"],
                "kind": "object",
                "note": _note(repo_root, state["name"], path.parent),
                "since": state.get("since", ""),
                "file_at": state.get("at", ""),
                "files": [f for f in files if (path.parent / f).is_file()],
                "waiting": waits.get(state["name"]),
            }
        )
    standing = {o["name"] for o in out}
    for zone in found["zones"]:
        if zone["name"] in standing:
            continue
        x0, y0, _, x1, y1, _ = zone["box"]
        out.append(
            {
                "name": zone["name"],
                "kind": "zone",
                "note": f"Пока зона: место на участке {_n((x1 - x0) / 1000)} × "
                f"{_n((y1 - y0) / 1000)} м, без проработки.",
                "since": "",
                "file_at": "",
                "files": [],
                "waiting": waits.get(zone["name"]),
            }
        )
    return out


def scene(repo_root: Path, cad_python: Path) -> tuple[list[dict[str, Any]], list[list[int]]]:
    """What a person looks at in the model of the plot: the house, the objects, the zones;
    and the boxes of what else stands there, which may hide them (the veranda)."""
    found = index(repo_root, cad_python)
    records = (_json(p) for p in sorted((repo_root / OUT).glob(f"*/{RECORD}")))
    names = [HOUSE, *(r["name"] for r in records if r)]
    seen = [{"name": n, "box": found["boxes"][n]} for n in names if n in found["boxes"]]
    standing = {s["name"] for s in seen}
    seen += [
        {"name": z["name"], "box": [int(v) for v in z["box"]]}
        for z in found["zones"]
        if z["name"] not in standing
    ]
    return seen, [box for name, box in found["boxes"].items() if name not in standing]


def file_of(repo_root: Path, name: str, file: str) -> Path:
    """A file of an object that stands on the plot: its author's, or one made from it."""
    state = kept(repo_root, name)
    own = (state["file"], *state.get("made", []), object_purchase.file(name)) if state else ()
    if file not in own:
        raise PlotObjectError("Такого файла нет.")
    path = folder(repo_root, name) / file
    if not path.is_file():
        raise PlotObjectError("Такого файла нет.")
    return path


def returned_file(repo_root: Path, number: int, file: str) -> Path:
    """A file of a kept return of an object: the author's, or one made from it."""
    try:
        record = base_return.load(repo_root, number)
    except base_return.BaseReturnError as exc:
        raise PlotObjectError(str(exc)) from exc
    own = record.get("object") or {}
    if file not in (own.get("file"), *own.get("made", [])):
        raise PlotObjectError("Такого файла нет.")
    return repo_root / base_return.RETURNS / str(number) / OWN / file


# --- what a new file says of the object ---------------------------------------------------


def _outline(data: dict[str, Any]) -> list[int]:
    """The box of the object itself on the plan: west, south, east, north."""
    boxes = [e["box"] for e in object_takeoff.counted(data)]
    return [
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[3] for b in boxes),
        max(b[4] for b in boxes),
    ]


def _sums(data: dict[str, Any]) -> dict[str, Any]:
    return {
        "count": len(object_takeoff.counted(data)),
        "floors": {
            e["name"]: float(e["up_m2"])
            for e in object_takeoff.floors(data)
            if e["group"] not in object_takeoff.AROUND
        },
        "materials": {(m, u): n for m, u, n, _ in object_takeoff.by_material(data)},
    }


def _takeoff_lines(data: dict[str, Any], before: dict[str, Any] | None) -> tuple[list[str], bool]:
    """The quantities in a few lines, and whether they differ from the file that stands."""
    now = _sums(data)
    if before is None:
        most = sorted(now["materials"].items(), key=lambda kv: -kv[1])
        lines = [
            _about(data),
            *(f"{m}: {_n(n)} {u}" for (m, u), n in most[:4] if u != "шт"),
        ]
        return lines, True
    was = _sums(before)
    lines = []
    if now["count"] != was["count"]:
        lines.append(f"Предметов: {was['count']} → {now['count']}")
    for name in dict.fromkeys([*was["floors"], *now["floors"]]):
        a, b = was["floors"].get(name), now["floors"].get(name)
        if a is None:
            lines.append(f"{name}: новый, {_n(b)} м²")
        elif b is None:
            lines.append(f"{name}: был {_n(a)} м², в новом файле нет")
        elif abs(a - b) >= 0.05:
            lines.append(f"{name}: {_n(a)} → {_n(b)} м²")
    for key in dict.fromkeys([*was["materials"], *now["materials"]]):
        a, b = was["materials"].get(key, 0.0), now["materials"].get(key, 0.0)
        if abs(a - b) >= 0.05:
            lines.append(f"{key[0]}: {_q(a, key[1])} → {_q(b, key[1])} {key[1]}")
    if lines:
        return lines, True
    return [f"Объёмы прежние. {_about(data)}"], False


def _room_lines(now: dict[str, Any] | None, was: dict[str, Any] | None) -> list[str]:
    """The rooms the file gives, or what became of the rooms of the file that stands."""

    def size(room: dict[str, Any]) -> str:
        x0, y0, x1, y1 = room["rect"]
        return f"{round(x1 - x0)} × {round(y1 - y0)}"

    rooms = (now or {}).get("rooms", [])
    if not was:
        clear = sum(float(r["area_m2"]) for r in rooms)
        said = plural(len(rooms), "помещение", "помещения", "помещений")
        return [f"{said}, в чистоте {_n(clear)} м²."] if rooms else []
    lines, kept = [], set()
    for old in was["rooms"]:
        x, y = old["label"]
        new = next(
            (
                r
                for r in rooms
                if r["rect"][0] <= x <= r["rect"][2] and r["rect"][1] <= y <= r["rect"][3]
            ),
            None,
        )
        if new is None:
            lines.append(f"Помещения «{old['name']}» ({size(old)} мм) в новом файле нет")
            continue
        kept.add(int(new["number"]))
        if any(abs(a - b) >= 10 for a, b in zip(old["rect"], new["rect"], strict=True)):
            lines.append(f"{new['name']}: {size(old)} → {size(new)} мм в чистоте")
    lines += [
        f"Новое помещение «{r['name']}»: {size(r)} мм в чистоте"
        for r in rooms
        if int(r["number"]) not in kept
    ]
    return lines


def _place_lines(
    data: dict[str, Any], before: dict[str, Any] | None, zone: dict[str, Any] | None,
    others: list[dict[str, Any]],
) -> list[str]:  # fmt: skip
    """Where the object stands: against its zone or its earlier outline, and its neighbours."""
    now = _outline(data)
    lines = []
    if zone is not None:
        z = zone["box"]
        edge = [z[0], z[1], z[3], z[4]]
        over = [
            f"{word} на {(now[i] - edge[i]) * sign} мм"
            for word, i, sign in _SIDES
            if (now[i] - edge[i]) * sign > TOL
        ]
        lines.append(
            f"Выходит за свою зону: {', '.join(over)}." if over else "В пределах своей зоны."
        )
        lines.append(f"Объём зоны «{zone['name']}» уступит место объекту.")
    elif before is not None:
        was = _outline(before)
        moved = [
            f"{word} {'+' if (now[i] - was[i]) * sign > 0 else '−'}{abs(now[i] - was[i])} мм"
            for word, i, sign in _SIDES
            if abs(now[i] - was[i]) > TOL
        ]
        lines.append(
            f"Габарит на участке изменился: {', '.join(moved)}."
            if moved
            else "Габарит на участке прежний."
        )
    now_in, was_in = _reach(data, others), _reach(before, others) if before else {}
    met = []
    for zone_name, names in now_in.items():
        fresh = [n for n in names if n not in was_in.get(zone_name, [])]
        if fresh:
            more = f", ещё {len(fresh) - 3}" if len(fresh) > 3 else ""
            start = "Новое на зоне" if before else "По габаритам на зону"
            verb = "" if before else " заходят"
            met.append(f"{start} «{zone_name}»{verb}: {', '.join(fresh[:3])}{more}.")
    if not met:
        met = ["Новых заходов на соседние зоны нет." if before else "Соседние зоны не задевает."]
    return [*lines, *met]


def _reach(data: dict[str, Any], zones: list[dict[str, Any]]) -> dict[str, list[str]]:
    """The object's things whose boxes lie over a neighbouring zone on the plan, by zone."""
    out: dict[str, list[str]] = {}
    for zone in zones:
        z = zone["box"]
        for e in object_takeoff.counted(data):
            b = e["box"]
            dx = min(b[3], z[3]) - max(b[0], z[0])
            dy = min(b[4], z[4]) - max(b[1], z[1])
            if dx > TOL and dy > TOL:
                out.setdefault(zone["name"], []).append(e["name"])
    return out


def places(repo_root: Path) -> dict[str, tuple[int, int, int]]:
    """The objects whose author keeps them around a zero of their own: object → (x, y, turn)."""
    path = repo_root / PLACES
    if not path.is_file():
        return {}
    rows = csv.DictReader(
        io.StringIO(path.read_text(encoding="utf-8").lstrip("\ufeff")), delimiter=";"
    )
    out = {}
    for row in rows:
        name = (row.get("объект") or "").strip()
        try:
            out[name] = (int(row["x"]), int(row["y"]), int(row.get("поворот") or 0))
        except (KeyError, TypeError, ValueError):
            continue  # a row nobody finished places nothing
    out.pop("", None)
    return out


def _moved(box: list[int], place: tuple[int, int, int]) -> list[int]:
    """The outline of a file on the plan once its zero stands at its place."""
    x, y, turn = place
    c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    xs = [c * px - s * py + x for px in (box[0], box[2]) for py in (box[1], box[3])]
    ys = [s * px + c * py + y for px in (box[0], box[2]) for py in (box[1], box[3])]
    return [round(min(xs)), round(min(ys)), round(max(xs)), round(max(ys))]


def _shared(a: list[int], b: list[int]) -> int:
    """The area two outlines share on the plan."""
    return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))


def own_frame(box: list[int], place: tuple[int, int, int], target: list[int]) -> bool:
    """Whether a file lies around its own zero: moved to its place it covers where the object
    stands better than as it came. A file returned in the frame of the plot is left alone."""
    return _shared(_moved(box, place), target) > _shared(box, target)


def _put(cad_python: Path, ifc: Path, place: tuple[int, int, int]) -> None:
    """Rewrite the file with its zero at its place on the plot."""
    command = [str(cad_python), "-I", str(PLACER), str(ifc), str(ifc), *map(str, place)]
    try:
        subprocess.run(  # noqa: S603 — our own worker, fixed arguments
            command, check=True, capture_output=True, text=True, timeout=300
        )
    except (OSError, subprocess.SubprocessError) as exc:
        detail = getattr(exc, "stderr", "") or str(exc)
        raise PlotObjectError(
            f"Файл не встал на своё место: {detail.strip().splitlines()[-1][-300:]}"
        ) from exc


def admit(filename: str, content: bytes) -> str:
    """The checks that need no reading of the file; the plain name of the file."""
    name = Path(filename).name
    if Path(name).suffix.lower() != ".ifc":
        raise PlotObjectError("Объект принимается файлом IFC: выгрузите модель в этом формате.")
    if len(content) > base_return.MAX_BYTES:
        raise PlotObjectError("Файл больше 64 МБ: проверьте выгрузку.")
    if not content.lstrip().startswith(b"ISO-10303-21"):
        raise PlotObjectError("Это не файл IFC: в нём нет заголовка формата.")
    return name


def receive(
    repo_root: Path, cad_python: Path, name: str, filename: str, content: bytes, by: str,
    progress_cb: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:  # fmt: skip
    """Measure an object's file, lay it over the plot and keep it with its difference.

    Nothing of the plot changes: the result is a return of the base that waits for a word.
    """

    def step(pct: int, msg: str) -> None:
        if progress_cb is not None:
            progress_cb(pct, msg)

    file = admit(filename, content)
    found = index(repo_root, cad_python)
    state = kept(repo_root, name)
    zone = next((z for z in found["zones"] if z["name"] == name), None)
    if zone is None and (state is None or name not in found["buildings"]):
        raise PlotObjectError(f"Объекта «{name}» на участке нет.")
    remembered = list((state or {}).get("left_out", []))
    before = _json(folder(repo_root, name) / object_takeoff.RECORD) if state else None
    place = places(repo_root).get(name)
    put: tuple[int, int, int] | None = None
    with tempfile.TemporaryDirectory() as tmp:
        incoming = Path(tmp) / file
        incoming.write_bytes(content)
        step(10, "Измеряю файл объекта...")
        try:
            data = object_takeoff.measure(repo_root, incoming, cad_python)
            if place and object_takeoff.counted(data):
                z = zone["box"] if zone else None
                target = [z[0], z[1], z[3], z[4]] if z else _outline(before or data)
                if own_frame(_outline(data), place, target):
                    step(25, "Ставлю файл на его место на участке...")
                    _put(cad_python, incoming, place)
                    data = object_takeoff.measure(repo_root, incoming, cad_python)
                    put = place
            if not object_takeoff.counted(data):
                raise PlotObjectError("В файле нет ни одного предмета объекта.")
            sheets = Path(tmp) / "made"
            made = object_takeoff.write(data, sheets, slug(name), repo_root)
        except object_takeoff.TakeoffError as exc:
            raise PlotObjectError(str(exc)) from exc
        step(40, "Ставлю объект на участок...")
        laid = Path(tmp) / f"Весь_участок_{slug(name)}.ifc"
        _lay(repo_root, cad_python, incoming, laid, name, remembered, [name] if zone else [])
        step(65, "Сравниваю с участком...")
        try:
            record = base_return.accept(repo_root, cad_python, laid.name, laid.read_bytes(), by)
        except base_return.BaseReturnError as exc:
            raise PlotObjectError(str(exc)) from exc
        own = repo_root / base_return.RETURNS / str(record["number"]) / OWN
        shutil.copytree(sheets, own)
        shutil.copyfile(incoming, own / file)
    takeoff, differs = _takeoff_lines(data, before)
    takeoff += _room_lines(
        object_plan.of(data, name, repo_root), before and object_plan.of(before, name, repo_root)
    )
    has = {e["name"] for e in data["elements"]}
    record["object"] = {
        "name": name,
        "file": file,
        "made": made,
        "first": zone is not None,
        "left_out": [n for n in remembered if n in has],
        "takeoff": takeoff,
        "takeoff_differs": differs,
        "place": _place_lines(data, before, zone, [z for z in found["zones"] if z["name"] != name]),
    }
    if put:
        turn = f", поворот {put[2]}°" if put[2] else ""
        record["object"]["placed"] = {"x": put[0], "y": put[1], "turn": put[2]}
        record["object"]["place"].insert(
            0,
            f"Файл пришёл в своих координатах: его ноль поставлен на участке в точку "
            f"x {put[0]}, y {put[1]} мм{turn} — по таблице мест объектов.",
        )
    base_return._store(repo_root, record)
    step(100, "Файл принят и ждёт решения")
    return record


def _lay(
    repo_root: Path, cad_python: Path, ifc: Path, out: Path, name: str,
    left_out: list[str], replaces: list[str],
) -> None:  # fmt: skip
    """The file of the whole plot with the object as its own file has it."""
    command = [str(cad_python), str(WORKER), str(repo_root / base_export.PLOT), str(ifc)]
    command += [str(out), name]
    for skipped in left_out:
        command += ["--left-out", skipped]
    for zone in replaces:
        command += ["--replaces", zone]
    try:
        subprocess.run(  # noqa: S603 — our own worker, fixed arguments
            command, check=True, capture_output=True, text=True, timeout=600
        )
    except (OSError, subprocess.SubprocessError) as exc:
        detail = getattr(exc, "stderr", "") or str(exc)
        raise PlotObjectError(f"Объект не встал на участок: {detail.strip()[-300:]}") from exc


# --- the difference for a screen, and writing it in ---------------------------------------


def _group(place: str) -> str:
    return place.partition(" · ")[2] or place


def _new(plot: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    """What the file brings: the object's own things, and the names of its setting."""
    own, setting = [], []
    for n in plot.get("new", []):
        if _group(n["edit"]["place"]) in object_takeoff.AROUND:
            setting.append(n["name"])
        else:
            own.append(n)
    return own, list(dict.fromkeys(setting))


def _gone(plot: dict[str, Any]) -> list[dict[str, Any]]:
    """What stood under the object and is not in its new file; its zone is not such a thing."""
    return [m for m in plot.get("missing", []) if m["place"] != ZONES]


def sections(record: dict[str, Any]) -> list[dict[str, Any]]:
    """The return of an object by its parts, each a title and its lines, for a screen."""
    own_says, plot = record["object"], record.get("plot") or {}
    out: list[dict[str, Any]] = []

    def part(key: str, title: str, lines: list[str]) -> None:
        if lines:
            out.append({"key": key, "title": title, "lines": lines})

    part("failed", "Файл не прошёл приём", [c["text"] for c in record["checks"] if not c["ok"]])
    part("takeoff", "Объёмы объекта", own_says["takeoff"])
    part("place", "Место на участке", own_says["place"])
    own, setting = _new(plot)
    if own_says["first"]:
        groups = Counter(_group(n["edit"]["place"]) for n in own)
        part(
            "new",
            "Встанет на участок",
            [f"{group}: {plural(k, *_THINGS)}" for group, k in groups.items()],
        )
    else:
        part("new", "Новые предметы", [f"{_group(n['edit']['place'])}: {n['name']}" for n in own])
    part(
        "changed",
        "Изменилось",
        [
            f"{_group(c['place'])}: {c['name']}. {' '.join(c['lines'])}"
            for c in plot.get("changes", [])
        ],
    )
    part("names", "Новые названия и группы", base_return._names_text(plot.get("names", [])))
    part(
        "missing",
        "Чего в новом файле нет",
        [f"{_group(m['place'])}: {m['name']}" for m in _gone(plot)],
    )
    part("setting", "Обстановка из файла: на участок только по вашему слову", setting)
    part("left_out", "Не берётся на участок, как и раньше", own_says["left_out"])
    return out


def choices(record: dict[str, Any]) -> dict[str, Any]:
    plot = record.get("plot") or {}
    return {"windows": False, "new": _new(plot)[1], "missing": len(_gone(plot))}


def writes_anything(record: dict[str, Any]) -> bool:
    """Whether writing the return in changes the plot or the object's quantities."""
    plot = record.get("plot") or {}
    zone = any(m["place"] == ZONES for m in plot.get("missing", []))
    plot_changes = plot.get("changes") or plot.get("names") or _new(plot)[0] or zone
    return bool(plot_changes or record["object"]["takeoff_differs"])


def _load(repo_root: Path, number: int) -> dict[str, Any]:
    try:
        record = base_return.load(repo_root, number)
    except base_return.BaseReturnError as exc:
        raise PlotObjectError(str(exc)) from exc
    if not record.get("object"):
        raise PlotObjectError("Это не возврат объекта участка.")
    return record


def apply(
    repo_root: Path, freecad_cmd: Path, blender_cmd: Path, number: int, by: str, *,
    take: list[str] | None = None, remove_missing: bool = False,
    progress_cb: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:  # fmt: skip
    """Write an object's return into the plot and keep its file as the one that stands.

    The object's own things come in whole and its zone goes; of the setting only what was
    named (`take`), the rest is remembered as left out; what the new file lacks goes only
    with `remove_missing`. The base model is locked: call this only on the word of the one
    who leads the object.
    """
    record = _load(repo_root, number)
    if record.get("applied"):
        raise PlotObjectError(f"Возврат {number} уже внесён.")
    if any(change["table"] for change in record["changes"]):
        raise PlotObjectError("Файл объекта меняет старый дом: так объект не вносится.")
    plot = record.get("plot") or {}
    own, setting = _new(plot)
    if unknown := set(take or []) - set(setting):
        raise PlotObjectError(f"В обстановке файла нет: {', '.join(sorted(unknown))}.")
    names = list(
        dict.fromkeys([n["name"] for n in own] + [n for n in setting if n in (take or [])])
    )
    zones = [base_return._label(m) for m in plot.get("missing", []) if m["place"] == ZONES]
    remove: list[str] | None = [] if remove_missing and _gone(plot) else (zones or None)
    try:
        if base_return.plot_edits(plot, names, remove):
            result = base_return.apply(
                repo_root, freecad_cmd, blender_cmd, "", number, by,
                take=names, remove=remove, progress_cb=progress_cb,
            )  # fmt: skip
        else:  # the same bodies under new materials: the quantities change, the plot does not
            if not record["object"]["takeoff_differs"]:
                raise PlotObjectError("Вносить нечего: файл ничего не меняет.")
            record["applied"] = {
                "at": datetime.now(UTC).isoformat(timespec="seconds"),
                "by": by,
                "rows": [],
                "plot_edits": 0,
                "base_sha256": record["base_sha256"],
            }
            base_return._store(repo_root, record)
            result = {"packages_rebuilt": []}
    except base_return.BaseReturnError as exc:
        raise PlotObjectError(str(exc)) from exc
    name = record["object"]["name"]
    earlier = _json(folder(repo_root, name) / object_takeoff.RECORD)
    before = object_plan.of(earlier, name, repo_root) if earlier else None
    _keep(repo_root, record, by, [n for n in setting if n not in (take or [])])
    index(repo_root, resolve_freecad_python(freecad_cmd))  # read the new file of the plot now
    # the sections that lie over the object follow its new walls
    return {**result, "points_off": section_return.follow(repo_root, name, before)}


def _keep(repo_root: Path, record: dict[str, Any], by: str, left: list[str]) -> None:
    """The returned file and what was made from it become the object's own."""
    own = record["object"]
    name = own["name"]
    was = kept(repo_root, name) or {}
    home = folder(repo_root, name)
    home.mkdir(parents=True, exist_ok=True)
    source = repo_root / base_return.RETURNS / str(record["number"]) / OWN
    for file in (own["file"], *own["made"], object_takeoff.RECORD):
        shutil.copyfile(source / file, home / file)
    now = datetime.now(UTC).isoformat(timespec="seconds")
    remember(
        repo_root, name, own["file"], own["made"], by=by, at=now, number=record["number"],
        since=was.get("since") or now,
        left_out=sorted({*was.get("left_out", []), *left}),
    )  # fmt: skip


def remember(
    repo_root: Path, name: str, file: str, made: list[str], *, by: str, at: str, number: int,
    since: str, left_out: list[str],
) -> dict[str, Any]:  # fmt: skip
    """Write down the file an object stands by; also how an object laid in by hand is named."""
    state = {
        "name": name, "file": file, "made": made, "by": by, "at": at, "return": number,
        "since": since, "left_out": left_out,
    }  # fmt: skip
    path = folder(repo_root, name) / RECORD
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    return state


def dismiss(repo_root: Path, number: int, by: str) -> dict[str, Any]:
    _load(repo_root, number)
    try:
        return base_return.dismiss(repo_root, number, by)
    except base_return.BaseReturnError as exc:
        raise PlotObjectError(str(exc)) from exc
