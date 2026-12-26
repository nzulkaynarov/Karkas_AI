"""Water, sewer and heating from the section's table: outlets, pipes, loops, the files, a return."""

from __future__ import annotations

import io
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import ezdxf
import pytest
from openpyxl import load_workbook
from pypdf import PdfReader

from karkas_ai.services import plumbing, section_files, section_return, sections
from karkas_ai.services.base_plan import PLAN
from karkas_ai.services.section_files import FLOOR, OUTSIDE, Row
from tests.test_section_return import HOUSE, NEXT, ROOM

WATER = sections.WATER
ROWS = [
    Row(1, ROOM, "sink", "юг", 3000, x=3000, y=400),
    Row(2, ROOM, "sink", "север", 3000, x=3000, y=3400),
    Row(3, ROOM, "toilet_floor", "запад", 1000, x=0, y=2400),
    Row(4, ROOM, "shower_trap", FLOOR, 3000, 2000, x=3000, y=1400),
    Row(5, NEXT, "radiator", "юг", 2000, length=1000, x=6100, y=400),
    Row(6, ROOM, "water_manifold", "запад", 2500, height=600, x=0, y=900),
    Row(7, NEXT, "ufh_manifold", "запад", 300, height=300, x=4100, y=3100),
    Row(8, NEXT, "boiler", "запад", 1500, height=1200, x=4100, y=1900),
    Row(9, OUTSIDE, "sewer_outlet", "юг", 1000, x=1000, y=0),
]


def _count(rows: list[Row] = ROWS) -> plumbing.Plumbing:
    return plumbing.of_table(HOUSE, rows)


def test_hot_is_on_the_left_as_you_face_the_wall() -> None:
    ends = {o.label: o for o in plumbing.outlets(_count())}
    # the south wall is measured from the west: facing it, your left is the east
    assert (ends["1а"].what, ends["1а"].along, ends["1а"].x) == ("hot", 3075, 3075)
    assert (ends["1б"].what, ends["1б"].along) == ("cold", 2925)
    # facing the north wall, your left is the west
    assert (ends["2а"].what, ends["2а"].along) == ("hot", 2925)
    assert (ends["1в"].what, ends["1в"].height, ends["1в"].d) == ("drain", 500, 40)
    # a floor drain keeps both of its distances
    assert (ends["4"].along, ends["4"].across, ends["4"].height) == (3000, 2000, 0)
    # a radiator is connected at its right end: 80 and 30 mm from it
    assert (ends["5а"].what, ends["5а"].along) == ("supply", 1580)
    assert ends["5б"].along == 1530


def test_a_height_in_the_table_moves_the_water_and_not_the_drain() -> None:
    rows = [Row(1, ROOM, "sink", "юг", 3000, height=600, x=3000, y=400)]
    ends = {o.label: o.height for o in plumbing.outlets(_count(rows))}
    assert ends == {"1а": 600, "1б": 600, "1в": 500}


def test_the_sewer_joins_the_nearest_pipe_and_widens_after_a_toilet() -> None:
    drains = {d.start: d for d in plumbing.sewer(_count())}
    assert drains["3б"].end == "выпуск № 9" and drains["3б"].d == 110
    assert drains["1в"].d == 50
    # the fall of a far drain is the sum along its way out of the house
    assert drains["4"].total_fall_mm > drains["4"].fall_mm > 0
    assert plumbing.sewer(_count(ROWS[:-1])) == []
    assert any("Нет выпуска канализации" in x for x in plumbing.remarks(_count(ROWS[:-1])))


def test_floor_loops_cover_every_room_and_none_is_too_long() -> None:
    laid = plumbing.loops(_count())
    assert {x.room for x in laid} == {ROOM, NEXT}
    longest = plumbing.reference()["rules"]["floor_heating"]["loop_max_m"]
    assert all(x.length_m <= longest for x in laid)
    # 12 m² at a pitch of 150 mm is 80 m of pipe: with the way to the manifold, two loops
    assert [x.name for x in laid if x.room == ROOM] == ["ТП-1", "ТП-2"]
    assert plumbing.loops(_count([r for r in ROWS if r.key != "ufh_manifold"])) == []


def test_materials_follow_the_table() -> None:
    def bought(rows: list[Row]) -> dict[str, float]:
        return {name: n for name, _, n in plumbing.materials(_count(rows))}

    was, now = bought(ROWS), bought([*ROWS, Row(10, ROOM, "sink", "запад", 2000, x=0, y=1400)])
    assert was["Раковина"] == 2 and now["Раковина"] == 3
    plate = plumbing.reference()["materials"]["wall_plate"]
    assert now[plate] == was[plate] + 2
    pipe = plumbing.reference()["materials"]["pipe_16"]
    assert now[pipe] > was[pipe]


def test_an_unknown_device_or_room_is_named() -> None:
    with pytest.raises(plumbing.PlumbingError, match="нет прибора «bidet»"):
        _count([Row(1, ROOM, "bidet", "юг", 100)])
    with pytest.raises(plumbing.PlumbingError, match="нет помещения «Баня»"):
        _count([Row(1, "Баня", "sink", "юг", 100)])


def test_gas_is_marked_for_a_licensed_firm() -> None:
    assert any("организация с лицензией" in x for x in plumbing.remarks(_count()))


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    for path, text in (
        (PLAN, json.dumps(HOUSE)),
        (WATER.table, section_files.rows_csv(ROWS)),
    ):
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text, encoding="utf-8")
    section_return.issue(tmp_path, WATER)
    return tmp_path


def test_the_section_gives_its_table_drawing_and_sheets(repo: Path) -> None:
    out = repo / section_return.OUT
    assert WATER.files == ("ВК_точки.xlsx", "ВК_план.dxf", "ВК_листы.pdf")
    doc = ezdxf.readfile(out / "ВК_план.dxf")
    assert {"ВК_Вода", "ВК_Канализация", "ОВ_Отопление"} <= {x.dxf.name for x in doc.layers}
    drawn = section_files.read_dxf(doc, WATER.standard)
    assert drawn.points == {r.number: (r.x, r.y) for r in ROWS}
    layers = {r.dxf.name[:6]: r.dxf.layer for r in doc.modelspace().query("INSERT")}
    assert layers["ВК_001"] == "ВК_Вода" and layers["ВК_005"] == "ОВ_Отопление"
    assert layers["ВК_009"] == "ВК_Канализация"
    book = load_workbook(out / "ВК_точки.xlsx")
    assert book["Точки"]["C2"].value == "Раковина" and book["Точки"]["H1"].value == "Линия"
    text = "".join(page.extract_text() for page in PdfReader(out / "ВК_листы.pdf").pages)
    assert "ВК-1. План приборов" in text and "Тёплый пол" in text and "Материалы" in text


def _table(repo: Path, edit: Callable[[Any], None]) -> Path:
    book = load_workbook(repo / section_return.OUT / "ВК_точки.xlsx")
    edit(book["Точки"])
    path = repo / "back.xlsx"
    book.save(path)
    return path


def test_a_returned_table_moves_a_fixture_and_changes_the_materials(repo: Path) -> None:
    def edit(sheet: Any) -> None:
        sheet["E2"] = 2500  # the first sink, along its wall
        sheet.append([None, ROOM, "Раковина", "запад", 2000])

    record = section_return.receive(repo, [_table(repo, edit)], "Сантехник", WATER)
    says = record["difference"]
    assert record["section"] == "water"
    assert says["changed"] == ["№ 1 Раковина, Кухня: вдоль 3000 → 2500"]
    assert says["new"] == ["№ 10 Раковина, Кухня: запад, вдоль 2000, высота 0"]
    assert "Раковина: 2 → 3 шт" in says["effect"]
    # the two sections keep their returns apart
    assert section_return.listing(repo, sections.ELECTRICS) == []
    assert [r["number"] for r in section_return.listing(repo, WATER)] == [1]

    def rebuild(before: Callable[[], object]) -> dict[str, Any]:
        before()
        return {"packages_rebuilt": []}

    section_return.apply(repo, 1, "ГИП", rebuild)
    rows = section_files.parse_csv((repo / WATER.table).read_text("utf-8"))
    assert (rows[0].along, rows[0].x) == (2500, 2500) and rows[-1].number == 10
    book = load_workbook(io.BytesIO((repo / section_return.OUT / "ВК_точки.xlsx").read_bytes()))
    assert book["Точки"].max_row == 11


def test_a_sink_may_stand_under_a_window(repo: Path) -> None:
    def edit(sheet: Any) -> None:
        sheet["E2"] = 1500  # the window of the south wall stands at 1000–2200, its sill at 900

    says = section_return.receive(repo, [_table(repo, edit)], "Сантехник", WATER)["difference"]
    assert says["changed"] == ["№ 1 Раковина, Кухня: вдоль 3000 → 1500"] and not says["refused"]


def test_every_water_material_has_a_price_but_what_the_owner_or_the_gas_firm_brings() -> None:
    root = Path(__file__).resolve().parents[1]
    prices = json.loads((root / sections.WATER.prices).read_text(encoding="utf-8"))
    not_ours = {"washer", "dishwasher", "boiler", "gas_input"}  # appliances and gas equipment
    names = {str(item["name"]) for key, item in plumbing.catalog().items() if key not in not_ours}
    names |= {str(name) for name in plumbing.reference()["materials"].values()}
    assert names <= set(prices)
    assert not {str(plumbing.catalog()[key]["name"]) for key in not_ours} & set(prices)
