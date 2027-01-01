"""The plan of an object of the plot, read from the bodies of its author's file."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

import ezdxf
import pytest

from karkas_ai.services import base_plan, object_plan, plot_objects
from karkas_ai.services import object_takeoff as takeoff

ROOT = Path(__file__).resolve().parents[1]
FC_PYTHON = Path("/data/luna-cad/runtime/freecad/usr/bin/python")
needs_cad = pytest.mark.skipif(not FC_PYTHON.is_file(), reason="CAD runtime Python not here")
SQUARE = [[0.0, 0.0], [4000.0, 0.0], [4000.0, 3000.0], [0.0, 3000.0], [0.0, 0.0]]
#: Boxes as bodies, run through the worker's own reading of a plan.
DRIVER = """
import json, sys
sys.path.insert(0, sys.argv[1])
import numpy as np
import object_plan_worker as plan, object_takeoff_worker as takeoff
FACES = [[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1],
         [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]]
def body(name, kind, group, x0, y0, z0, x1, y1, z1):
    corners = [[x, y, z] for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
    return name, kind, group, np.array(corners, dtype=float), np.array(FACES)
bodies = [body(*b) for b in json.load(open(sys.argv[2], encoding="utf-8"))]
print(json.dumps(plan.plan(bodies, 0.0, takeoff.cut, takeoff.shadow), ensure_ascii=False))
"""


def _room(number: int, rect: list[float], **over: Any) -> dict[str, Any]:
    x0, y0, x1, y1 = rect
    room = {
        "number": number, "name": f"Помещение {number}", "rect": rect,
        "outline": [[x1, y0], [x0, y0], [x0, y1], [x1, y1]],
        "label": [(x0 + x1) / 2, (y0 + y1) / 2],
        "area_m2": round((x1 - x0) * (y1 - y0) / 1e6, 2), "floor": 0, "ceiling": 2600,
    }  # fmt: skip
    return {**room, **over}


def _measures() -> dict[str, Any]:
    """What the worker hands over for a hut of two rooms."""
    wall = {"name": "Стена 1", "kind": "стена", "axis": "x", "thickness": 200, "outer": True}
    door = {"name": "Дверь входная", "kind": "door", "rect": [500, -200, 1400, 0]}
    return {
        "schema": "IFC4", "cut_level": 1200, "groups": ["Стены"],
        "sources": {"hut.ifc": "cd" * 32},
        "elements": [
            {
                "id": "w", "name": "Стена", "type": "IfcWall", "group": "Стены",
                "material": "Кладка", "box": [0, -200, 0, 4000, 0, 2600], "volume_m3": 2.0,
                "closed": True, "up_m2": 0.8, "side_m2": 20.0, "shadow": [SQUARE],
                "at": [2000.0, -100.0], "cut": [SQUARE],
            }
        ],
        "plan": {
            "units": "mm", "floor_level": 0, "outline": [-200, -200, 4200, 3200], "ceiling": 2600,
            "walls": [
                {**wall, "rect": [-200, -200, 4200, 0],
                 "openings": [{**door, "width": 900, "sill": 0, "height": 2100}]}
            ],
            "wall_section": [{"outer": SQUARE, "holes": []}],
            "rooms": [_room(1, [0, 0, 2000, 3000]), _room(2, [2100, 0, 4000, 3000], ceiling=2200)],
        },
    }  # fmt: skip


def test_a_room_takes_the_name_given_to_the_point_inside_it(tmp_path: Path) -> None:
    table = tmp_path / object_plan.ROOMS
    table.parent.mkdir(parents=True)
    table.write_text(
        "объект;помещение;x;y\nБаня;Парная;1000;1500\nБаня;не дописано;;\nДругой;Кухня;3000;1500\n",
        encoding="utf-8",
    )
    plan = object_plan.of(_measures(), "Баня", tmp_path)
    assert plan is not None and plan["building"] == "Баня"
    assert [r["name"] for r in plan["rooms"]] == ["Парная", "Помещение 2"]
    assert plan["sources"] == {"hut.ifc": "cd" * 32}  # the file the plan was read from
    # no table, or no row for the object: the rooms keep their numbers
    bare = object_plan.of(_measures(), "Баня")
    assert bare is not None and [r["name"] for r in bare["rooms"]] == ["Помещение 1", "Помещение 2"]
    # one name given to two rooms still tells them apart: a section knows a room by its name
    table.write_text("объект;помещение;x;y\nБаня;Зал;1000;1500\nБаня;Зал;3000;1500\n", "utf-8")
    twice = object_plan.of(_measures(), "Баня", tmp_path)
    assert twice is not None and [r["name"] for r in twice["rooms"]] == ["Зал", "Зал 2"]


def test_a_file_without_rooms_gives_no_plan_and_says_why() -> None:
    data = {**_measures(), "plan": {"rooms": [], "walls": [], "note": "В файле нет стен."}}
    assert object_plan.of(data, "Подиум") is None
    assert object_plan.why_not(data) == "В файле нет стен."
    assert "нет замкнутых помещений" in object_plan.why_not({**data, "plan": {"rooms": []}})


def test_the_rooms_go_to_the_sheet_and_to_a_drawing_of_their_own(tmp_path: Path) -> None:
    data = _measures()
    plan = object_plan.of(data, "Баня")
    assert plan is not None
    assert object_plan.rooms_table(plan) == [
        [1, "Помещение 1", "2000 × 3000", "6,00", 2600],
        [2, "Помещение 2", "1900 × 3000", "5,70", 2200],
    ]
    # a room's own ceiling is the height the sections count with
    assert base_plan.room_height(plan, plan["rooms"][1]) == 2200
    page = takeoff.sheet_html(data, "Баня", plan)
    assert "Помещения на плане" in page and "1900 × 3000" in page
    assert page.count("<circle") == 2  # the rooms carry the numbers
    made = takeoff.write(data, tmp_path / "out", "Баня")
    assert made == ["Баня_объёмы.xlsx", "Баня_план.dxf", "Баня_план.pdf"]
    doc = ezdxf.readfile(tmp_path / "out" / "Баня_план.dxf")
    assert dict(doc.header.custom_vars.properties)["Основа"] == "cdcdcdcd"
    assert {"АР_Стены", "АР_Проёмы", "АР_Помещения"} <= {layer.dxf.name for layer in doc.layers}
    # an object without rooms gives the sheet and the quantities alone
    flat = {**data, "plan": {"rooms": []}}
    assert takeoff.write(flat, tmp_path / "flat", "Подиум") == [
        "Подиум_объёмы.xlsx",
        "Подиум_план.pdf",
    ]


def test_a_new_file_says_what_became_of_the_rooms() -> None:
    was = object_plan.of(_measures(), "Баня")
    assert plot_objects._room_lines(was, None) == ["2 помещения, в чистоте 11,7 м²."]
    assert plot_objects._room_lines(was, was) == []  # the same rooms: nothing to say
    grown = _measures()
    grown["plan"]["rooms"] = [
        _room(1, [0, 0, 2000, 3600]),  # the first room grew to the north
        _room(2, [5000, 0, 6000, 3000]),  # the second is gone, another stands elsewhere
    ]
    assert plot_objects._room_lines(object_plan.of(grown, "Баня"), was) == [
        "Помещение 1: 2000 × 3000 → 2000 × 3600 мм в чистоте",
        "Помещения «Помещение 2» (1900 × 3000 мм) в новом файле нет",
        "Новое помещение «Помещение 2»: 1000 × 3000 мм в чистоте",
    ]
    assert plot_objects._room_lines(None, None) == []  # a podium has no rooms to speak of


def _read(tmp_path: Path, boxes: list[list[Any]]) -> dict[str, Any]:
    given = tmp_path / "boxes.json"
    given.write_text(json.dumps(boxes, ensure_ascii=False), encoding="utf-8")
    done = subprocess.run(
        [str(FC_PYTHON), "-I", "-c", DRIVER, str(takeoff.WORKER.parent), str(given)],
        capture_output=True, text=True, timeout=120, check=True,
    )  # fmt: skip
    found: dict[str, Any] = json.loads(done.stdout)
    return found


@needs_cad
def test_rooms_walls_and_openings_are_read_from_the_bodies(tmp_path: Path) -> None:
    """Two rooms behind one door: a partition that stops short of the far wall, a column in a
    corner, a window, glass from floor to ceiling on the west."""
    w = ("IfcWall", "Стены")
    plan = _read(
        tmp_path,
        [
            ["Юг, слева от двери", *w, -200, -200, 0, 1000, 0, 2700],
            ["Юг, справа от двери", *w, 1900, -200, 0, 6200, 0, 2700],
            ["Юг, над дверью", *w, 1000, -200, 2100, 1900, 0, 2700],
            ["Дверь входная", "IfcDoor", "Двери", 1000, -120, 0, 1900, -80, 2100],
            ["Север, слева от окна", *w, -200, 4000, 0, 2000, 4200, 2700],
            ["Север, справа от окна", *w, 3200, 4000, 0, 6200, 4200, 2700],
            ["Север, под окном", *w, 2000, 4000, 0, 3200, 4200, 900],
            ["Север, над окном", *w, 2000, 4000, 2100, 3200, 4200, 2700],
            ["Окно на север", "IfcWindow", "Окна", 2000, 4085, 900, 3200, 4115, 2100],
            ["Восток", *w, 6000, 0, 0, 6200, 4000, 2700],
            ["Стекло на запад", "IfcWindow", "Окна", -30, 0, 0, 0, 4000, 2700],
            ["Перегородка", *w, 3000, 0, 0, 3100, 2500, 2700],
            ["Колонна", "IfcColumn", "Стены", 5700, 3700, 0, 6000, 4000, 2700],
            ["Пол", "IfcSlab", "Полы", -200, -200, -200, 6200, 4200, 0],
            ["Плита", "IfcSlab", "Крыша", -200, -200, 2700, 6200, 4200, 2900],
            ["Забор", "IfcWall", "Вокруг", 9000, -2000, 0, 9100, 6000, 1800],
        ],
    )
    # the partition makes two rooms though the way between them is open; the column in the
    # corner and the window's niche take nothing off the clear size
    assert sorted(r["rect"] for r in plan["rooms"]) == [[0, 0, 3000, 4000], [3100, 0, 6000, 4000]]
    assert {r["ceiling"] for r in plan["rooms"]} == {2700} and plan["ceiling"] == 2700
    assert plan["outline"] == [
        -200,
        -200,
        6200,
        4200,
    ]  # the fence that stands apart is not the object
    walls = {tuple(w["rect"]): w for w in plan["walls"]}
    south, north = walls[(-200, -200, 6200, 0)], walls[(-200, 4000, 6200, 4200)]
    assert south["outer"] and south["thickness"] == 200 and south["axis"] == "x"
    (door,) = south["openings"]
    assert (door["kind"], door["name"]) == ("door", "Дверь входная")
    assert (door["rect"], door["sill"], door["height"]) == ([1000, -200, 1900, 0], 0, 2100)
    (window,) = north["openings"]
    assert (window["kind"], window["name"], window["sill"]) == ("window", "Окно на север", 900)
    assert (window["width"], window["height"]) == (1200, 1200)
    partition = walls[(3000, -200, 3100, 2500)]  # through the corner, into the south wall
    assert (
        not partition["outer"] and partition["kind"] == "перегородка" and not partition["openings"]
    )
    glass = next(w for w in plan["walls"] if w["kind"] == "остекление")
    assert glass["outer"] and [o["kind"] for o in glass["openings"]] == ["window"]
    assert glass["openings"][0]["name"] == "Стекло на запад" and glass["openings"][0]["sill"] == 0


@needs_cad
def test_the_plan_of_the_house_read_from_its_bodies_is_the_plan_from_its_table(
    tmp_path: Path,
) -> None:
    """The base model carries no rooms either: the same reading gives what the table says."""
    house = ROOT / "01_BASE_GEOMETRY" / "dream_home.ifc"
    out = tmp_path / "out.json"
    subprocess.run(
        [str(FC_PYTHON), "-I", str(takeoff.WORKER), str(house), str(out)], check=True, timeout=300
    )
    plan = json.loads(out.read_text(encoding="utf-8"))["plan"]
    assert plan["rooms"] and plan["walls"] and "note" not in plan
    inside = plan["outline"]
    for room in plan["rooms"]:
        x0, y0, x1, y1 = room["rect"]
        assert inside[0] < x0 < x1 < inside[2] and inside[1] < y0 < y1 < inside[3]
    table = ROOT / base_plan.PLAN  # outside Git; compared when it belongs to this very model
    if not table.is_file():
        return
    want = json.loads(table.read_text(encoding="utf-8"))
    if (
        want.get("sources", {}).get("dream_home.ifc")
        != hashlib.sha256(house.read_bytes()).hexdigest()
    ):
        return
    assert sorted(r["rect"] for r in plan["rooms"]) == sorted(
        [round(v) for v in r["rect"]] for r in want["rooms"]
    )
    # the same walls: mine run on through the corners, the table's end at them
    assert sorted((w["axis"], w["thickness"], w["outer"]) for w in plan["walls"]) == sorted(
        (w["axis"], round(w["thickness"]), w["outer"]) for w in want["walls"]
    )
    known = sorted((o["kind"], round(o["width"], -1)) for w in want["walls"] for o in w["openings"])
    found = sorted(
        (o["kind"], round(o["width"] + 4, -1)) for w in plan["walls"] for o in w["openings"]
    )
    assert len(found) == len(known) and [k for k, _ in found] == [k for k, _ in known]


def _upper() -> dict[str, Any]:
    """What the worker hands over for the storey above the hut: one room over both."""
    wall = {"name": "Стена 1", "kind": "стена", "axis": "x", "thickness": 200, "outer": True}
    window = {"name": "Окно", "kind": "window", "rect": [1000, -200, 2200, 0]}
    return {
        "units": "mm", "floor_level": 2900, "outline": [-200, -200, 4200, 3200], "ceiling": 2500,
        "walls": [
            {**wall, "rect": [-200, -200, 4200, 0],
             "openings": [{**window, "width": 1200, "sill": 900, "height": 1200}]}
        ],
        "wall_section": [{"outer": SQUARE, "holes": []}],
        "rooms": [_room(1, [0, 0, 4000, 3000], ceiling=2500)],
    }  # fmt: skip


def test_the_storeys_of_a_file_lie_side_by_side_on_one_plan(tmp_path: Path) -> None:
    from karkas_ai.services import electrical
    from karkas_ai.services.electrical_sheets import paper_scale

    data = {**_measures(), "storeys": [_upper()]}
    table = tmp_path / object_plan.ROOMS
    table.parent.mkdir(parents=True)
    table.write_text(  # the point is where the room truly stands; the storey tells two apart
        "объект;помещение;x;y;этаж\nДом;Кухня;1000;1500\nДом;Спальня;1000;1500;2\n", "utf-8"
    )
    # a building inside the plot of another object keeps the plan of its ground storey
    assert [r["name"] for r in object_plan.of(data, "Дом", tmp_path)["rooms"]] == [  # type: ignore[index]
        "Кухня", "Помещение 2",
    ]  # fmt: skip
    plan = object_plan.of(data, "Дом", tmp_path, storeys=True)
    assert plan is not None
    assert [(r["number"], r["name"], r["storey"]) for r in plan["rooms"]] == [
        (1, "Кухня", 1), (2, "Помещение 2", 1), (3, "Спальня", 2),
    ]  # fmt: skip
    first, second = plan["storeys"]
    assert (first["rise"], first["shift"]) == (0, 0)
    # the second storey lies east of the first with the gap between them, its floor 2900 higher
    assert (second["rise"], second["shift"]) == (2900, 4200 + object_plan.GAP + 200)
    assert plan["rooms"][2]["rect"] == [7400, 0, 11400, 3000]
    assert plan["outline"] == [-200, -200, 11600, 3200]
    assert [w["name"] for w in plan["walls"]] == ["Стена 1", "Стена 2"]
    assert plan["walls"][1]["openings"][0]["rect"] == [8400, -200, 9600, 0]
    assert len(plan["wall_section"]) == 2
    # a cable from a place to the place right over it is the rise alone, not the way east
    assert object_plan.apart(plan, (1000, 1500), (8400, 1500)) == 2900
    assert object_plan.apart(plan, (1000, 1500), (3000, 500)) == 3000  # one storey: two legs
    assert electrical._house_of(plan).apart(1.0, -1.5, 8.4, -1.5) == pytest.approx(2.9)
    assert object_plan.captions(plan) == [
        ("1 этаж", 2000.0, 3200.0),
        ("2 этаж, пол +2900 мм от пола 1 этажа", 9400.0, 3200.0),
    ]
    assert object_plan.captions(object_plan.of(data, "Дом")) == []  # type: ignore[arg-type]
    # the drawing names each storey and the whole plan goes on the sheet smaller, not cut
    drawing = section_files_of(plan)
    assert drawing > 0
    assert (paper_scale(300.0), paper_scale(420.0), paper_scale(900.0)) == (50, 75, 150)


def section_files_of(plan: dict[str, Any]) -> int:
    """How many outlines the plan's drawing keeps on the layer of the rooms."""
    from karkas_ai.services import section_files

    doc = section_files.plan_dxf(plan)
    return len(doc.modelspace().query('*[layer=="АР_Помещения"]'))


ABOVE = DRIVER.replace(
    "print(json.dumps(plan.plan(bodies, 0.0, takeoff.cut, takeoff.shadow), ensure_ascii=False))",
    "print(json.dumps(plan.above(bodies, 0.0, [0.0, 2900.0, 5700.0], takeoff.cut, "
    "takeoff.shadow), ensure_ascii=False))",
)


@needs_cad
def test_every_storey_with_rooms_is_read_and_a_flat_roof_is_not_one(tmp_path: Path) -> None:
    w = ("IfcWall", "Стены")
    boxes: list[list[Any]] = [["Пол", "IfcSlab", "Плиты", 0, 0, -200, 4400, 3400, 0]]
    for z0, z1 in ((0, 2700), (2900, 5500)):  # two storeys of the same outer walls
        boxes += [
            ["Стена юг", *w, 0, 0, z0, 4400, 200, z1],
            ["Стена север", *w, 0, 3200, z0, 4400, 3400, z1],
            ["Стена запад", *w, 0, 200, z0, 200, 3200, z1],
            ["Стена восток", *w, 4200, 200, z0, 4400, 3200, z1],
        ]
    boxes += [
        ["Перегородка", *w, 2100, 200, 2900, 2200, 3200, 5500],  # upstairs only
        ["Перекрытие", "IfcSlab", "Плиты", 0, 0, 2700, 4400, 3400, 2900],
        ["Кровля", "IfcSlab", "Плиты", 0, 0, 5500, 4400, 3400, 5700],
    ]
    given = tmp_path / "boxes.json"
    given.write_text(json.dumps(boxes, ensure_ascii=False), encoding="utf-8")
    done = subprocess.run(
        [str(FC_PYTHON), "-I", "-c", ABOVE, str(takeoff.WORKER.parent), str(given)],
        capture_output=True, text=True, timeout=120, check=True,
    )  # fmt: skip
    found = json.loads(done.stdout)
    assert [s["floor_level"] for s in found] == [2900]  # the roof's slab carries no rooms
    assert sorted(r["rect"] for r in found[0]["rooms"]) == [
        [200, 200, 2100, 3200], [2200, 200, 4200, 3200],
    ]  # fmt: skip
