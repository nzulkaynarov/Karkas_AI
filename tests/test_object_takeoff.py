"""An object detailed in a file of its own: quantities and the plan from its bodies."""

from __future__ import annotations

import io
import json
import subprocess
from pathlib import Path
from typing import Any

import pytest
from openpyxl import load_workbook

from karkas_ai.services import object_takeoff as takeoff

ROOT = Path(__file__).resolve().parents[1]
FC_PYTHON = Path("/data/luna-cad/runtime/freecad/usr/bin/python")
SQUARE = [[0.0, 0.0], [4000.0, 0.0], [4000.0, 3000.0], [0.0, 3000.0], [0.0, 0.0]]


def _el(name: str, kind: str, group: str, **over: Any) -> dict[str, Any]:
    base = {
        "id": name, "name": name, "type": kind, "group": group, "material": "Бетон",
        "box": [0, 0, 500, 4000, 3000, 3100], "volume_m3": 1.5, "closed": True,
        "up_m2": 0.5, "side_m2": 20.0, "shadow": [SQUARE], "at": [2000.0, 1500.0], "cut": [],
    }  # fmt: skip
    return {**base, **over}


def _data() -> dict[str, Any]:
    floor = {"box": [0, 0, 490, 4000, 3000, 500], "up_m2": 12.0, "side_m2": 0.14}
    return {
        "schema": "IFC4",
        "cut_level": 1700,
        "groups": ["Полы", "Стены", "Мебель", "Вокруг"],
        "sources": {"object.ifc": "ab" * 32},
        "elements": [
            _el("Стена южная", "IfcWall", "Стены", cut=[SQUARE], material="Кладка"),
            _el("Пол холла", "IfcSlab", "Полы", material="Керамогранит", **floor),
            _el("Скамья", "IfcFurniture", "Мебель", material="Дуб", closed=False),
            _el("Забор", "IfcWall", "Вокруг", cut=[SQUARE]),
            _el("Площадка", "IfcSlab", "Вокруг", material="Бетон", **floor),
        ],
    }


def test_an_element_is_ordered_by_what_it_is() -> None:
    wall, floor, bench = _data()["elements"][:3]
    assert takeoff.quantity(wall) == (10.0, "м²", "одна сторона")  # half of the standing faces
    assert takeoff.quantity(floor) == (12.0, "м²", "сверху")
    assert takeoff.quantity(bench) == (1.0, "шт", "комплект")
    lying = _el("Потолок", "IfcCovering", "Потолок", up_m2=9.0, side_m2=0.4)
    assert takeoff.quantity(lying) == (9.0, "м²", "сверху")
    assert takeoff.quantity(_el("Балка", "IfcBeam", "Крыша")) == (1.5, "м³", "объём")
    # an open body has no volume to trust
    assert takeoff.quantity(_el("Балка", "IfcBeam", "Крыша", closed=False))[1] == "шт"


def test_the_setting_is_drawn_but_never_counted() -> None:
    data = _data()
    assert [e["name"] for e in takeoff.counted(data)] == ["Пол холла", "Стена южная", "Скамья"]
    assert takeoff.by_material(data) == [
        ("Дуб", "шт", 1.0, 1),
        ("Керамогранит", "м²", 12.0, 1),
        ("Кладка", "м²", 10.0, 1),
    ]
    # the plan names every floor at its level, the setting's too
    assert [e["name"] for e in takeoff.floors(data)] == ["Пол холла", "Площадка"]


def test_the_table_and_the_sheet_carry_the_files_own_numbers() -> None:
    data = _data()
    book = load_workbook(io.BytesIO(takeoff.table_xlsx(data, "Сауна")))
    rows = list(book["Объёмы"].iter_rows(min_row=2, values_only=True))
    assert [r[1] for r in rows] == ["Пол холла", "Стена южная", "Скамья"]
    assert rows[0][5] == -10 and rows[0][9:] == (12.0, "м²", "сверху")  # from the house floor
    assert rows[2][8] is None  # the open body's volume is not said
    assert book["По материалам"]["A2"].value == "Дуб"
    page = takeoff.sheet_html(data, "Сауна")
    assert "Сауна: план на высоте 1200 мм от пола, 1:40" in page
    assert "пол объекта вровень с чистым полом старого дома" in page
    assert "object.ifc" in page and "abababab" in page
    assert page.count("<circle") == 2  # the two floors are numbered on the plan
    assert ">4000<" in page and ">3000<" in page  # the overall sizes of what is cut
    raised = {**data, "cut_level": 1900}
    raised["elements"] = [
        {**e, "box": [*e["box"][:5], e["box"][5] + 200]} for e in data["elements"]
    ]
    assert "на 200 мм выше чистого пола" in takeoff.sheet_html(raised, "Сауна")


def test_an_object_with_nothing_to_cut_is_drawn_from_above() -> None:
    """A podium or a pool has no walls at 1200 mm: its file is still taken."""
    data = {**_data(), "elements": [_el("Ступень", "IfcBuildingElementProxy", "Подиум")]}
    assert takeoff.from_above(data) and not takeoff.from_above(_data())
    page = takeoff.sheet_html(data, "Подиум")
    assert "Подиум: вид сверху, 1:40" in page and "Полы и настилы на плане" not in page
    assert page.count("<path") >= 2 and ">4000<" in page  # the step's outline and the sizes
    only_setting = {**_data(), "elements": [_el("Забор", "IfcWall", "Вокруг")]}
    with pytest.raises(takeoff.TakeoffError, match="нет ни одного предмета объекта"):
        takeoff.plan_svg(only_setting)
    with pytest.raises(takeoff.TakeoffError, match="Файла «нет.ifc» нет"):
        takeoff.measure(ROOT, ROOT / "нет.ifc", FC_PYTHON)


@pytest.mark.slow
@pytest.mark.skipif(not FC_PYTHON.is_file(), reason="CAD runtime Python not on this host")
def test_the_worker_measures_the_bodies_of_a_real_file(tmp_path: Path) -> None:
    out = tmp_path / "out.json"
    house = ROOT / "01_BASE_GEOMETRY" / "dream_home.ifc"
    subprocess.run(
        [str(FC_PYTHON), "-I", str(takeoff.WORKER), str(house), str(out)], check=True, timeout=300
    )
    data = json.loads(out.read_text(encoding="utf-8"))
    level = data["cut_level"]
    walls = [e for e in data["elements"] if e["type"] == "IfcWall"]
    assert walls and all(e["closed"] and e["volume_m3"] > 0 for e in walls)
    # a wall the level plane crosses is cut by it, a parapet above it is not
    assert all(bool(e["cut"]) == (e["box"][2] < level < e["box"][5]) for e in walls)
    assert all(e["side_m2"] > e["up_m2"] for e in walls)
    slabs = [e for e in data["elements"] if e["type"] == "IfcSlab"]
    assert slabs and all(e["up_m2"] > 0 and e["at"] for e in slabs)


def test_what_lies_lower_than_the_floor_is_shown_on_the_plan() -> None:
    """A basin in a terrace: its lining and its steps read on the plan, its concrete does not."""
    data = _data()
    assert takeoff.sunk(data) == [] and takeoff.SUNK not in takeoff.sheet_html(data, "Сауна")
    low = {"shadow": [SQUARE], "side_m2": 1.0}
    data["elements"] += [
        _el("Ступени чаши", "IfcStair", "Чаша", box=[0, 0, -900, 1200, 3000, 120], **low),
        _el("Отделка дна", "IfcCovering", "Чаша", box=[0, 0, -1000, 4000, 3000, -990], **low),
        _el("Дно чаши", "IfcFooting", "Фундамент", box=[0, 0, -1250, 4000, 3000, -1000], **low),
        _el("Плита под полом", "IfcSlab", "Фундамент", box=[0, 0, 300, 4000, 3000, 420], **low),
        _el("Яма у забора", "IfcSlab", "Вокруг", box=[0, 0, -500, 4000, 3000, 0], **low),
    ]
    assert [e["name"] for e in takeoff.sunk(data)] == ["Отделка дна", "Ступени чаши"]
    page = takeoff.sheet_html(data, "Бассейн")
    assert page.count(f'fill="{takeoff.SUNK}"') == 2 and "светло-синее — то, что ниже пола" in page
    assert takeoff.floor_area(data) == 12.0  # nothing of it is a floor


def test_a_lower_yard_beyond_the_floor_is_not_cut_off_the_plan() -> None:
    """A podium with a yard at its foot: the sheet takes the yard in, and so does the size."""
    data = _data()
    data["elements"] = [e for e in data["elements"] if e["type"] == "IfcSlab"]
    yard = [[4000.0, 0.0], [9000.0, 0.0], [9000.0, 3000.0], [4000.0, 3000.0], [4000.0, 0.0]]
    data["elements"].append(
        _el(
            "Мощение дворика",
            "IfcCovering",
            "Дворик",
            box=[4000, 0, -30, 9000, 3000, 5],
            shadow=[yard],
        )  # fmt: skip
    )
    svg, _ = takeoff.plan_svg(data)
    assert ">9000</text>" in svg and ">4000</text>" not in svg


def test_a_ramp_that_climbs_to_the_floor_is_on_the_plan() -> None:
    """Its top is level with the floor and its foot is on the ground: it is drawn, a facing of
    the same height is not."""
    data = _data()
    way = [[4000.0, 0.0], [5000.0, 0.0], [5000.0, 3000.0], [4000.0, 3000.0], [4000.0, 0.0]]
    box = [4000, 0, -30, 5000, 3000, 500]
    data["elements"] += [
        _el("Поверхность", "IfcCovering", "Пандус", box=box, up_m2=3.0, side_m2=0.2, shadow=[way]),
        _el("Облицовка", "IfcCovering", "Пандус", box=box, up_m2=0.1, side_m2=6.0, shadow=[way]),
    ]
    assert [e["name"] for e in takeoff.sunk(data)] == ["Поверхность"]
