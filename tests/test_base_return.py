"""A base file returned from a person's editor: what changed, in words and in table rows."""

from __future__ import annotations

import copy
import hashlib
import re
import shutil
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.config import Settings
from karkas_ai.services import base_export, base_plan, base_return
from tests.test_furnish_photos import GUEST_TOKEN, TOKENS
from tests.test_proposals import FOREMAN_TOKEN

REPO = Path(__file__).resolve().parents[1]
CAD_PYTHON = Path("/data/luna-cad/runtime/freecad/usr/bin/python")
needs_cad = pytest.mark.skipif(not CAD_PYTHON.is_file(), reason="needs the CAD runtime Python")

TABLE = {
    "W1": {"тип": "несущая", "координата": "0"},
    "P1": {"тип": "перегородка ГКЛ", "координата": "4060"},
    "P1_Opening_01": {
        "привязка": "1000", "ширина": "900", "высота": "2100", "низ": "0", "элемент": "D1",
    },
    "W1_Opening_01": {
        "привязка": "500", "ширина": "800", "высота": "2400", "низ": "0", "элемент": "D2",
    },
}  # fmt: skip
PLAN = {
    "rooms": [
        {"number": 1, "name": "Детская", "rect": [400, 400, 5000, 4000], "area_m2": 16.56},
        {"number": 2, "name": "Холл", "rect": [400, 4120, 5000, 6000], "area_m2": 8.65},
    ]
}


def _base() -> dict[str, Any]:
    """Two rooms: an outer wall with a door over a footing, a partition with a door, a floor."""
    return {
        "schema": "IFC4",
        "program": "",
        "elements": [
            {
                "cls": "IfcWall", "name": "W1", "box": [0, 0, 500, 5400, 400, 3500],
                "along": "x", "holes": [[900, 1700, 500, 2900]],
            },
            {
                "cls": "IfcWall", "name": "P1", "box": [400, 4000, 500, 5000, 4120, 3500],
                "along": "x", "holes": [[1400, 2300, 500, 2600]],
            },
            {"cls": "IfcDoor", "name": "D1", "box": [1400, 4040, 500, 2300, 4080, 2600]},
            {"cls": "IfcDoor", "name": "D2", "box": [900, 180, 500, 1700, 220, 2900]},
            {
                "cls": "IfcFooting", "name": "F1", "box": [-40, -40, -1000, 5440, 440, 500],
                "along": "x", "holes": [],
            },
            {
                "cls": "IfcSlab", "name": "S1", "box": [400, 400, 200, 5000, 6000, 500],
                "parts": [[400, 400, 200, 5000, 4000, 500], [400, 4120, 200, 5000, 6000, 500]],
            },
            {
                "cls": "IfcOpeningElement", "name": "P1_Opening_01",
                "box": [1400, 4000, 500, 2300, 4120, 2600],
            },
            {"cls": "IfcSpace", "name": "Space_01", "box": [400, 400, 500, 5000, 4000, 3200]},
            {"cls": "IfcBuildingStorey", "name": "E1"},
        ],
    }  # fmt: skip


def _returned(base: dict[str, Any]) -> dict[str, Any]:
    """The same house as an editor returns it: no opening and space volumes, its own extras."""
    out = copy.deepcopy(base)
    out["program"] = "SketchUp"
    out["elements"] = [
        e for e in out["elements"] if e["cls"] not in ("IfcOpeningElement", "IfcSpace")
    ]
    out["elements"].append(
        {"cls": "IfcBuildingElementProxy", "name": "Undefined", "box": [0, 0, 0, 10, 10, 10]}
    )
    return out


def _el(reading: dict[str, Any], name: str) -> dict[str, Any]:
    return next(e for e in reading["elements"] if e["name"] == name)


def _change(difference: dict[str, Any], name: str) -> dict[str, Any]:
    return next(c for c in difference["changes"] if c["name"] == name)


def test_a_file_returned_unchanged_has_no_changes_and_passes_the_checks() -> None:
    base = _base()
    difference = base_return.compare(base, _returned(base), TABLE, PLAN)
    assert difference["changes"] == [] and difference["missing"] == []
    assert all(c["ok"] for c in difference["checks"])
    # what an editor does not return, and what it adds, is said but is no change
    assert difference["derived_absent"] == {"openings": 1, "spaces": 1}
    assert difference["outside"] == [{"name": "Undefined", "count": 1}]
    assert "Отличий от основы нет" in base_return.text(difference)


def test_a_moved_partition_and_its_door_become_rows_of_the_table() -> None:
    base = _base()
    new = _returned(base)
    wall, door = _el(new, "P1"), _el(new, "D1")
    wall["box"][1] += 100  # the partition goes 100 mm north
    wall["box"][4] += 100
    door["box"][1] += 100
    door["box"][4] += 100
    door["box"][0] -= 200  # and its door 200 mm west, the hole with it
    door["box"][3] -= 200
    wall["holes"] = [[1200, 2100, 500, 2600]]
    difference = base_return.compare(base, new, TABLE, PLAN)
    moved = _change(difference, "P1")
    assert moved["title"] == "Перегородка P1 — Детская, Холл"
    assert moved["lines"] == ["Сдвиг на 100 мм к северу."]
    assert moved["table"] == [{"record": "P1", "field": "координата", "was": "4060", "now": "4160"}]
    opened = _change(difference, "D1")
    assert opened["title"] == "Дверь D1 — Детская, Холл"
    assert opened["lines"] == [
        "Сдвиг вдоль стены на 200 мм к западу.",
        "Отверстие в стене P1 перенесено туда же.",
    ]
    assert opened["table"] == [
        {"record": "P1_Opening_01", "field": "привязка", "was": "1000", "now": "800"}
    ]


def test_a_door_moved_without_its_hole_is_said() -> None:
    base = _base()
    new = _returned(base)
    door = _el(new, "D1")
    door["box"][0] += 1500
    door["box"][3] += 1500
    lines = _change(base_return.compare(base, new, TABLE, PLAN), "D1")["lines"]
    assert "В стене P1 под этим местом нет отверстия." in lines


def test_a_lowered_door_a_notch_under_it_and_a_lowered_floor() -> None:
    base = _base()
    new = _returned(base)
    door = _el(new, "D2")
    door["box"][2] -= 300  # the door goes 300 mm down, its size kept
    door["box"][5] -= 300
    _el(new, "W1")["holes"] = [[900, 1700, 500, 3000]]  # and the hole above it grows
    _el(new, "F1")["holes"] = [[900, 1700, 200, 500]]
    _el(new, "S1")["parts"][0] = [400, 400, -200, 5000, 4000, 100]
    difference = base_return.compare(base, new, TABLE, PLAN)
    lowered = _change(difference, "D2")
    assert lowered["lines"][0] == "Низ ниже на 300 мм."
    assert "свободное отверстие 800 × 400 мм" in lowered["lines"][1]
    assert lowered["table"] == [
        {"record": "W1_Opening_01", "field": "низ", "was": "0", "now": "-300"}
    ]
    assert "низ 2100 мм от пола" in lowered["needs"][0]
    notch = _change(difference, "F1")
    assert notch["lines"][0] == "Вырез 800 × 300 мм сверху под D2."
    assert "сделает его сама" in notch["lines"][1]
    assert notch["table"] == [] and notch["needs"] == []
    floor = _change(difference, "S1")
    assert floor["lines"] == [
        "Пол в помещении «Детская»: верх ниже на 400 мм, толщина была 300 мм, стала 300 мм."
    ]
    assert floor["needs"] == [] and floor["table"] == [
        {"record": "EH_E1_Space_01", "field": "уровень пола", "was": "0", "now": "-400"}
    ]
    # the free hole above the door is offered as a window of its own, written only on a yes
    offered = {r["field"]: r["now"] for r in lowered["new_opening"]}
    assert offered == {
        "привязка": "500", "ширина": "800", "высота": "400", "низ": "2100",
        "заполнение": "окно", "элемент": "W1_Window_01",
    }  # fmt: skip
    assert {r["record"] for r in lowered["new_opening"]} == {"W1_Opening_02"}


def test_plain_names_are_read_back_as_the_base_s_own() -> None:
    base = {
        "elements": [
            {"cls": "IfcWall", "name": "EH_E1_Wall_04", "gid": "a", "box": [0, 0, 0, 9, 1, 3]},
            {"cls": "IfcDoor", "name": "EH_E1_Door_03", "gid": "b", "box": [1, 0, 0, 2, 1, 2]},
            {"cls": "IfcSlab", "name": "EH_E1_Slab_01", "gid": "c", "box": [0, 0, 0, 9, 9, 1]},
        ]
    }
    returned = {
        "elements": [
            # renamed by the person, known by its id; the id lost, known by the name
            {"cls": "IfcWall", "name": "моя стена", "gid": "a", "box": [0, 0, 0, 9, 1, 3]},
            {"cls": "IfcDoor", "name": "Дверь 03 · Котельная — улица", "box": [1, 0, 0, 2, 1, 2]},
            # the floor comes in pieces, one lowered
            {"cls": "IfcSlab", "name": "Пол 01 · Кухня", "gid": "x", "box": [0, 0, 0, 4, 9, 1]},
            {"cls": "IfcSlab", "name": "Пол 02 · Холл", "gid": "y", "box": [5, 0, -2, 9, 9, 0]},
            # a copy of the wall is not the wall
            {"cls": "IfcWall", "name": "EH_E1_Wall_04 №2", "gid": "a", "box": [0, 5, 0, 9, 6, 3]},
        ]
    }  # fmt: skip
    read = {e["name"]: e for e in base_return._as_base(returned, base)["elements"]}
    assert set(read) == {
        "EH_E1_Wall_04", "EH_E1_Door_03", "EH_E1_Slab_01", "EH_E1_Wall_04 №2",
    }  # fmt: skip
    assert read["EH_E1_Slab_01"]["box"] == [0, 0, -2, 9, 9, 1]
    assert len(read["EH_E1_Slab_01"]["parts"]) == 2


def test_an_element_is_called_as_in_the_file_the_person_has() -> None:
    names = ["EH_E1_Door_03", "EH_R_Wall_02", "EH_E1_Slab_02", "EH_E1_Slab_01", "P1"]
    assert [base_return.said(n) for n in names] == [
        "Дверь 03", "Стенка под кровлей 02", "Перекрытие", "Пол", "P1",
    ]  # fmt: skip


def test_rows_go_into_the_table_beside_their_kin(tmp_path: Path) -> None:
    path = tmp_path / "eh_table.csv"
    path.write_text(
        "запись;поле;значение;статус;источник;примечание\n"
        "W1;координата;0;обмер;LiDAR;от угла\n\n"
        "W1_Opening_01;низ;0;обмер;LiDAR;\n\n"
        "W2;координата;900;обмер;LiDAR;\n",
        "utf-8",
    )
    base_return._rewrite(
        path,
        [
            {"record": "W1", "field": "координата", "was": "0", "now": "50"},
            {"record": "W1_Opening_02", "field": "низ", "was": "", "now": "2100"},
            {"record": "EH_E1_Space_06", "field": "уровень пола", "was": "0", "now": "-400"},
        ],
        "возврат 1",
    )
    assert path.read_text("utf-8").splitlines()[1:] == [
        "W1;координата;50;решение;возврат 1;было 0", "",
        "W1_Opening_01;низ;0;обмер;LiDAR;", "",
        "W1_Opening_02;низ;2100;решение;возврат 1;", "",
        "W2;координата;900;обмер;LiDAR;", "",
        "EH_E1_Space_06;уровень пола;-400;решение;возврат 1;",
    ]  # fmt: skip


def test_a_return_is_applied_once_and_only_to_the_base_it_was_compared_with(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = tmp_path / base_return.BASE
    base.parent.mkdir(parents=True)
    base.write_text("ISO-10303-21; 1", "utf-8")
    table = tmp_path / base_return.TABLE
    table.parent.mkdir(parents=True)
    table.write_text(
        "запись;поле;значение;статус;источник;примечание\nP1;координата;1;;;\n", "utf-8"
    )
    row = {"record": "P1", "field": "координата", "was": "1", "now": "2"}
    record = {
        "number": 1, "file": "дом.ifc", "at": "2026-12-23T08:00:00+00:00",
        "base_sha256": hashlib.sha256(base.read_bytes()).hexdigest(),
        "changes": [{"table": [row], "new_opening": []}],
    }  # fmt: skip
    folder = tmp_path / base_return.RETURNS / "1"
    folder.mkdir(parents=True)
    base_return._store(tmp_path, record)

    def rebuild(**kw: Any) -> dict[str, Any]:
        kw["before_rebuild"]()
        base.write_text("ISO-10303-21; 2", "utf-8")
        return {"packages_rebuilt": []}

    monkeypatch.setattr(base_return, "refresh_eh_derived_artifacts", rebuild)
    args = (tmp_path, Path("fc"), Path("bl"), "http://localhost", 1, "ГИП")
    base_return.apply(*args)
    assert "P1;координата;2;решение;" in table.read_text("utf-8")
    assert base_return.load(tmp_path, 1)["applied"]["rows"] == [row]
    with pytest.raises(base_return.BaseReturnError, match="уже внесён"):
        base_return.apply(*args)
    base_return._store(tmp_path, record)  # not applied, and the base is another one by now
    with pytest.raises(base_return.BaseReturnError, match="Основа с тех пор изменилась"):
        base_return.apply(*args)


def _thing(name: str, gid: str, *box: int, step: int = 0, **more: Any) -> dict[str, Any]:
    size = [box[i + 3] - box[i] for i in range(3)]
    return {
        "cls": "IfcBuildingElementProxy", "name": name, "gid": gid, "box": list(box),
        "step": step, "whole": 0, "tag": f"ST_{gid}", "place": "Двор · Сад",
        "area": 2 * (size[0] * size[1] + size[1] * size[2] + size[0] * size[2]) / 1e6,
        "middle": [(box[i] + box[i + 3]) / 2 for i in range(3)],
        "colours": [[0.5, 0.5, 0.5, 0.0]], **more,
    }  # fmt: skip


def test_the_plot_around_the_house_is_compared_object_by_object() -> None:
    base = {
        "elements": [
            {"cls": "IfcWall", "name": "EH_E1_Wall_01", "gid": "h", "box": [0] * 6},
            {"cls": "IfcSlab", "name": "EH_E1_Slab_01", "gid": "fs", "box": [0] * 6},
        ]
    }
    wall = _thing("Стена 01 · наружная, юг", "h", 0, 0, 0, 1, 1, 1, step=1)
    floor = _thing("Пол 01 · Кухня", "f", 0, 0, 0, 1, 1, 1, step=2, tag="EH_E1_Slab_01/01")
    given = {
        "elements": [
            wall, floor,
            _thing("Дерево 01", "t1", 0, 0, 0, 100, 100, 300),
            _thing("Бассейн", "p", 0, 0, 0, 3500, 7000, 100),
            _thing("Скамья", "s", 0, 0, 0, 50, 50, 50),
            _thing("Балка", "b", 0, 0, 0, 10, 10, 10),
            _thing("Столб", "c", 0, 0, 0, 200, 200, 2000),
            _thing("Стол", "d", 0, 0, 0, 900, 900, 700),
        ]
    }  # fmt: skip
    returned = {
        "elements": [
            wall, floor,
            _thing("Дерево 01", "t1", 5000, 0, 0, 5100, 100, 300, step=10),
            _thing("Дерево 01", "t1", 500, 0, 0, 600, 100, 300, step=11),  # the nearer: moved
            _thing("Бассейн", "new id", 0, 0, 0, 4000, 8000, 100, step=12),  # its id lost
            _thing("Балка", "b", 0, 0, 0, 10, 10, 10, step=13, colours=[[0.9, 0.1, 0.1, 0.0]]),
            _thing("Столб", "c", 0, 0, 0, 200, 200, 2000, step=14, area=1.5),  # a hole cut in it
            _thing("Стол", "d", 0, 0, 0, 900, 900, 700, step=15, colours=[[0.498, 0.5, 0.502, 0]]),
            {"cls": "IfcElementAssembly", "name": "Качели", "gid": "k", "step": 20, "whole": 0},
            _thing("Undefined", "u1", 0, 0, 0, 10, 10, 10, step=21, whole=20),
            _thing("Undefined", "u2", 90, 0, 0, 100, 10, 10, step=22, whole=20),
        ]
    }  # fmt: skip
    rest, stood, stands, new = base_return._split_plot(returned, base, given)
    assert [e["name"] for e in rest["elements"]] == [wall["name"], floor["name"], "Качели"]
    plot = base_return.compare_plot(stood, stands, new)
    assert plot["objects"] == 6
    assert [(c["name"], c["lines"][0], c["edit"]["do"]) for c in plot["changes"]] == [
        ("Дерево 01", "Сдвиг на 500 мм к востоку.", "replace"),
        ("Бассейн", "Габариты были 3500 × 7000 × 100 мм, стали 4000 × 8000 × 100 мм.", "replace"),
        ("Балка", "Цвет изменён.", "replace"),
        ("Столб", "Форма изменена, габариты прежние.", "replace"),
        ("Дерево 01", "Новый предмет: копия, середина в точке 5050 × 50 мм.", "add"),
    ]
    assert [c["edit"]["steps"] for c in plot["changes"]] == [[11], [12], [13], [14], [10]]
    assert [m["name"] for m in plot["missing"]] == ["Скамья"]
    # what a person drew of several bodies is one object, under its own name
    assert [(n["name"], n["size"], n["edit"]["steps"]) for n in plot["new"]] == [
        ("Качели", [100, 10, 10], [21, 22])
    ]
    # the unknown and the missing go into the base only as they were named
    assert len(base_return.plot_edits(plot, [], None)) == 5
    assert base_return.plot_edits(plot, ["Качели"], None)[-1]["name"] == "Качели"
    assert base_return.plot_edits(plot, [], [])[-1] == {"do": "remove", "tag": "ST_s"}
    assert base_return.plot_edits(plot, [], ["Двор · Сад: Скамья"])[-1]["do"] == "remove"
    with pytest.raises(base_return.BaseReturnError):
        base_return.plot_edits(plot, ["Colin"], None)
    with pytest.raises(base_return.BaseReturnError):
        base_return.plot_edits(plot, [], ["Бассейн"])
    # a file of the house alone says nothing of the plot
    empty = {"objects": 0, "changes": [], "names": [], "missing": [], "new": []}
    assert base_return.compare_plot(stood, [], []) == empty


def test_the_owners_names_and_groups_are_told_apart_from_the_numbers_of_the_export() -> None:
    given = [
        _thing(f"Куст {n:02d}", f"k{n}", n * 100, 0, 0, n * 100 + 50, 50, 50, steps=[n], step=n)
        for n in range(1, 4)
    ]
    file = [{**e, "whole": 90, "tag": ""} for e in given]
    file[0]["name"] = "Роза у крыльца"
    file[1]["name"] = "Куст#1"
    file[2] |= {"name": "Куст 07", "whole": 0}  # another number is not another name
    group = {"cls": "IfcElementAssembly", "name": "Цветник", "gid": "g", "step": 90, "whole": 0,
             "place": "Двор · Сад"}  # fmt: skip
    base: dict[str, Any] = {"elements": []}
    _, stood, stands, new = base_return._split_plot(
        {"elements": [*file, group]}, base, {"elements": given}
    )
    plot = base_return.compare_plot(stood, stands, new)
    assert plot["changes"] == [] and plot["missing"] == [] and plot["new"] == []
    assert [n["edit"] for n in plot["names"]] == [
        {"do": "name", "tag": "ST_k1", "name": "Роза у крыльца", "place": "Двор · Цветник"},
        {"do": "name", "tag": "ST_k2", "name": "", "place": "Двор · Цветник"},
    ]
    assert base_return._names_text(plot["names"]) == [
        "  Двор · Сад: Куст 01 → Роза у крыльца",
        "  группа Двор · Сад → Двор · Цветник: предметов 2",
    ]
    # a group that is not in the file at all is one line, not one per object
    assert base_return._missing_text(
        [{"name": e["name"], "place": e["place"]} for e in given], plot["groups"]
    ) == ["  Двор · Сад: нет всей группы, предметов 3."]


def test_the_portal_keeps_its_own_names_for_what_the_file_calls_otherwise(tmp_path: Path) -> None:
    # what SketchUp adds by itself is not a name
    said = [
        "Компонент#4 Открытый подиум",
        "Навес Навес",
        "Куст#2",
        "Group#12 Душ",
        "Стол на 6 мест",
    ]
    assert [base_return._bare(name) for name in said] == [
        "Открытый подиум", "Навес", "Куст", "Душ", "Стол на 6 мест"
    ]  # fmt: skip
    table = tmp_path / base_return.PLOT_NAMES
    table.parent.mkdir(parents=True)
    assert base_return.plot_names(tmp_path) == {}
    table.write_text(
        "в файле;название;группа\nОткрытый подиум;Лестничный подиум;Участок · Зоны\n"
        "Навес;Навес над въездом;\n;пусто;\n",
        encoding="utf-8",
    )
    names = base_return.plot_names(tmp_path)
    assert names == {
        "Открытый подиум": ("Лестничный подиум", "Участок · Зоны"),
        "Навес": ("Навес над въездом", ""),
    }
    # the base holds the portal's names; the owner's file comes with its own, ids lost
    given = [
        _thing("Лестничный подиум", "p", 0, 0, 0, 900, 900, 500, steps=[1], step=1),
        _thing("Навес над въездом", "n", 2000, 0, 0, 2500, 500, 300, steps=[2], step=2),
    ]
    for e in given:
        e["place"] = "Участок · Зоны"
    file = [
        _thing("Компонент#4 Открытый подиум", "x1", 0, 0, 0, 900, 900, 800, step=1),  # reshaped
        _thing("Навес Навес", "x2", 2000, 0, 0, 2500, 500, 300, step=2),
        _thing("Компонент#5 Мангал", "x3", 5000, 0, 0, 5500, 500, 300, step=3),
    ]
    for e in file:
        e |= {"whole": 0, "tag": "", "place": ""}
    returned = base_return._called({"elements": file}, names)
    _, stood, stands, new = base_return._split_plot(returned, {"elements": []}, {"elements": given})
    base_return._grouped([*stands, *new], names)
    plot = base_return.compare_plot(stood, stands, new)
    assert plot["names"] == [] and plot["missing"] == []  # nothing asks to be renamed back
    assert [(c["name"], c["lines"]) for c in plot["changes"]] == [
        ("Лестничный подиум", ["Габариты были 900 × 900 × 500 мм, стали 900 × 900 × 800 мм."])
    ]
    assert [n["edit"]["name"] for n in plot["new"]] == ["Мангал"]  # a new one comes in clean


def test_a_copy_taken_into_the_base_is_known_in_the_owners_own_file() -> None:
    """The base numbers the copy, the owner's file still has two objects of one name."""
    given = [
        _thing("Скамья 01", "s", 0, 0, 0, 50, 50, 50, steps=[1]),
        _thing("Скамья 02", "s2", 900, 0, 0, 950, 50, 50, steps=[2]),
    ]
    returned = [
        _thing("Скамья", "s", 0, 0, 0, 50, 50, 50, steps=[1]),
        _thing("Скамья", "s", 900, 0, 0, 950, 50, 50, steps=[2]),
    ]
    plot = base_return.compare_plot(given, returned, [])
    assert plot["changes"] == [] and plot["missing"] == [] and plot["objects"] == 2
    returned[1] = _thing("Скамья", "other", 1200, 0, 0, 1250, 50, 50, steps=[2])  # moved since
    plot = base_return.compare_plot(given, returned, [])
    assert [(c["name"], c["lines"]) for c in plot["changes"]] == [
        ("Скамья 02", ["Сдвиг на 300 мм к востоку."])
    ]


def test_a_part_of_another_building_named_as_a_part_of_the_house_is_not_the_houses() -> None:
    """A new house calls its roof «Кровля» as the old one does: it is a new thing of the plot."""
    base = {"elements": [{"cls": "IfcRoof", "name": "EH_Roof", "gid": "r", "box": [0] * 6}]}
    roof = _thing(
        "Кровля", "r", 0, 0, 0, 9, 9, 9, step=1, tag="EH_Roof", place="Старый дом · Крыша"
    )
    tree = _thing("Дерево 01", "t", 0, 0, 0, 1, 1, 3, step=2)
    other = _thing("Кровля", "n", 50, 0, 0, 59, 9, 9, step=3, place="Новый дом · Крыша")
    given = {"elements": [roof, tree]}
    rest, _, stands, new = base_return._split_plot({"elements": [roof, tree, other]}, base, given)
    assert [e["gid"] for e in rest["elements"]] == ["r"]
    assert [e["name"] for e in stands] == ["Дерево 01"]
    assert [(e["name"], e["place"]) for e in new] == [("Кровля", "Новый дом · Крыша")]
    # a file that lost the house's ids keeps the earlier reading: by name it is the house's
    lost = {**roof, "gid": "x"}
    rest, _, _, new = base_return._split_plot({"elements": [lost, tree, other]}, base, given)
    assert len(rest["elements"]) == 2 and new == []


def test_a_renamed_part_of_the_house_is_not_taken_for_its_new_namesake() -> None:
    """The boiler-room door of the old house renamed as the new house already calls its own."""
    base = {"elements": [{"cls": "IfcDoor", "name": "EH_Door_03", "gid": "d", "box": [0] * 6}]}
    door = _thing("Дверь 03", "d", 0, 0, 0, 1, 9, 9, step=1, tag="EH_Door_03", place="Старый дом")
    other = _thing("Дверь котельной", "n", 50, 0, 0, 51, 9, 9, step=2, place="Новый дом")
    given = {"elements": [door, other]}
    returned = {"elements": [{**door, "name": "Дверь котельной"}, other]}
    rest, _, stands, new = base_return._split_plot(returned, base, given)
    assert [(e["gid"], e["name"]) for e in rest["elements"]] == [("d", "Дверь 03")]
    assert [e["gid"] for e in stands] == ["n"] and new == []


def test_a_thing_given_out_in_two_bodies_and_returned_whole_did_not_change() -> None:
    """A table of wood on steel legs goes out as two bodies; its author's file has one table."""
    top = _thing("Стол, часть 1", "t", 0, 0, 710, 2400, 1000, 750, step=1, tag="ST_T")
    legs = _thing("Стол, часть 2", "l", 80, 80, 0, 2320, 920, 710, step=2, tag="ST_T/02")
    legs["colours"] = [[0.1, 0.1, 0.1, 0.0]]
    bench = _thing("Скамья", "b", 5000, 0, 0, 6000, 400, 450, step=3)
    area = top["area"] + legs["area"]
    middle = [
        (top["middle"][i] * top["area"] + legs["middle"][i] * legs["area"]) / area for i in range(3)
    ]
    table = _thing("Стол", "new", 0, 0, 0, 2400, 1000, 750, step=7, area=area, middle=middle)
    table["colours"] = [*top["colours"], *legs["colours"]]
    given = {"elements": [top, legs, bench]}
    file = {"elements": [table, bench]}
    _, stood, stands, new = base_return._split_plot(file, {"elements": []}, given)
    assert new == [] and len(stands) == 2
    plot = base_return.compare_plot(stood, stands, new)
    assert (plot["objects"], plot["changes"], plot["missing"], plot["names"]) == (2, [], [], [])
    # the reader measures the two bodies as one thing: where they touch, a face counts once
    touching = {"area": area - 0.0256, "middle": [1200.0, 500.0, 640.0]}
    measured = [{**table, **touching, "steps": [7]}, {**bench, "steps": [3]}]
    assert base_return.compare_plot([top, legs, bench], measured, [])["changes"] != []
    joined = [{**top, "joined": touching}, legs, bench]
    assert base_return.compare_plot(joined, measured, [])["changes"] == []
    # a copy with the code of its original is another thing, never its second body
    twin = _thing("Скамья", "b2", 7000, 0, 0, 8000, 400, 450, step=4, tag="ST_b")
    plot = base_return.compare_plot([top, legs, bench, twin], measured, [])
    assert [m["name"] for m in plot["missing"]] == ["Скамья"]
    # reshaped, it is one change of the whole thing, written over its whole element
    wider = [{**table, "box": [0, 0, 0, 2600, 1000, 750], "steps": [7]}, {**bench, "steps": [3]}]
    (change,) = base_return.compare_plot([top, legs, bench], wider, [])["changes"]
    assert change["name"] == "Стол" and change["edit"]["tag"] == "ST_T"
    # an editor returns the two bodies apart: each is compared with itself, as before
    apart = [{**e, "steps": [e["step"]]} for e in (top, legs, bench)]
    plot = base_return.compare_plot([top, legs, bench], apart, [])
    assert (plot["objects"], plot["changes"], plot["missing"]) == (3, [], [])


def test_a_thing_of_another_building_with_a_neighbours_name_is_new_not_a_copy() -> None:
    """An object detailed in a file of its own may call its cladding as the sauna does."""
    sauna = "Сауна · Отделка стен"
    given = [_thing("Облицовка травертином", "s", 0, 0, 0, 50, 50, 50, steps=[1], place=sauna)]
    same = _thing("Облицовка травертином", "s", 0, 0, 0, 50, 50, 50, steps=[1], place=sauna)
    house = _thing(
        "Облицовка травертином", "h", 900, 0, 0, 990, 50, 50, steps=[2], place="Дом · Фасад"
    )
    plot = base_return.compare_plot(given, [same, house], [])
    assert plot["changes"] == [] and plot["objects"] == 1
    assert [(n["name"], n["edit"]["like"], n["edit"]["steps"]) for n in plot["new"]] == [
        ("Облицовка травертином", "", [2])
    ]
    # the same name in the same building is a copy, as before
    twin = _thing("Облицовка травертином", "t", 900, 0, 0, 990, 50, 50, steps=[2], place=sauna)
    plot = base_return.compare_plot(given, [same, twin], [])
    assert [c["edit"]["do"] for c in plot["changes"]] == ["add"] and plot["new"] == []


@needs_cad
def test_the_readable_file_has_plain_names_and_reads_back_without_changes(tmp_path: Path) -> None:
    """What the author of the base gets: one body per element, no codes, the same house."""
    base = REPO / base_return.BASE
    if not base.is_file():
        pytest.skip("no base model in this checkout")
    shutil.copytree(
        REPO / base_plan.ENGINE,
        tmp_path / base_plan.ENGINE,
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    (tmp_path / base_return.BASE).parent.mkdir(parents=True)
    shutil.copy(base, tmp_path / base_return.BASE)
    plan = base_plan.build(tmp_path, CAD_PYTHON)
    out = base_export.build(tmp_path, CAD_PYTHON)
    first = out.read_bytes()
    assert base_export.build(tmp_path, CAD_PYTHON).read_bytes() == first
    reading = base_return.read(out, CAD_PYTHON)
    names = [e["name"] for e in reading["elements"]]
    assert len(names) == len(set(names)) and not [n for n in names if "EH_" in n or not n]
    assert {e["cls"] for e in reading["elements"]}.isdisjoint({"IfcOpeningElement", "IfcSpace"})
    difference = base_return.compare(
        base_return.read(base, CAD_PYTHON),
        reading,
        base_return._table_of(REPO / base_return.TABLE),
        plan,
    )
    assert difference["changes"] == [] and difference["missing"] == []
    assert difference["outside"] == [] and all(c["ok"] for c in difference["checks"])


@needs_cad
def test_the_whole_plot_is_given_out_and_reads_back_without_changes(tmp_path: Path) -> None:
    """The house as measured and every object around it where the site model has it."""
    site = REPO / base_export.SITE
    if not (REPO / base_return.BASE).is_file() or not site.is_file():
        pytest.skip("no base models in this checkout")
    shutil.copytree(
        REPO / base_plan.ENGINE,
        tmp_path / base_plan.ENGINE,
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    (tmp_path / base_return.BASE).parent.mkdir(parents=True)
    shutil.copy(REPO / base_return.BASE, tmp_path / base_return.BASE)
    shutil.copy(site, tmp_path / base_export.SITE)
    base_plan.build(tmp_path, CAD_PYTHON)
    base_export.build(tmp_path, CAD_PYTHON)
    plot = tmp_path / base_export.PLOT
    difference = base_return.check(tmp_path, CAD_PYTHON, plot)
    assert difference["changes"] == [] and difference["missing"] == []
    assert difference["outside"] == [] and all(c["ok"] for c in difference["checks"])
    assert difference["plot"]["objects"] > 200  # the owner tidied the plot: 267 on 24.12
    assert difference["plot"]["changes"] == [] and difference["plot"]["missing"] == []
    assert difference["plot"]["new"] == [] and difference["plot"]["names"] == []
    # no code names, no nameless parts, one id each; every whole object where it stood
    elements = base_return.read(plot, CAD_PYTHON)["elements"]
    assert not [e for e in elements if not e["name"] or re.search(r"[A-Z]{2}_[A-Z]", e["name"])]
    assert len({e["gid"] for e in elements}) == len(elements)
    stood = {
        e["gid"]: e["box"] for e in base_return.read(site, CAD_PYTHON)["elements"] if "box" in e
    }
    # an object of two materials goes out as two bodies: numbered parts, or parts of one name
    bodies = Counter(e["name"] for e in elements)
    now = {
        e["gid"]: e["box"]
        for e in elements
        if "box" in e and "часть" not in e["name"] and bodies[e["name"]] == 1
    }
    common = stood.keys() & now.keys()
    assert len(common) > 200
    assert all(max(abs(a - b) for a, b in zip(stood[g], now[g], strict=True)) <= 1 for g in common)


def test_a_house_moved_as_a_whole_is_refused_instead_of_compared() -> None:
    base = _base()
    new = _returned(base)
    for e in new["elements"]:
        if "box" in e and e["name"] != "Undefined":
            e["box"] = [v + 1000 if i % 3 == 0 else v for i, v in enumerate(e["box"])]
    difference = base_return.compare(base, new, TABLE, PLAN)
    failed = [c["text"] for c in difference["checks"] if not c["ok"]]
    assert len(failed) == 1 and "сдвинут целиком на (1000, 0, 0) мм" in failed[0]
    assert difference["changes"] == []


def test_an_element_that_is_not_returned_is_listed() -> None:
    base = _base()
    new = _returned(base)
    new["elements"] = [e for e in new["elements"] if e["name"] != "S1"]
    difference = base_return.compare(base, new, TABLE, PLAN)
    assert difference["missing"] == [{"name": "S1", "kind": "Плита"}]
    assert "найдено 5 из 6" in difference["checks"][1]["text"]


def test_only_an_ifc_file_is_accepted(tmp_path: Path) -> None:
    with pytest.raises(base_return.BaseReturnError, match="файлом IFC"):
        base_return.accept(tmp_path, CAD_PYTHON, "дом.skp", b"x", "ГИП")
    with pytest.raises(base_return.BaseReturnError, match="не файл IFC"):
        base_return.accept(tmp_path, CAD_PYTHON, "дом.ifc", b"PK\x03\x04", "ГИП")
    assert not (tmp_path / base_return.RETURNS).exists()


@needs_cad
def test_the_base_returned_as_it_is_goes_through_the_portal(tmp_path: Path) -> None:
    """The real path: the object's base model read by the CAD runtime, kept, listed, served."""
    base = REPO / base_return.BASE
    if not base.is_file():
        pytest.skip("no base model in this checkout")
    shutil.copytree(
        REPO / base_plan.ENGINE,
        tmp_path / base_plan.ENGINE,
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    (tmp_path / base_return.BASE).parent.mkdir(parents=True)
    shutil.copy(base, tmp_path / base_return.BASE)
    client = TestClient(
        create_app(Settings(_env_file=None, repo_root=tmp_path, auth_tokens=TOKENS))
    )
    auth = {"Authorization": f"Bearer {FOREMAN_TOKEN}"}
    guest = {"Authorization": f"Bearer {GUEST_TOKEN}"}
    refused = client.post(
        "/api/base/returns", headers=auth, files={"file": ("дом.ifc", b"not ifc")}
    )
    assert refused.status_code == 400 and "не файл IFC" in refused.json()["detail"]
    sent = client.post(
        "/api/base/returns", headers=auth, files={"file": ("дом.ifc", base.read_bytes())}
    )
    assert sent.status_code == 200, sent.text
    record = sent.json()
    assert record["number"] == 1 and record["by"] == "Прораб" and record["base_current"]
    assert record["changes"] == [] and record["missing"] == [] and record["rooms"] == []
    assert all(c["ok"] for c in record["checks"])
    assert client.get("/api/base/returns", headers=auth).json() == [record]
    assert client.get("/api/base/returns/1", headers=auth).json() == record
    served = client.get(record["file_url"], headers=auth)
    assert served.status_code == 200 and served.content == base.read_bytes()
    assert client.get("/api/base/returns/7", headers=auth).status_code == 404
    # the team's work: the client neither reads nor sends it
    assert client.get("/api/base/returns", headers=guest).status_code == 403
    # the base has changed since: the difference says it is against an earlier base
    (tmp_path / base_return.BASE).write_bytes(base.read_bytes() + b"\n")
    assert client.get("/api/base/returns/1", headers=auth).json()["base_current"] is False


@needs_cad
def test_moved_walls_show_what_the_rooms_become(tmp_path: Path) -> None:
    table = REPO / base_return.TABLE
    shutil.copytree(
        REPO / base_plan.ENGINE,
        tmp_path / base_plan.ENGINE,
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    rows = base_return._table_of(table)
    record, was = next(
        (name, int(fields["координата"]))
        for name, fields in rows.items()
        if "перегородка ГКЛ" in fields.get("тип", "") and fields.get("вдоль") == "x"
    )
    opening = next(name for name in rows if "_Opening_" in name)
    changed = [
        {"record": record, "field": "координата", "was": str(was), "now": str(was - 50)},
        {"record": opening, "field": "низ", "was": rows[opening]["низ"], "now": "-300"},
    ]
    rooms, refused = base_return.rooms_after(tmp_path, CAD_PYTHON, changed)
    assert rooms and all(r["was"] != r["now"] for r in rooms)
    assert {abs(r["now"]["y"] - r["was"]["y"]) for r in rooms} == {50}
    assert "ниже самого низкого пола" in refused or "может быть только дверь" in refused
    # tried on a copy: the object's table is as it was
    assert base_return._table_of(tmp_path / base_return.TABLE) == rows


#: What a person does in their editor, on the file they were given (CAD runtime Python).
_EDIT = """
import sys
import ifcopenshell, ifcopenshell.guid
import ifcopenshell.api.aggregate, ifcopenshell.api.root, ifcopenshell.api.spatial
import ifcopenshell.util.element as el
f = ifcopenshell.open(sys.argv[1])
by = {(el.get_container(e).Name, e.Name): e for e in f.by_type("IfcElement")}
def shift(e, x, y, z=0.0):
    e.ObjectPlacement = f.createIfcLocalPlacement(None, f.createIfcAxis2Placement3D(
        f.createIfcCartesianPoint((x, y, z))))
def copy(e, name, gid):
    n = el.copy(f, e)
    n.Name, n.GlobalId, n.Tag = name, gid, None
    el.get_container(e).ContainsElements[0].RelatedElements += (n,)
    return n
bench = by["Веранда: мебель", "Веранда, вход: скамья-обувница"]
shift(bench, 0.5, 0.0)
shift(copy(bench, bench.Name, ifcopenshell.guid.new()), 0.0, 1.5)
roof = by["Веранда: кровля", "Фальц, графит"]
shift(roof, 0.0, 0.0, 0.25)
f.remove(by["Озеленение", "Газон перед домом"])
bin_ = by["Уличное ограждение и ворота", "Мусорный бак 01"]
shade = bin_.Representation.Representations[0].Items[0].StyledByItem[0].Styles[0]
red = el.copy(f, shade)
red.Styles = (f.createIfcSurfaceStyleShading(f.createIfcColourRgb(None, 0.8, 0.1, 0.1), 0.0),)
bin_.Representation.Representations[0].Items[0].StyledByItem[0].Styles = (red,)
hoop = by["Баскетбольное кольцо", "Щит 1,8 × 1,05 м"]
shift(copy(hoop, "Качели", ifcopenshell.guid.new()), 3.0, 3.0)
by["Уличное ограждение и ворота", "Мусорный бак 02"].Name = "Бак для стекла"
lamps = [e for (group, name), e in by.items() if group == "Правый забор"]
yard = el.get_container(lamps[0])
box = ifcopenshell.api.root.create_entity(f, ifc_class="IfcElementAssembly", name="Забор справа")
ifcopenshell.api.aggregate.assign_object(f, products=lamps, relating_object=box)
ifcopenshell.api.spatial.assign_container(f, products=[box], relating_structure=yard)
next(e for e in lamps if e.Name == "Столб 10 × 10 01").Name = "Столб у калитки"
next(e for e in f.by_type("IfcDoor") if e.Name.startswith("Дверь 03")).Name = "Дверь котельной"
next(e for e in f.by_type("IfcSlab") if e.Name.startswith("Пол 02")).Name = "Пол тут"
for e in f.by_type("IfcElement"):
    e.Tag = None  # SketchUp drops it
f.write(sys.argv[2])
"""


ZONE_INTO_PLOT = "scripts/object_into_plot_worker.py"
TRIAL_ZONE = "Пробная зона"
_ZONE = """
import sys
import ifcopenshell, ifcopenshell.api.pset, ifcopenshell.api.root, ifcopenshell.util.element as el
f = ifcopenshell.open(sys.argv[1])
bench = min((e for e in f.by_type("IfcBuildingElementProxy")
             if e.Representation and not e.Name.startswith("EH_")), key=lambda e: e.Name)
zone = ifcopenshell.api.root.copy_class(f, product=bench)
zone.Representation = bench.Representation  # a copy comes without its body
said = f.by_id(el.get_psets(zone)["DH_Source"]["id"])
ifcopenshell.api.pset.edit_pset(f, pset=said, properties={
    "OwnerName": sys.argv[2], "OwnerPlace": "Участок · Зоны застройки"})
f.write(sys.argv[1])
"""


def trial_zone(root: Path) -> None:
    """A zone of the test's own in the copied model: the owner's become objects one by one."""
    script = root / "zone.py"
    script.write_text(_ZONE, encoding="utf-8")
    site = str(root / base_export.SITE)
    subprocess.run([str(CAD_PYTHON), str(script), site, TRIAL_ZONE], check=True)


_STYLES = (
    "import sys, ifcopenshell;"
    "styles = ifcopenshell.open(sys.argv[1]).by_type('IfcSurfaceStyle');"
    "print('|'.join(s.Name or '' for s in styles), end='')"
)
_OBJECT = """
import sys
import ifcopenshell, ifcopenshell.api.aggregate, ifcopenshell.api.context
import ifcopenshell.api.project, ifcopenshell.api.root, ifcopenshell.api.spatial
import ifcopenshell.api.style, ifcopenshell.api.unit
f = ifcopenshell.api.project.create_file(version="IFC4")
project = ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject", name="Баня: проба")
ifcopenshell.api.unit.assign_unit(f, length={"is_metric": True, "raw": "MILLIMETERS"})
model = ifcopenshell.api.context.add_context(f, context_type="Model")
body = ifcopenshell.api.context.add_context(
    f, context_type="Model", context_identifier="Body", target_view="MODEL_VIEW", parent=model)
above = project
tree = {"IfcSite": "Участок", "IfcBuilding": "Баня: проба", "IfcBuildingStorey": "Оборудование"}
for cls, name in tree.items():
    part = ifcopenshell.api.root.create_entity(f, ifc_class=cls, name=name)
    ifcopenshell.api.aggregate.assign_object(f, products=[part], relating_object=above)
    above = part
def box(name, colour, said, x, y, z, dx, dy, dz):
    e = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBuildingElementProxy", name=name)
    ifcopenshell.api.spatial.assign_container(f, products=[e], relating_structure=above)
    e.ObjectPlacement = f.createIfcLocalPlacement(None, f.createIfcAxis2Placement3D(
        f.createIfcCartesianPoint((float(x), float(y), float(z)))))
    corners = [(0., 0.), (float(dx), 0.), (float(dx), float(dy)), (0., float(dy))]
    solid = f.createIfcExtrudedAreaSolid(
        f.createIfcArbitraryClosedProfileDef("AREA", None, f.createIfcPolyline(
            [f.createIfcCartesianPoint(c) for c in [*corners, corners[0]]])),
        None, f.createIfcDirection((0., 0., 1.)), float(dz))
    style = ifcopenshell.api.style.add_style(f, name=said)
    ifcopenshell.api.style.add_surface_style(
        f, style=style, ifc_class="IfcSurfaceStyleShading",
        attributes={"SurfaceColour": dict(zip(("Red", "Green", "Blue"), colour), Name=None)})
    ifcopenshell.api.style.assign_item_style(f, item=solid, style=style)
    e.Representation = f.createIfcProductDefinitionShape(None, None, [
        f.createIfcShapeRepresentation(body, "Body", "SweptSolid", [solid])])
box("Печь", (0.35, 0.37, 0.36), "Талькохлорит", 1000, 2000, 500, 450, 450, 800)
box("Забор для вида", (0.5, 0.5, 0.5), "Панель забора", 0, 0, 0, 5000, 100, 2000)
f.write(sys.argv[1])
"""


@needs_cad
def test_edits_around_the_house_come_into_the_base(tmp_path: Path) -> None:
    """Edited, taken over, given out again: the new file and the owner's own agree."""
    site = REPO / base_export.SITE
    if not (REPO / base_return.BASE).is_file() or not site.is_file():
        pytest.skip("no base models in this checkout")
    (tmp_path / base_return.BASE).parent.mkdir(parents=True)
    shutil.copy(REPO / base_return.BASE, tmp_path / base_return.BASE)
    shutil.copy(site, tmp_path / base_export.SITE)
    shutil.copytree(
        REPO / base_plan.ENGINE,
        tmp_path / base_plan.ENGINE,
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    trial_zone(tmp_path)
    base_plan.build(tmp_path, CAD_PYTHON)
    base_export.build(tmp_path, CAD_PYTHON)
    script, mine = tmp_path / "edit.py", tmp_path / "mine.ifc"
    script.write_text(_EDIT, encoding="utf-8")
    subprocess.run(
        [str(CAD_PYTHON), str(script), str(tmp_path / base_export.PLOT), str(mine)], check=True
    )
    before = {
        e["gid"]: e for e in base_return.read(tmp_path / base_export.SITE, CAD_PYTHON)["elements"]
    }

    difference = base_return.check(tmp_path, CAD_PYTHON, mine)
    plot = difference["plot"]
    assert difference["changes"] == [] and difference["outside"] == []
    assert sorted((c["name"], c["lines"][0]) for c in plot["changes"]) == [
        ("Веранда, вход: скамья-обувница", plot["changes"][-1]["lines"][0]),
        ("Веранда, вход: скамья-обувница", "Сдвиг на 500 мм к востоку."),
        ("Мусорный бак 01", "Цвет изменён."),
        ("Фальц, графит", "Сдвиг на 250 мм вверх."),
    ]
    assert [m["name"] for m in plot["missing"]] == ["Газон перед домом"]
    assert [n["name"] for n in plot["new"]] == ["Качели"]
    assert "мебель: Веранда, вход: скамья-обувница. Сдвиг" in base_return.text(difference)

    named = {n["name"]: n["edit"] for n in plot["names"]}
    assert named.pop("Мусорный бак 02")["name"] == "Бак для стекла"
    assert named.pop("Столб 10 × 10 01")["name"] == "Столб у калитки"
    assert len(named) == 24 and {n["place"] for n in named.values()} == {"Участок · Забор справа"}

    edits = base_return.plot_edits(plot, ["Качели"], [])
    base_return.write_plot(tmp_path, CAD_PYTHON, mine, edits)
    assert len(list((tmp_path / "99_ARCHIVE/01_BASE_GEOMETRY").glob("*_plot_edit/*.ifc"))) == 1
    after = {
        e["gid"]: e for e in base_return.read(tmp_path / base_export.SITE, CAD_PYTHON)["elements"]
    }
    # one lawn gone, a bench and the swing come; nothing else moved, reshaped or repainted
    assert len(after) == len(before) - 1 + 2
    keep = ("name", "box", "area", "middle", "colours")
    touched = sorted(
        before[g]["name"].rsplit("_", 1)[0]
        for g in before.keys() & after.keys()
        if any(before[g].get(k) != after[g].get(k) for k in keep)
    )
    assert touched == ["EH_E1_Furniture", "EH_R_Roof", "ST_GR_Proxy"]

    base_export.build(tmp_path, CAD_PYTHON)
    again = base_return.check(tmp_path, CAD_PYTHON, mine)["plot"]
    assert again["changes"] == [] and again["missing"] == [] and again["new"] == []
    assert again["names"] == []
    fresh = base_return.check(tmp_path, CAD_PYTHON, tmp_path / base_export.PLOT)["plot"]
    assert fresh["changes"] == [] and fresh["missing"] == [] and fresh["new"] == []
    assert fresh["names"] == [] and fresh["groups"]["Участок · Забор справа"] == 25

    # an object detailed in a file of its own (millimetres, its groups as storeys) is laid over
    # the plot's file and comes in by the same path, with the names of its materials
    thing, laid = tmp_path / "thing.ifc", tmp_path / "laid.ifc"
    script.write_text(_OBJECT, encoding="utf-8")
    subprocess.run([str(CAD_PYTHON), str(script), str(thing)], check=True)
    lay = [str(CAD_PYTHON), str(REPO / ZONE_INTO_PLOT), str(tmp_path / base_export.PLOT)]
    lay += [str(thing), str(laid), "Баня", "--skip", "Забор для вида"]
    subprocess.run([*lay, "--replaces", TRIAL_ZONE], check=True)
    plot = base_return.check(tmp_path, CAD_PYTHON, laid)["plot"]
    assert plot["changes"] == [] and [m["name"] for m in plot["missing"]] == [TRIAL_ZONE]
    assert [(n["name"], n["edit"]["place"]) for n in plot["new"]] == [
        ("Печь", "Баня · Оборудование")
    ]
    edits = base_return.plot_edits(plot, ["Печь"], [TRIAL_ZONE])
    base_return.write_plot(tmp_path, CAD_PYTHON, laid, edits)
    site_now = base_return.read(tmp_path / base_export.SITE, CAD_PYTHON)["elements"]
    stove = next(e for e in site_now if e["gid"] == plot["new"][0]["edit"]["gid"])
    assert stove["box"] == [1000, 2000, 500, 1450, 2450, 1300]
    assert stove["colours"] == [[0.35, 0.37, 0.36, 0.0]]
    assert len(site_now) == len(after)  # the stove came, the volume of the zone went
    said = subprocess.run(
        [str(CAD_PYTHON), "-c", _STYLES, str(tmp_path / base_export.SITE)],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.split("|")
    assert "Талькохлорит" in said, said
    base_export.build(tmp_path, CAD_PYTHON)
    given = base_return.check(tmp_path, CAD_PYTHON, tmp_path / base_export.PLOT)["plot"]
    assert (
        given["changes"] == []
        and given["new"] == []
        and given["groups"]["Баня · Оборудование"] == 1
    )
